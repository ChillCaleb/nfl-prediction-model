import sqlite3

import pandas as pd
import pytest


@pytest.fixture
def ratings_db(tmp_path):
    """Small standalone database; tests never write to the shipped databases."""
    path = tmp_path / "ratings.db"
    with sqlite3.connect(path) as conn:
        for side, totals in [("Offensive", [80, 70, 60]), ("Defensive", [60, 50, 40])]:
            pd.DataFrame({
                "team": ["ravens", "chiefs", "49ers"],
                "rushing": totals,
                "passing": totals,
                "scoring": totals,
                "total": totals,
            }).to_sql(f"{side}_team_ratings", conn, index=False)
    return path


@pytest.fixture
def schedule():
    return pd.DataFrame({
        "Week": [1, 2, 3, 4],
        "Winner/tie": ["Baltimore Ravens", "Kansas City Chiefs", "San Francisco 49ers", None],
        "Loser/tie": ["Kansas City Chiefs", "San Francisco 49ers", "Baltimore Ravens", "Baltimore Ravens"],
    })
