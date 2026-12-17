"""Read SQLite tables without creating or modifying database files."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pandas as pd


# Run a read-only SQLite query and close the connection.
def read_sqlite(
    db_path: Path, query: str, params: tuple[Any, ...] = ()
) -> pd.DataFrame:
    database_uri = db_path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(database_uri, uri=True)) as connection:
        return pd.read_sql_query(query, connection, params=params)
