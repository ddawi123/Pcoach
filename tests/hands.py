"""Parsed hands used by the tests (the shape the parser returns)."""
import copy

from pcoach import checks
from pcoach.validator import key_decisions

from fake_llm import calls, says, tool_results


def heads_up():
    """Sample hand 01: hero AhQd on the button against the big blind; hero calls a river bet."""
    return copy.deepcopy({
        "live_play": False,
        "stakes": {"small_blind": 1, "big_blind": 2},
        "players": [{"id": "hero", "position": "BTN", "stack": 200},
                    {"id": "villain1", "position": "BB", "stack": 200}],
        "hero_cards": ["Ah", "Qd"],
        "dead_money_preflop": 1,
        "streets": [
            {"name": "preflop", "cards": [], "actions": [
                {"player": "hero", "action": "raise", "amount": 6},
                {"player": "villain1", "action": "call", "amount": None}]},
            {"name": "flop", "cards": ["Qs", "8c", "3h"], "actions": [
                {"player": "villain1", "action": "check", "amount": None},
                {"player": "hero", "action": "bet", "amount": 8},
                {"player": "villain1", "action": "call", "amount": None}]},
            {"name": "turn", "cards": ["5d"], "actions": [
                {"player": "villain1", "action": "check", "amount": None},
                {"player": "hero", "action": "check", "amount": None}]},
            {"name": "river", "cards": ["Kc"], "actions": [
                {"player": "villain1", "action": "bet", "amount": 22},
                {"player": "hero", "action": "call", "amount": None}]},
        ],
        "reads": None, "missing": [], "ignored_instructions": [],
    })


HEADS_UP_RANGES = {
    ("villain1", "preflop"): "22-JJ, AQs-ATs, KQs-KTs, QJs, QTs, JTs, T9s, 98s, AQo, A9s-A2s, K9s-K8s, Q9s, "
                             "J9s, 87s, 76s, AJo-ATo, KQo-KJo",
    ("villain1", "flop"): "88, 33, AQs, KQs, QJs, QTs, Q9s, 99, JTs, T9s, 98s, 87s, 76s, A8s",
    ("villain1", "turn"): "88, 33, AQs, KQs, QJs, QTs, Q9s, 99, JTs, T9s, 98s, 87s, 76s, A8s",
    ("villain1", "river"): "88, 33, KQs, QJs, JTs, T9s, 76s",
}


def three_way():
    """Sample hand 02: hero JhTd in the big blind against the cutoff and the button."""
    return copy.deepcopy({
        "live_play": False,
        "stakes": {"small_blind": 1, "big_blind": 2},
        "players": [{"id": "hero", "position": "BB", "stack": None},
                    {"id": "villain1", "position": "CO", "stack": None},
                    {"id": "villain2", "position": "BTN", "stack": None}],
        "hero_cards": ["Jh", "Td"],
        "dead_money_preflop": 1,
        "streets": [
            {"name": "preflop", "cards": [], "actions": [
                {"player": "villain1", "action": "raise", "amount": 6},
                {"player": "villain2", "action": "call", "amount": None},
                {"player": "hero", "action": "call", "amount": None}]},
            {"name": "flop", "cards": ["Ts", "7h", "2c"], "actions": [
                {"player": "hero", "action": "check", "amount": None},
                {"player": "villain1", "action": "bet", "amount": 12},
                {"player": "villain2", "action": "call", "amount": None},
                {"player": "hero", "action": "call", "amount": None}]},
            {"name": "turn", "cards": ["2d"], "actions": [
                {"player": "hero", "action": "check", "amount": None},
                {"player": "villain1", "action": "check", "amount": None},
                {"player": "villain2", "action": "check", "amount": None}]},
            {"name": "river", "cards": ["Ac"], "actions": [
                {"player": "hero", "action": "check", "amount": None},
                {"player": "villain1", "action": "bet", "amount": 40},
                {"player": "villain2", "action": "fold", "amount": None},
                {"player": "hero", "action": "fold", "amount": None}]},
        ],
        "reads": None, "missing": [], "ignored_instructions": [],
    })


