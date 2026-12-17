from engine.inference import conditional_insights


# Check inclusive thresholds, both directions, and the order of the notes.
def test_conditional_insights_reports_matchup_edges_in_order():
    features = {
        "a_pass_off_vs_b_pass_def": 8,
        "b_pass_off_vs_a_pass_def": 9,
        "a_wr_vs_b_cb": 9,
        "b_wr_vs_a_cb": 10,
        "a_run_game_vs_b_front": 25,
        "b_run_game_vs_a_front": 24,
        "a_pass_pro_vs_b_rush": -14,
        "b_pass_pro_vs_a_rush": -15,
    }
    assert conditional_insights({}, {}, "ravens", "chiefs", features) == [
        "RAVENS has a measurable passing-game edge against CHIEFS's pass defense.",
        "CHIEFS has a measurable passing-game edge against RAVENS's pass defense.",
        "CHIEFS receivers have a rating edge over RAVENS's corner group.",
        "The RAVENS run game and line match up well against the CHIEFS front.",
        "The CHIEFS pass protection is a pressure risk against the RAVENS rush profile.",
    ]


# Use the existing archetype fallback only when team A has the edge.
def test_conditional_insights_falls_back_when_no_feature_qualifies():
    stronger = {"team_elite_archetype_count": 2}
    weaker = {"team_elite_archetype_count": 1}
    assert conditional_insights(stronger, weaker, "ravens", "chiefs") == [
        "RAVENS carries the stronger high-impact archetype profile.",
    ]
    assert conditional_insights(weaker, stronger, "chiefs", "ravens") == []
