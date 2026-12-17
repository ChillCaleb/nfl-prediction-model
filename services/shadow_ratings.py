"""Adapt verified PostgreSQL sources to the existing player-rating functions."""

from dataclasses import dataclass
from math import isfinite

from Legacy_Files.Ratings.Defense.cb import rate_cb
from Legacy_Files.Ratings.Defense.dl import rate_dl
from Legacy_Files.Ratings.Defense.lb import rate_lb
from Legacy_Files.Ratings.Defense.safety import rate_safety
from Legacy_Files.Ratings.Offense.qb import rate_qb
from Legacy_Files.Ratings.Offense.rb import rate_rb
from Legacy_Files.Ratings.Offense.te import rate_te
from Legacy_Files.Ratings.Offense.wr import rate_wr
from database.stint_queries import StintRatingSources


POSITIONS = {
    "QB": "QB", "RB": "RB", "WR": "WR", "TE": "TE", "CB": "CB",
    "FS": "S", "SS": "S", "LB": "LB", "DE": "DL", "DT": "DL", "NT": "DL",
}


class RatingInputsUnavailable(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class TrialRating:
    position: str
    raw: float
    archetype: str | None = None


# Keep an absent upstream statistic distinct from an observed zero.
def _number(value, field: str) -> float:
    if value is None or not isfinite(float(value)):
        raise RatingInputsUnavailable(f"Missing {field}")
    return float(value)


# Sum a weekly field only when every game supplies a value.
def _total(sources: StintRatingSources, field: str) -> float:
    return sum(_number(getattr(game, field), field) for game in sources.game_stats)


# Translate regular-season advanced data without borrowing it from another stint.
def _advanced(sources: StintRatingSources, field: str) -> float:
    return _number(getattr(sources.team_season_advanced, field, None), field)


# Choose a formula only when the observed position has one unambiguous mapping.
def _rating_position(sources: StintRatingSources) -> str:
    labels = {row.source_position for row in sources.game_snaps}
    positions = {POSITIONS.get(label) for label in labels if label}
    if len(positions) != 1 or None in positions:
        raise RatingInputsUnavailable("No single supported snap position")
    return positions.pop()


# Supply the quarterback's base passing and advanced rushing inputs.
def _quarterback(sources: StintRatingSources) -> tuple[float, str | None]:
    passing = {legacy: _total(sources, field) for legacy, field in {
        "Att": "passing_attempts", "Cmp": "passing_completions", "Yds": "passing_yards",
        "TD": "passing_touchdowns", "Int": "interceptions_thrown", "1D": "passing_first_downs",
    }.items()}
    if passing["Att"] <= 0:
        raise RatingInputsUnavailable("No passing attempts")
    rushing_yards = _total(sources, "rushing_yards")
    broken_tackles = _advanced(sources, "rushing_broken_tackles") if _total(sources, "rushing_attempts") else 0
    return rate_qb(passing, {}, {"Yds": rushing_yards, "BrkTkl": broken_tackles}), None


# Assemble receiving totals and translate the stored drop fraction to percent points.
def _receiving(sources: StintRatingSources) -> dict[str, float]:
    targets = _total(sources, "targets")
    return {
        "Tgt": targets,
        "Rec": _total(sources, "receptions"),
        "Yds": _total(sources, "receiving_yards"),
        "Drop%": 100 * _advanced(sources, "receiving_drop_rate") if targets else 0,
    }


# Supply the running-back formula's literal legacy column names.
def _running_back(sources: StintRatingSources) -> tuple[float, str | None]:
    yards = _total(sources, "rushing_yards")
    carries = _total(sources, "rushing_attempts")
    if carries <= 0:
        raise RatingInputsUnavailable("No rushing attempts")
    combo = {legacy: _total(sources, field) for legacy, field in {
        "('Rushing', 'TD')": "rushing_touchdowns",
        "('Rushing', '1D')": "rushing_first_downs",
        "('Unnamed: 31_level_0', 'Fmb')": "fumbles_total",
        "('Receiving', 'TD')": "receiving_tds",
        "('Receiving', '1D')": "receiving_first_downs",
    }.items()}
    combo["('Rushing', 'Y/A')"] = round(yards / carries, 1)
    rushing = {"Yds": yards, "BrkTkl": _advanced(sources, "rushing_broken_tackles")}
    return rate_rb(combo, rushing, _receiving(sources), return_archetype=True)


# Build the WR or TE inputs while keeping their existing first-down semantics.
def _receiver(sources: StintRatingSources, position: str) -> tuple[float, str | None]:
    receiving = _receiving(sources)
    if receiving["Rec"] <= 0:
        raise RatingInputsUnavailable("No receptions")
    receiving["1D"] = _advanced(sources, "receiving_first_downs")
    if position == "TE":
        receiving["YAC/R"] = _advanced(sources, "receiving_yac_per_reception")
        return rate_te(receiving, return_archetype=True)
    receiving["TD"] = _total(sources, "receiving_tds")
    receiving["YAC"] = _advanced(sources, "receiving_yards_after_catch")
    receiving["ADOT"] = _advanced(sources, "average_depth_of_target")
    return rate_wr(receiving, return_archetype=True)


# Pass the explicitly mapped coverage and tackle inputs to the position formula.
def _defender(sources: StintRatingSources, position: str) -> tuple[float, str | None]:
    if not {g.game_id for g in sources.game_stats} <= {g.game_id for g in sources.game_snaps}:
        raise RatingInputsUnavailable("Missing game snap rows")
    snaps = sum(_number(game.defense_snaps, "defense_snaps") for game in sources.game_snaps)
    if snaps <= 0:
        raise RatingInputsUnavailable("No defensive snaps")
    base = {
        "Pos": position,
        "Int": _total(sources, "interceptions_on_defense"),
        "PD": _total(sources, "passes_defended"),
        "Comb": _advanced(sources, "combined_tackles"),
        "MTkl": _advanced(sources, "missed_tackles"),
        "Sk": _total(sources, "defensive_sacks"),
        "TFL": _total(sources, "tackles_for_loss"),
    }
    targets = _advanced(sources, "coverage_targets")
    if position == "CB":
        detail = {"Tgt": targets, "Rat": _advanced(sources, "passer_rating_allowed")}
        return rate_cb(base, detail, snaps), None

    coverage = {
        "snap_count": snaps, "targets": targets,
        "completions": _advanced(sources, "coverage_completions_allowed"),
        "pressures": _advanced(sources, "pressures"),
    }
    if position == "S":
        return rate_safety(base, target_rate=100 * targets / snaps, **coverage), None

    formula = rate_lb if position == "LB" else rate_dl
    return formula(base, tfl=base["TFL"], **coverage), None


# Calculate one raw trial rating, or explain why the source is incomplete.
def calculate_shadow_player_rating(sources: StintRatingSources) -> TrialRating:
    if not sources.game_stats:
        raise RatingInputsUnavailable("No regular-season player game stats")
    position = _rating_position(sources)
    if position == "QB":
        raw, archetype = _quarterback(sources)
    elif position == "RB":
        raw, archetype = _running_back(sources)
    elif position in {"WR", "TE"}:
        raw, archetype = _receiver(sources, position)
    else:
        raw, archetype = _defender(sources, position)
    return TrialRating(position, _number(raw, "raw rating"), archetype)


# Keep the passer and rusher rows separate so the existing unit formula can average them.
def offensive_line_inputs(sources: StintRatingSources) -> tuple[float | None, float | None, float]:
    attempts = _total(sources, "passing_attempts")
    sacks = _total(sources, "sacks_suffered")
    sack_rate = round(100 * sacks / (attempts + sacks), 1) if attempts else None
    yards_before_contact = getattr(
        sources.team_season_advanced, "rushing_yards_before_contact_per_attempt", None,
    )
    return sack_rate, yards_before_contact, _total(sources, "rushing_first_downs")