THREE_WAY_RANGES = {
    ("villain1", "preflop"): "44+, A2s+, K9s+, Q9s+, J9s+, T9s, 98s, 87s, ATo+, KJo+, QJo",
    ("villain2", "preflop"): "22-JJ, AQs-ATs, KQs-KTs, QJs, QTs, JTs, T9s, 98s, AQo",
    ("villain1", "flop"): "TT+, 77, ATs, KTs, QTs, JTs, T9s, AKs, AQs, AKo, AQo, 98s",
    ("villain2", "flop"): "77, 22, 88, 99, JJ, ATs, KTs, QTs, JTs, T9s, 98s",
    ("villain1", "turn"): "TT+, 77, ATs, KTs, QTs, JTs, T9s, AKs, AQs, AKo, AQo, 98s",
    ("villain2", "turn"): "77, 22, 88, 99, JJ, ATs, KTs, QTs, JTs, T9s, 98s",
    ("villain1", "river"): "AA, TT, 77, ATs, AKs, AQs, AKo, AQo, 98s",
}


def honest_script(replay, ranges, summary=None, hand=None, river_bluffs=""):
    """Replies of a model that behaves correctly: calls the right tools and copies their numbers.

    Returns {street: [steps]} plus 'summary', so a test can swap one step for a faulty one.
    """
    script = {}
    for d in key_decisions(replay):
        street = d["street"]
        first = []
        if checks.preflop_situation(d):
            first.append(("preflop_chart", {"player": "hero", "situation": checks.preflop_situation(d)}))
        bettor = _river_bettor(d)
        for player in d["opponents_in"]:
            args = {"player": player, "street": street, "range": ranges[(player, street)]}
            if player == bettor:
                args["bluffs"] = river_bluffs
            first.append(("range_read", args))
        if checks.uses_price(d):
            first.append(("pot_odds", {"pot": d["pot_before_bet"], "bet": d["to_call"]}))
        if checks.bet_or_check(d):
            first.append(("board_texture", {"street": street}))
        if d["situation"] == "betting" and street != "preflop":
            first.append(("bet_size", {"pot": d["pot_now"], "bet": d["amount"]}))
        steps = [calls(*first)]
        if checks.uses_price(d):
            args = {"street": street}
            for n, player in enumerate(d["opponents_in"], start=1):
                args[f"villain{n}_range"] = ranges[(player, street)]
            steps.append(calls(("equity", args)))
        steps.append(_answer(d, no_bluffs=bool(bettor) and not river_bluffs))
        script[street] = steps
    script["summary"] = [says(summary or {"headline": "A reasonable hand.", "biggest_mistake_street": None,
                                          "pattern_note": None})]
    return script


def _river_bettor(d):
    """In the test hands the river bettor is villain1 whenever hero faces a river bet."""
    if d["street"] == "river" and d["situation"] == "facing_bet":
        return "villain1" if "villain1" in d["opponents_in"] else d["opponents_in"][0]
    return None


def _answer(d, no_bluffs=False):
    def step(contents):
        results = tool_results(contents)
        review = {"street": d["street"], "baseline_action": d["action"], "hero_action_rating": "good",
                  "numbers": {"needed_equity_pct": None, "equity_pct": None, "mdf_pct": None},
                  "ranges": {}, "alternative_read": None,
                  "explanation": "The range was counted and the numbers were checked.",
                  "exploit_note": None, "leak_tag": None}
        if checks.preflop_situation(d):
            chart_action = results["preflop_chart"]["chart_action"]
            review["baseline_action"] = chart_action
            review["hero_action_rating"] = "good" if chart_action == d["action"] else "mistake"
        elif checks.uses_price(d):
            need = results["pot_odds"]["needed_equity_pct"]
            equity = results["equity"]["equity_pct"]
            want = checks.expected_from_numbers(d, equity)
            review["numbers"].update(needed_equity_pct=need, equity_pct=equity)
            review["baseline_action"] = "fold" if want["zone"] == "fold" else "call"
            review["hero_action_rating"] = sorted(want["rating"])[-1]
            review["explanation"] = f"You needed {need}% equity and had {equity}% against this range."
        if checks.bet_or_check(d):
            review["nut_advantage"] = results["board_texture"]["nut_advantage"]
            review["recommendation"] = {"frequency_estimate": "mostly this action, roughly 70 to 80% of the time",
                                        "size": d["amount"] or None,
                                        "size_reason": "A small bet fits this board." if d["amount"] else None}
        if no_bluffs:
            review["no_bluffs_reason"] = "This player only bets the river with a made hand."
        return says(review)
    return step


def flatten(script):
    order = ["preflop", "flop", "turn", "river", "summary"]
    return [step for street in order for step in script.get(street, [])]
