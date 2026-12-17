import logging
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import requests
from dotenv import dotenv_values


ROOT_DIR = Path(__file__).resolve().parents[1]
ROOT_ENV = ROOT_DIR / ".env"
FINDERS_ENV = ROOT_DIR / "Finders" / ".env"

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
KEY_VARIABLES = (
    "GROQ_API_KEY",
    "GROQ_API_KEY_FALLBACK",
    "GROQ_FALLBACK_API_KEY",
    "GROQ_API_KEYS",
)
logger = logging.getLogger(__name__)


# Read optional dotenv settings from an existing file.
def _load_env_file(path: Path) -> Mapping[str, str | None]:
    return dotenv_values(path) if path.exists() else {}


# Read comma- or newline-separated API keys.
def _split_keys(value: str | None) -> list[str]:
    if not value:
        return []

    chunks = value.replace("\n", ",").split(",")
    return [key for key in map(str.strip, chunks) if key]


# Resolve the configured model in source priority order.
def get_groq_model() -> str:
    root_env = _load_env_file(ROOT_ENV)
    finders_env = _load_env_file(FINDERS_ENV)

    return (
        root_env.get("GROQ_MODEL")
        or os.getenv("GROQ_MODEL")
        or finders_env.get("GROQ_MODEL")
        or DEFAULT_GROQ_MODEL
    )


# Keep the first source for each key in fallback order.
def get_groq_api_keys() -> list[tuple[str, str]]:
    root_env = _load_env_file(ROOT_ENV)
    finders_env = _load_env_file(FINDERS_ENV)
    sources = (
        (".env", root_env),
        ("environment", os.environ),
        ("Finders/.env", finders_env),
    )

    key_sources = {}
    for variable in KEY_VARIABLES:
        for source_name, source in sources:
            for key in _split_keys(source.get(variable)):
                key_sources.setdefault(key, f"{source_name}:{variable}")

    return [(source, key) for key, source in key_sources.items()]


# Try configured keys until a Groq request succeeds.
def post_groq_chat_completion(
    payload: dict[str, Any], timeout: float = 15
) -> tuple[requests.Response, str]:
    api_keys = get_groq_api_keys()
    if not api_keys:
        raise RuntimeError(
            "No Groq API key found. Set GROQ_API_KEY in .env or add "
            "GROQ_API_KEY_FALLBACK / GROQ_API_KEYS."
        )

    failures = []
    for source_name, api_key in api_keys:
        try:
            response = requests.post(
                GROQ_CHAT_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=timeout,
            )
            response.raise_for_status()
            return response, source_name
        except requests.RequestException as exc:
            status = exc.response.status_code if exc.response is not None else None
            reason = f"HTTP {status}" if status is not None else type(exc).__name__
            logger.info("Groq request failed for %s (%s)", source_name, reason)
            failures.append((source_name, reason))

    tried_sources = ", ".join(source_name for source_name, _ in failures)
    raise RuntimeError(
        f"Groq request failed after trying {len(failures)} API key source(s): "
        f"{tried_sources}. Last error: {failures[-1][1]}"
    )
