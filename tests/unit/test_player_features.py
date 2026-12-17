import pandas as pd
import pytest

from engine.player_injection import build_team_vector
from engine.features import aggregate_players, extract_archetype_flags, slugify


@pytest.mark.parametrize("value,expected", [("Dual Threat QB", "dual_threat_qb"), ("  YAC / Specialist! ", "yac_specialist"), ("", "")])
def test_archetype_slug(value, expected):
    assert slugify(value) == expected


def test_aggregate_players_handles_empty_roster():
    assert set(aggregate_players(pd.DataFrame()).values()) == {0.0}


def test_aggregate_players_ranks_and_counts_numeric_values():
    players = pd.DataFrame({"raw": ["90", "60", "bad", "30"], "normalized": [1, 0.6, 0, 0.3]})
    assert aggregate_players(players) == pytest.approx({
        "count": 4, "top_raw": 90, "top_norm": 1, "top3_raw_mean": 60,
        "top5_raw_sum": 180, "starter_raw_count": 2, "impact_raw_count": 1,
    })


def test_archetype_flags_identify_player_roles():
    players = [
        {"label": "A", "position": "QB", "archetype": "Dual Threat"},
        {"label": "B", "position": "WR", "archetype": "Elite Route Runner"},
        {"label": "C", "position": "CB", "archetype": "Lockdown Corner"},
        {"label": "D", "position": "DL", "archetype": "Disrupter"},
    ]
    assert extract_archetype_flags(players) == {
        "has_dual_threat_qb": 1, "has_elite_receiver": 1, "has_lockdown_cb": 1,
        "has_star_rusher": 1, "has_route_runner": 1, "team_elite_archetype_count": 3,
    }


def test_team_vector_filters_roster_and_preserves_player_details():
    offense = pd.DataFrame([
        {"player": " Player A ", "team": "Ravens", "pos": " QB ", "raw": 90, "archetype": " Dual Threat "},
        {"player": "Other Player", "team": "chiefs", "pos": "WR", "raw": 80, "archetype": "Deep Threat"},
    ])
    defense = pd.DataFrame([
        {"player": "Player B", "team": "ravens", "pos": "CB", "raw": 85, "archetype": "Lockdown Corner"},
    ])
    roster = build_team_vector("RAVENS", offense, defense, stats={})
    assert [player["name"] for player in roster] == ["Player A", "Player B"]
    assert roster[0] == {
        "name": "Player A", "position": "QB", "archetype": "Dual Threat", "raw": 90,
        "label": "Player A (QB, Dual Threat)",
    }
