"""Match weekly GSIS IDs to PFR IDs without using names or team affiliations."""

import re
from collections.abc import Iterable

from sqlalchemy import bindparam, select, update
from sqlalchemy.engine import Connection

from database.models import Player


def index_pfr_ids(rows: Iterable[dict[str, str]]) -> dict[str, str]:
    """Check both directions across the entire identity feed."""
    by_gsis = {}
    owners = {}
    for row in rows:
        gsis, pfr = row["gsis_id"], row["pfr_id"]
        if gsis is None or pfr is None:
            raise ValueError("Truncated player identity row")
        if pfr in {"", "NA"}:
            continue
        if not gsis or gsis == "NA" or not re.fullmatch(r"[A-Za-z0-9.'_\-]{1,16}", pfr):
            raise ValueError(f"Invalid player identity for {gsis!r}")
        if by_gsis.setdefault(gsis, pfr) != pfr or owners.setdefault(pfr, gsis) != gsis:
            raise ValueError(f"Ambiguous player identity: {gsis}, {pfr}")
    return by_gsis


def match_pfr_ids(rows: Iterable[dict[str, str]], weekly_ids: set[str]) -> dict[str, str]:
    by_gsis = index_pfr_ids(rows)
    return {gsis: by_gsis[gsis] for gsis in sorted(weekly_ids) if gsis in by_gsis}


def fill_pfr_ids(connection: Connection, matches: dict[str, str]) -> None:
    """Fill missing IDs after the weekly players are inserted in the same transaction."""
    table = Player.__table__
    existing = dict(connection.execute(select(table.c.gsis_id, table.c.pfr_id)).all())
    owners = {pfr: gsis for gsis, pfr in matches.items()}
    for gsis, pfr in existing.items():
        if pfr is not None and (matches.get(gsis, pfr) != pfr or owners.get(pfr, gsis) != gsis):
            raise ValueError(f"Stored player identity conflicts with feed for {gsis}")

    pending = [
        {"source_id": gsis, "new_id": pfr}
        for gsis, pfr in matches.items() if existing[gsis] is None
    ]
    if pending:
        connection.execute(
            update(table)
            .where(table.c.gsis_id == bindparam("source_id"), table.c.pfr_id.is_(None))
            .values(pfr_id=bindparam("new_id")),
            pending,
        )
