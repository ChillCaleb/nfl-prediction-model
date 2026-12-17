import joblib
import math
from operator import ge, le
import pandas as pd
from engine.player_injection import inject_all_teams
from engine.features import build_feature_row as build_model_feature_row, extract_archetype_flags
from app.console import slow_print
from app.groq import get_groq_api_keys, get_groq_model, post_groq_chat_completion
from app.groq_prompts import scouting_prompt

MODEL_PATH = "engine/rf_matchup_model.joblib"
GROQ_MODEL = get_groq_model()
DISPLAY_PROBABILITY_FLOOR = 0.005
OFFENSIVE_POSITIONS = {"QB", "RB", "WR", "TE", "OL"}
POSITION_GROUPS = {
    "quarterbacks": {"QB"},
    "backs": {"RB"},
    "receivers": {"WR", "TE"},
    "offensive_line": {"OL"},
    "corners": {"C", "CB", "DB", "LCB", "RCB"},
    "safeties": {"S", "SS", "FS"},
    "front": {"D", "DL", "DE", "DT", "EDGE", "NT", "LE", "RE", "LDE", "RDE", "L", "LB", "MLB", "ILB", "OLB", "WLB", "SLB", "LOLB", "ROLB"},
}


# Constrain a probability to the existing display bounds.
def bound_probability(probability, floor=DISPLAY_PROBABILITY_FLOOR):
    probability = float(probability)
    return min(max(probability, floor), 1 - floor)


# Format a bounded probability as a percentage.
def format_probability(probability, precision=2):
    return f"{bound_probability(probability):.{precision}%}"

# Estimate a unit advantage from the supplied matchup inputs.
def unit_advantage_prob(team_flag, opp_flag, weight=0.5):
    return 0.55 if team_flag and not opp_flag else 0.5 if team_flag and opp_flag else 0.45 if not team_flag and opp_flag else 0.5

# Convert a matchup feature edge to a probability.
def rating_edge_prob(edge, scale=35):
    return 1 / (1 + math.exp(-float(edge) / scale))


# Read a numeric matchup feature using the existing fallback.
def feature_value(features, key):
    if features is None or key not in features:
        return 0.0
    return float(features[key])


INSIGHT_RULES = (
    ("{side}_pass_off_vs_{other}_pass_def", ge, 8,
     "{team} has a measurable passing-game edge against {opponent}'s pass defense."),
    ("{side}_wr_vs_{other}_cb", ge, 10,
     "{team} receivers have a rating edge over {opponent}'s corner group."),
    ("{side}_run_game_vs_{other}_front", ge, 25,
     "The {team} run game and line match up well against the {opponent} front."),
    ("{side}_pass_pro_vs_{other}_rush", le, -15,
     "The {team} pass protection is a pressure risk against the {opponent} rush profile."),
)


# Derive matchup notes from the flags and features.
def conditional_insights(flags_a, flags_b, team_a, team_b, features=None):
    insights = []
    matchups = (("a", "b", team_a, team_b), ("b", "a", team_b, team_a))
    for key, compare, threshold, message in INSIGHT_RULES:
        for side, other, team, opponent in matchups:
            feature = key.format(side=side, other=other)
            if compare(feature_value(features, feature), threshold):
                insights.append(message.format(team=team.upper(), opponent=opponent.upper()))

    if not insights and flags_b["team_elite_archetype_count"] < flags_a["team_elite_archetype_count"]:
        insights.append(f"{team_a.upper()} carries the stronger high-impact archetype profile.")
    return insights

