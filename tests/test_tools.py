import pytest

from pcoach import chart, tools


def test_pot_odds_is_bet_over_final_pot():
    assert tools.pot_odds(60, 40)["needed_equity_pct"] == 28.6   # 40 / (60 + 40 + 40)


def test_mdf_and_bet_size():
    assert tools.mdf(100, 50)["mdf_pct"] == 66.7                 # 100 / 150
    size = tools.bet_size(100, 50)
    assert size["bet_pct_of_pot"] == 50.0
    assert size["balanced_bluff_share_pct"] == 25.0              # 50 / 200


def test_bad_inputs_raise():
    with pytest.raises(ValueError):
        tools.pot_odds(10, 0)


def test_river_equity_is_exact_and_obvious():
    # Hero has the nut flush on the river: nothing in this range can beat it.
    result = tools.equity(["Ah", "Kh"], ["Qh", "7h", "2h", "9c", "4d"], "QQ, 77, JTs")
    assert result["equity_pct"] == 100.0 and result["method"] == "exact"


def test_flop_equity_enumerates_runouts():
    # Top pair against a set is far behind but not dead. A river-only shortcut would say 0.
    result = tools.equity(["Ah", "Qd"], ["Qs", "8c", "3h"], "88")
    assert result["method"] == "exact"
    assert 0 < result["equity_pct"] < 10


def test_same_input_same_number():
    a = tools.equity(["Jh", "Td"], ["Ts", "7h", "2c"], ["TT+, ATs, AKs", "77, 22, 98s"])
    b = tools.equity(["Jh", "Td"], ["Ts", "7h", "2c"], ["TT+, ATs, AKs", "77, 22, 98s"])
    assert a == b and a["opponents"] == 2


def test_range_read_counts_and_blockers():
    # Hero holds the Ah, so villain can have 3 combos of AA, not 6.
    result = tools.range_read(["Ah", "Qd"], ["Qs", "8c", "3h"], "AA")
    assert result["combos"] == 3 and result["beat_hero"] == 3


def test_range_read_flags_hands_that_come_back():
    result = tools.range_read(["Ah", "Qd"], ["Qs", "8c", "3h", "5d"], "88, 76s, KK", previous_range="88, 76s")
    assert result["subset_of_previous"] is False
    assert result["count_not_in_previous_range"] == 6           # six combos of KK were added


def test_chart_lookup():
    assert chart.preflop_chart(["Ah", "Qd"], "BTN", "open")["chart_action"] == "raise"
    assert chart.preflop_chart(["7c", "2d"], "UTG", "open")["chart_action"] == "fold"
    assert chart.preflop_chart(["As", "Ks"], "BB", "facing_raise")["chart_action"] == "raise"


# ---- experiment 2 ------------------------------------------------------------
def test_board_texture_ace_king_board_gives_the_raiser_the_strongest_hands():
    from pcoach import chart
    big_blind = chart.villain_start_range("BB", "call")["range"]
    facts = tools.board_texture(["Ac", "Kd", "4h"], chart.OPEN["BTN"], {"villain1": big_blind}, ["Js", "Ts"])
    assert facts["high_cards"] == 2 and facts["paired"] is False and facts["suits"] == "all different"
    assert facts["hero_range_very_strong_pct"] > facts["villain1_range_very_strong_pct"]
    assert facts["nut_advantage"] == "hero"


def test_board_texture_low_board_gives_the_caller_the_strongest_hands():
    from pcoach import chart
    big_blind = chart.villain_start_range("BB", "call")["range"]
    facts = tools.board_texture(["7c", "5d", "2h"], chart.OPEN["BTN"], {"villain1": big_blind})
    assert facts["high_cards"] == 0 and facts["nut_advantage"] == "opponent"


def test_range_read_splits_a_betting_range_into_value_and_bluffs():
    r = tools.range_read(["Ah", "Qd"], ["Qs", "8c", "3h", "5d", "Kc"], "88, 33, KQs, JTs, 76s", bluffs="JTs, 76s")
    assert r["bluff_combos"] == 8 and r["value_combos"] == r["combos"] - 8
    assert r["bluff_share_pct"] == round(100 * 8 / r["combos"], 1)
    none = tools.range_read(["Ah", "Qd"], ["Qs", "8c", "3h", "5d", "Kc"], "88, 33", bluffs="")
    assert none["bluff_combos"] == 0


def test_bluffs_must_be_part_of_the_range():
    import pytest
    with pytest.raises(ValueError):
        tools.range_read(["Ah", "Qd"], ["Qs", "8c", "3h", "5d", "Kc"], "88, 33", bluffs="JTs")


def test_river_makeup_sorts_a_range_by_what_it_holds():
    # Board 8s 6c 4d Qh Qc. T9s had a gutshot on the turn and missed; AJs never had a draw.
    m = tools.river_makeup("AQs, 66, 77, 98s, T9s, AJs", ["8s", "6c", "4d", "Qh", "Qc"], ["Ah", "Kd"])
    assert m["very_strong_hands"] == ["AQs", "66"] and m["weaker_pair_hands"] == ["77", "98s"]
    assert m["missed_draw_hands"] == ["T9s"] and m["missed_draw_combos"] == 4
    assert m["other_no_pair_hands"] == ["AJs"]
    total = sum(m[k] for k in m if k.endswith("_combos"))
    assert total == m["combos"]


def test_river_makeup_finds_a_missed_flush_draw():
    m = tools.river_makeup("KhJh, 7c6c", ["Ah", "9h", "4c", "2s", "8d"])
    assert m["missed_draw_combos"] == 1 and m["other_no_pair_combos"] == 1
