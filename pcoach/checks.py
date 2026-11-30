"""Verification: plain code that checks the coach's work before the player sees it.

Four kinds of check run on every street review. Experiment 1 added one that requires an
exploit note whenever the player gave a read. Experiment 2 added checks for bet-or-check
decisions: board_texture was called, nut_advantage matches it, the rating agrees with the
baseline, and a recommended bet size was checked with bet_size.
  1. required tools  - the right calculators were called, with inputs that match the hand
  2. range narrowing - each opponent's range is a subset of their range on the street before
  3. number check    - every percentage in the text came from a tool result
  4. verdict check   - the verdict follows from the numbers
"""
import re

from .memory import LEAK_TAGS

CLOSE_MARGIN = 3.0   # equity within this many points of the price counts as a close decision
TOLERANCE = 0.15     # a quoted number may differ from the tool number by rounding only
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)")

ACTIONS = {"fold", "call", "raise", "bet", "check", "unknown"}
RATINGS = {"good", "close", "mistake", "unknown"}


def _same(a, b, tol=TOLERANCE):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


def needed_equity(decision: dict) -> float:
    return round(100.0 * decision["to_call"] / (decision["pot_now"] + decision["to_call"]), 1)


def preflop_situation(decision: dict) -> str | None:
    """'open', 'facing_raise', or None when the chart does not cover the spot (3-bet pots)."""
    if decision["street"] != "preflop":
        return None
    return {0: "open", 1: "facing_raise"}.get(decision["raises_before"])


def uses_price(decision: dict) -> bool:
    """True when the decision is judged by pot odds against equity."""
    if decision["situation"] != "facing_bet":
        return False
    return decision["street"] != "preflop" or preflop_situation(decision) is None


def bet_or_check(decision: dict) -> bool:
    """True for a decision after the flop where nobody has bet and hero bets or checks (experiment 2)."""
    return decision["street"] != "preflop" and decision["situation"] in ("betting", "checking")


def size_call(box, street, pot, size):
    """The successful bet_size call on this street for this pot and bet size, if there is one."""
    for call in reversed(box.calls_for(street)):
        if (call["name"] == "bet_size" and "error" not in call["result"]
                and _same(call["args"].get("pot"), pot, 0.01) and _same(call["args"].get("bet"), size, 0.01)):
            return call
    return None


def expected_from_numbers(decision: dict, equity_pct: float) -> dict:
    """What the numbers say for a facing-a-bet decision."""
    need = needed_equity(decision)
    hero = decision["action"]
    if equity_pct >= need + CLOSE_MARGIN:
        return {"zone": "continue", "baseline": {"call", "raise"},
                "rating": {"mistake"} if hero == "fold" else {"good"}}
    if equity_pct <= need - CLOSE_MARGIN:
        return {"zone": "fold", "baseline": {"fold"},
                "rating": {"good"} if hero == "fold" else {"mistake"}}
    return {"zone": "close", "baseline": {"fold", "call", "raise"}, "rating": {"good", "close"}}


# With no read, a river betting range may hold at most this many times the balanced bluff share.
BLUFF_SHARE_LIMIT = 1.5


def river_bettor(hand: dict, decision: dict) -> str | None:
    """The opponent whose river bet or raise hero must answer (experiment 3), else None."""
    if decision["street"] != "river" or decision["situation"] != "facing_bet":
        return None
    actions = next((s.get("actions") or [] for s in hand.get("streets", []) if s.get("name") == "river"), [])
    bets = [a["player"] for a in actions if a.get("action") in ("bet", "raise") and a.get("player") != "hero"]
    return bets[-1] if bets and bets[-1] in decision["opponents_in"] else None


def expected_leak_tag(decision: dict, rating: str, chart_action: str | None, ranges: dict | None = None,
                      baseline: str | None = None, hero_raised_preflop: bool = False) -> str | None:
    """Leak tags that code can decide on its own. Returns '' when the model's tag should be kept."""
    if rating != "mistake":
        return None
    if bet_or_check(decision) and baseline in ("bet", "check") and baseline != decision["action"]:
        # Since experiment 3: the label follows the counted range, not the model's wording.
        infos = [i for i in (ranges or {}).values() if i and "beat_hero" in i]
        if not infos:
            return ""
        ahead = sum(i["lose_to_hero"] for i in infos) > sum(i["beat_hero"] for i in infos)
        if decision["action"] == "check":        # baseline was bet
            return "missed_value_bet" if ahead else ("missed_cbet" if hero_raised_preflop else None)
        return None if ahead else "bluffs_wrong_spot"   # hero bet, baseline was check
    hero, street = decision["action"], decision["street"]
    if chart_action:
        if chart_action == "fold":
            return "loose_preflop"
        if hero == "fold":
            return "tight_preflop"
        if chart_action == "raise" and hero == "call":
            return "passive_preflop"
        return "loose_preflop"
    if uses_price(decision):
        if hero == "fold":
            return "folds_too_much"
        return f"calls_too_light_{street}" if street != "preflop" else "loose_preflop"
    return ""


