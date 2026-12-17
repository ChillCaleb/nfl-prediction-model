import logging
import sqlite3

import pytest
import requests

from services import frontend_services as services
from app import groq as groq_utils
from database.repositories import read_sqlite


def test_missing_database_is_not_created(tmp_path):
    missing = tmp_path / "missing.db"
    with pytest.raises(sqlite3.OperationalError):
        read_sqlite(missing, "SELECT 1")
    assert not missing.exists()


def test_sqlite_read_preserves_params_and_order(ratings_db):
    result = read_sqlite(
        ratings_db,
        "SELECT team FROM Offensive_team_ratings WHERE team != ? ORDER BY team DESC",
        ("chiefs",),
    )
    assert result["team"].tolist() == ["ravens", "49ers"]


def test_groq_configuration_preserves_priority(tmp_path, monkeypatch):
    root = tmp_path / "root.env"
    finders = tmp_path / "finders.env"
    root.write_text("GROQ_API_KEY=primary\nGROQ_MODEL=local-model\n")
    finders.write_text("GROQ_API_KEY=primary\nGROQ_API_KEYS=backup,second\n")
    monkeypatch.setattr(groq_utils, "ROOT_ENV", root)
    monkeypatch.setattr(groq_utils, "FINDERS_ENV", finders)
    for variable in groq_utils.KEY_VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "environment-key")
    monkeypatch.setenv("GROQ_MODEL", "environment-model")

    assert groq_utils.get_groq_model() == "local-model"
    assert groq_utils.get_groq_api_keys() == [
        (".env:GROQ_API_KEY", "primary"),
        ("environment:GROQ_API_KEY", "environment-key"),
        ("Finders/.env:GROQ_API_KEYS", "backup"),
        ("Finders/.env:GROQ_API_KEYS", "second"),
    ]


def test_groq_tries_fallback_without_logging_raw_error(monkeypatch, caplog):
    monkeypatch.setattr(groq_utils, "get_groq_api_keys", lambda: [("first", "key-1"), ("second", "key-2")])
    attempted = []
    success = requests.Response()
    success.status_code = 200

    def post(url, *, headers, json, timeout):
        attempted.append(headers["Authorization"])
        if len(attempted) == 1:
            raise requests.Timeout("raw provider error with key-1")
        return success

    monkeypatch.setattr(groq_utils.requests, "post", post)
    with caplog.at_level(logging.INFO, logger=groq_utils.__name__):
        assert groq_utils.post_groq_chat_completion({"messages": []}) == (success, "second")
    assert attempted == ["Bearer key-1", "Bearer key-2"]
    assert "first (Timeout)" in caplog.text
    assert "key-1" not in caplog.text


def test_malformed_groq_response_omits_payload(monkeypatch):
    class MalformedResponse:
        def json(self):
            return {"unexpected": "raw provider data"}

    monkeypatch.setattr(services, "post_groq_chat_completion", lambda payload, timeout: (MalformedResponse(), "test"))
    with pytest.raises(RuntimeError, match=r"^Groq returned an unexpected response\.$"):
        services._call_groq_cached("test prompt", 0.4, "test model", ("test",))
