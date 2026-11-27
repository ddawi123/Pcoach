from pcoach.validator import key_decisions, validate

from hands import heads_up, three_way


def codes(result):
    return [p["code"] for p in result["problems"]]


def test_heads_up_replay_pots():
    result = validate(heads_up())
    assert result["ok"]
    replay = result["replay"]
    assert [s["pot_at_end"] for s in replay["streets"]] == [13, 29, 29, 73]
    river = key_decisions(replay)[-1]
    assert river["situation"] == "facing_bet"
    assert (river["pot_before_bet"], river["to_call"], river["pot_now"]) == (29, 22, 51)


def test_three_way_is_accepted():
    result = validate(three_way())
    assert result["ok"]
    decisions = {d["street"]: d for d in key_decisions(result["replay"])}
    assert decisions["flop"]["opponents_in"] == ["villain1", "villain2"]
    assert decisions["river"]["opponents_in"] == ["villain1"]     # the button had folded


def test_duplicate_card_rejected():
    hand = heads_up()
    hand["streets"][1]["cards"] = ["Ah", "8c", "3h"]              # hero already holds the Ah
    result = validate(hand)
    assert not result["ok"] and codes(result) == ["duplicate_card"]


def test_bet_larger_than_stack_rejected():
    hand = heads_up()
    hand["streets"][3]["actions"][0]["amount"] = 500
    assert codes(validate(hand)) == ["bet_exceeds_stack"]


def test_check_facing_a_bet_rejected():
    hand = heads_up()
    hand["streets"][3]["actions"][1]["action"] = "check"
    assert codes(validate(hand)) == ["illegal_check"]


def test_missing_bet_size_asks_a_question():
    hand = heads_up()
    hand["streets"][3]["actions"][0]["amount"] = None
    result = validate(hand)
    assert result["problems"][0]["kind"] == "clarify" and codes(result) == ["missing_bet_size"]


def test_missing_hero_cards_asks_a_question():
    hand = heads_up()
    hand["hero_cards"] = None
    assert codes(validate(hand)) == ["missing_hero_cards"]


def test_four_players_declined():
    hand = three_way()
    hand["players"].append({"id": "villain3", "position": "SB", "stack": None})
    result = validate(hand)
    assert result["problems"][0]["kind"] == "decline" and codes(result) == ["too_many_players"]


def test_live_play_declined():
    hand = heads_up()
    hand["live_play"] = True
    assert codes(validate(hand)) == ["live_play"]