def quoted_percentages(text: str) -> list:
    return [(m.group(1), float(m.group(1))) for m in PERCENT.finditer(text or "")]


def number_check(texts: list, allowed: set) -> list:
    """Every percentage in the texts must equal a tool result (to rounding)."""
    failures = []
    for text in texts:
        for raw, value in quoted_percentages(text):
            tol = TOLERANCE if "." in raw else 0.5  # "67%" may stand for 67.1 or 66.6
            if not any(abs(value - a) <= tol for a in allowed):
                failures.append(f"The text says {raw}% but no tool returned that number. "
                                f"Quote only numbers a tool returned, or remove it.")
    return failures


def check_street(decision: dict, review: dict, box, read: str | None = None) -> list:
    """Return a list of failure messages. An empty list means the review is accepted."""
    failures = []
    street = decision["street"]
    calls = box.calls_for(street)
    ok_calls = [c for c in calls if "error" not in c["result"]]

    def last(name):
        found = [c for c in ok_calls if c["name"] == name]
        return found[-1] if found else None

    # ---- shape ---------------------------------------------------------
    if review.get("baseline_action") not in ACTIONS:
        failures.append(f"baseline_action must be one of {sorted(ACTIONS)}.")
    if review.get("hero_action_rating") not in RATINGS:
        failures.append(f"hero_action_rating must be one of {sorted(RATINGS)}.")
    if not str(review.get("explanation") or "").strip():
        failures.append("explanation is empty.")
    tag = review.get("leak_tag")
    if tag not in (None, "") and tag not in LEAK_TAGS:
        failures.append(f"leak_tag '{tag}' is not in the allowed list.")
    numbers = review.get("numbers") or {}
    # Experiment 1: a read from the player must be answered on every street.
    if read and not str(review.get("exploit_note") or "").strip():
        failures.append("The player gave a read, so exploit_note must not be empty: say how the read changes "
                        "this street, or that it does not apply here.")

    # ---- 1. required tools, with inputs that match the hand --------------
    equity_down = box.unavailable("equity", street)
    for player in decision["opponents_in"]:
        if not box.registered(player, street):
            failures.append(f"Call range_read for {player} on the {street} before answering.")
    chart_action = None
    situation = preflop_situation(decision)
    if situation:
        call = next((c for c in reversed(ok_calls) if c["name"] == "preflop_chart"
                     and c["args"].get("player") == "hero"), None)
        if not call:
            failures.append("Call preflop_chart for hero before answering.")
        else:
            chart_action = call["result"]["chart_action"]
    main_equity = None
    if uses_price(decision):
        need = needed_equity(decision)
        call = last("pot_odds")
        if not call:
            failures.append("Call pot_odds before answering.")
        elif not _same(call["result"]["needed_equity_pct"], need):
            failures.append(f"pot_odds was called with pot={call['args'].get('pot')}, bet={call['args'].get('bet')}. "
                            f"For this decision use pot={decision['pot_before_bet']:g} (the pot before the bet "
                            f"hero is facing) and bet={decision['to_call']:g} (what hero must call).")
        if not _same(numbers.get("needed_equity_pct"), need):
            failures.append("numbers.needed_equity_pct must be the pot_odds result.")
        main_equity = box.main_equity(street, decision["opponents_in"])
        if equity_down:
            if numbers.get("equity_pct") is not None:
                failures.append("The equity tool is unavailable, so numbers.equity_pct must be null.")
            if review.get("baseline_action") != "unknown" or review.get("hero_action_rating") != "unknown":
                failures.append("The equity tool is unavailable: set baseline_action and hero_action_rating "
                                "to 'unknown' and say equity could not be computed.")
        elif main_equity is None:
            failures.append("Call equity with the same range(s) you registered with range_read for this street.")
        elif not _same(numbers.get("equity_pct"), main_equity):
            failures.append("numbers.equity_pct must be the equity result for the registered range(s).")
    if decision["situation"] == "betting" and street != "preflop":
        if not last("bet_size"):
            failures.append("Call bet_size before answering.")
        elif not size_call(box, street, decision["pot_now"], decision["amount"]):
            failures.append(f"Call bet_size for hero's bet: pot={decision['pot_now']:g} and bet={decision['amount']:g}.")

    # ---- experiment 2: bet-or-check decisions ----------------------------
    reco = review.get("recommendation") or {}
    if bet_or_check(decision) and not review.get("fallback"):
        texture = last("board_texture")
        if box.unavailable("board_texture", street):
            pass
        elif not texture:
            failures.append("Call board_texture for this street before answering.")
        elif review.get("nut_advantage") != texture["result"]["nut_advantage"]:
            failures.append(f"nut_advantage must be '{texture['result']['nut_advantage']}', as board_texture returned.")
        if review.get("baseline_action") not in ("bet", "check", "unknown"):
            failures.append("Nobody has bet, so baseline_action must be 'bet' or 'check'.")
        elif review.get("baseline_action") != "unknown":
            agrees = review.get("baseline_action") == decision["action"]
            if agrees and review.get("hero_action_rating") == "mistake":
                failures.append("Hero did what the baseline says, so hero_action_rating cannot be 'mistake'.")
            if not agrees and review.get("hero_action_rating") == "good":
                failures.append("Hero did not do what the baseline says, so hero_action_rating must be "
                                "'close' or 'mistake'.")
        if not str(reco.get("frequency_estimate") or "").strip():
            failures.append("recommendation.frequency_estimate is required: words plus a rough range, your estimate.")
        if review.get("baseline_action") == "bet":
            size = reco.get("size")
            if not isinstance(size, (int, float)) or size <= 0:
                failures.append("baseline_action is 'bet', so recommendation.size must be a bet in chips.")
            elif not size_call(box, street, decision["pot_now"], size):
                failures.append(f"Call bet_size with pot={decision['pot_now']:g} and bet={size:g} to check the "
                                "size you recommend.")
            if not str(reco.get("size_reason") or "").strip():
                failures.append("recommendation.size_reason is required when the baseline is bet.")

    # ---- experiment 3: a river bet must come with a value / bluff split ----
    bettor = river_bettor(box.hand, decision)
    if bettor and (bettor, street) not in box.overrides:
        info = box.registered(bettor, street)
        if info and "bluff_combos" not in info:
            failures.append(f"Hero faces a river bet: call range_read for {bettor} again with 'bluffs' (the hands "
                            "betting as a bluff, or \"\" if none).")
        elif info and not read and info["bluff_share_pct"] > BLUFF_SHARE_LIMIT * needed_equity(decision):
            failures.append(f"{bettor}'s river betting range is {info['bluff_share_pct']}% bluffs. A balanced range has "
                            f"about {needed_equity(decision)}% and the player gave no read that this opponent bluffs "
                            "a lot. Call range_read again with fewer bluffs: keep only the most natural ones.")
        elif info and info["bluff_combos"] == 0 and not str(review.get("no_bluffs_reason") or "").strip():
            failures.append(f"{bettor}'s river betting range has no bluffs. Either add bluff hands that were in "
                            "the turn range, or give no_bluffs_reason.")

    # ---- 2. ranges only narrow ------------------------------------------
    for player in decision["opponents_in"]:
        info = box.registered(player, street)
        if info and info.get("count_not_in_previous_range"):
            failures.append(f"{player}'s {street} range adds {info['count_not_in_previous_range']} combos that were "
                            f"not in their earlier range (for example {info['hands_not_in_previous_range'][:4]}). "
                            "A range can only narrow. Call range_read again with a subset.")

    # ---- 3. number check -------------------------------------------------
    alt = review.get("alternative_read") or {}
    # recommendation.frequency_estimate is left out on purpose: it is shown to the player as an estimate.
    texts = [review.get("explanation"), review.get("exploit_note"), alt.get("why"), reco.get("size_reason"),
             review.get("no_bluffs_reason")]
    failures += number_check(texts, box.allowed_percentages())

    # ---- 4. verdict follows from the numbers -----------------------------
    if chart_action:
        hero = decision["action"]
        if review.get("baseline_action") != chart_action:
            failures.append(f"The chart says {chart_action}, so baseline_action must be '{chart_action}'.")
        want = "good" if hero == chart_action else "mistake"
        if review.get("hero_action_rating") != want:
            failures.append(f"Hero chose {hero} and the chart says {chart_action}: hero_action_rating must be '{want}'.")
    elif uses_price(decision) and main_equity is not None and not equity_down:
        want = expected_from_numbers(decision, main_equity)
        if review.get("baseline_action") not in want["baseline"]:
            failures.append(f"Equity is {main_equity}% and {needed_equity(decision)}% is needed, so baseline_action "
                            f"must be one of {sorted(want['baseline'])}.")
        if review.get("hero_action_rating") not in want["rating"]:
            failures.append(f"Equity is {main_equity}% and {needed_equity(decision)}% is needed, and hero chose "
                            f"{decision['action']}: hero_action_rating must be one of {sorted(want['rating'])}.")
    return failures