# Remove repeated player records for the scouting context.
def dedupe_players(players):
    seen = set()
    unique = []
    for player in players:
        key = (
            player.get("name", "").strip().lower(),
            player.get("position", "").strip().upper(),
            player.get("archetype", "").strip().lower(),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(player)
    return unique


# Select the highest-rated players for the requested positions.
def top_players(players, positions=None, limit=5):
    unique = dedupe_players(players)
    if positions:
        positions = {position.upper() for position in positions}
        unique = [
            player for player in unique
            if player.get("position", "").upper() in positions
        ]

    return sorted(
        unique,
        key=lambda player: float(player.get("raw") or 0.0),
        reverse=True,
    )[:limit]


# Format one player for a scouting note.
def format_player(player):
    raw = float(player.get("raw") or 0.0)
    return f"{player['name']} ({player['position']}, {player['archetype']}, rating {raw:.1f})"


# Format a position group for the scouting context.
def format_player_group(players):
    if not players:
        return "None identified"
    return "; ".join(format_player(player) for player in players)


# Build a team's personnel notes for the matchup summary.
def build_team_context(team, players):
    offense = top_players(players, OFFENSIVE_POSITIONS, limit=7)
    defense = top_players(
        players,
        POSITION_GROUPS["corners"] | POSITION_GROUPS["safeties"] | POSITION_GROUPS["front"],
        limit=7,
    )

    lines = [
        f"{team.upper()} top offense: {format_player_group(offense)}",
        f"{team.upper()} top defense: {format_player_group(defense)}",
    ]
    for group_name in ["quarterbacks", "backs", "receivers", "offensive_line", "corners", "safeties", "front"]:
        group_players = top_players(players, POSITION_GROUPS[group_name], limit=4)
        lines.append(f"{team.upper()} {group_name.replace('_', ' ')}: {format_player_group(group_players)}")

    return "\n".join(lines)


# Combine both teams' personnel notes with feature edges.
def build_matchup_context(team_a, team_b, team_data, features):
    context = [
        build_team_context(team_a, team_data[team_a]),
        build_team_context(team_b, team_data[team_b]),
        "",
        "Rating edges from the model feature row:",
        f"- {team_a.upper()} total team rating edge: {feature_value(features, 'diff_team_total_rating'):.1f}",
        f"- {team_a.upper()} passing offense vs {team_b.upper()} pass defense: {feature_value(features, 'a_pass_off_vs_b_pass_def'):.1f}",
        f"- {team_b.upper()} passing offense vs {team_a.upper()} pass defense: {feature_value(features, 'b_pass_off_vs_a_pass_def'):.1f}",
        f"- {team_a.upper()} WR/TE group vs {team_b.upper()} corners: {feature_value(features, 'a_wr_vs_b_cb'):.1f}",
        f"- {team_b.upper()} WR/TE group vs {team_a.upper()} corners: {feature_value(features, 'b_wr_vs_a_cb'):.1f}",
        f"- {team_a.upper()} run game and OL vs {team_b.upper()} front: {feature_value(features, 'a_run_game_vs_b_front'):.1f}",
        f"- {team_b.upper()} run game and OL vs {team_a.upper()} front: {feature_value(features, 'b_run_game_vs_a_front'):.1f}",
        f"- {team_a.upper()} pass protection vs {team_b.upper()} rush: {feature_value(features, 'a_pass_pro_vs_b_rush'):.1f}",
        f"- {team_b.upper()} pass protection vs {team_a.upper()} rush: {feature_value(features, 'b_pass_pro_vs_a_rush'):.1f}",
    ]
    return "\n".join(context)


# Request and print the optional matchup narrative.
def send_groq_summary(team_a, team_b, predicted_team, proba, rush, passthrow, sep, insights, analyst_context):
    if not get_groq_api_keys():
        print("❌ GROQ_API_KEY not found. Add it to .env, or set GROQ_API_KEY_FALLBACK / GROQ_API_KEYS.")
        return

    insights_block = "\n".join(["- " + i for i in insights])
    confidence = format_probability(proba)
    prompt = scouting_prompt(
        f"Preview {team_a} vs {team_b} in three short paragraphs. "
        "Explain each team's path to winning and the model's pick. Reflect its confidence.",
        ("Model prediction", f"{predicted_team} at {confidence} confidence"),
        ("Unit probabilities", (
            f"Rush {int(rush * 100)}%, pass {int(passthrow * 100)}%, "
            f"receiver separation {int(sep * 100)}%"
        )),
        ("Conditional insights", insights_block),
        ("Scouting notes", analyst_context),
    )

    try:
        res, key_source = post_groq_chat_completion({
            "model": GROQ_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.5,
        })
    except RuntimeError as exc:
        print(f"❌ Error generating Groq summary: {exc}")
        return

    print(f"\n================ AI MATCHUP SUMMARY ({key_source}) ================")
    try:
        content = res.json()["choices"][0]["message"]["content"].strip()
        slow_print(content)
    except Exception as e:
        print("❌ Error generating Groq summary:", e)
        print(res.text)

# Build the existing ordered feature inputs for two teams.
def build_feature_row(team_a, team_b, team_data):
    flags_a = extract_archetype_flags(team_data[team_a])
    flags_b = extract_archetype_flags(team_data[team_b])
    row = build_model_feature_row(team_a, team_b, team_data)
    return pd.DataFrame([row]), flags_a, flags_b

# Run the saved model and report the predicted matchup.
def simulate_matchup(team_a, team_b):
    team_data = inject_all_teams()
    if team_a not in team_data or team_b not in team_data:
        print("❌ One or both teams not found.")
        return

    model = joblib.load(MODEL_PATH)
    feature_row, flags_a, flags_b = build_feature_row(team_a, team_b, team_data)
    X_model = feature_row.drop(columns=["team_a", "team_b"])

    prediction = model.predict(X_model)[0]
    proba = bound_probability(model.predict_proba(X_model)[0][prediction])
    predicted_team = team_a if prediction == 1 else team_b

    print(f"\n=== ML MATCHUP SIMULATION ===")
    print(f"{team_a.upper()} vs {team_b.upper()}")
    print(f"Predicted Winner: {predicted_team.upper()}")
    print(f"Confidence: {format_probability(proba)}\n")

    features = X_model.iloc[0]
    rush_edge = rating_edge_prob(features["a_run_game_vs_b_front"], scale=60)
    pass_edge = rating_edge_prob(features["a_pass_off_vs_b_pass_def"], scale=35)
    coverage_gap = rating_edge_prob(features["a_wr_vs_b_cb"], scale=45)

    print("🔍 UNIT MATCHUP ESTIMATES")
    print(f"{team_a.upper()} Rush Edge → {int(rush_edge * 100)}% vs {team_b.upper()} Front")
    print(f"{team_a.upper()} Pass Threat → {int(pass_edge * 100)}% vs {team_b.upper()} Coverage")
    print(f"{team_a.upper()} WR Separation → {int(coverage_gap * 100)}% vs {team_b.upper()} DBs\n")

    print("⚠️ CONDITIONAL SCENARIOS")
    insights = conditional_insights(flags_a, flags_b, team_a, team_b, features)
    for insight in insights:
        print("-", insight)

    analyst_context = build_matchup_context(team_a, team_b, team_data, features)
    send_groq_summary(team_a, team_b, predicted_team, proba, rush_edge, pass_edge, coverage_gap, insights, analyst_context)


if __name__ == "__main__":
    a = input("Enter first team name: ").strip().lower()
    b = input("Enter second team name: ").strip().lower()
    simulate_matchup(a, b)
