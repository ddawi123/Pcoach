"""Checks a parsed hand with plain code and replays it street by street.

Nothing here uses AI. If the hand is impossible (duplicate card, bet larger than
a stack, illegal action) it is rejected with the specific reason. If something is
missing (a bet size, the hero's cards) the result carries a question for the player.
"""
from .cards import normalize_card, CardError
from .chart import normalize_position

STREETS = ["preflop", "flop", "turn", "river"]
BOARD_CARDS = {"preflop": 0, "flop": 3, "turn": 1, "river": 1}
MAX_PLAYERS = 3


class Problem(dict):
    """One thing wrong with the hand. kind is 'reject', 'clarify' or 'decline'."""

    def __init__(self, kind, code, message):
        super().__init__(kind=kind, code=code, message=message)


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def validate(hand: dict) -> dict:
    """Return {'ok', 'problems', 'replay'}. replay holds the pot and hero's decisions per street."""
    problems = []

    def stop():
        return {"ok": False, "problems": problems, "replay": None}

    if hand.get("live_play"):
        problems.append(Problem("decline", "live_play",
                                "PCoach only reviews finished hands. It does not give advice during a hand "
                                "that is still being played. Come back when the hand is over and I will review it."))
        return stop()

    # ---- players -------------------------------------------------------
    players = hand.get("players") or []
    ids = [p.get("id") for p in players]
    if "hero" not in ids:
        problems.append(Problem("clarify", "no_hero", "Which player are you, and what position were you in?"))
        return stop()
    if len(ids) != len(set(ids)):
        problems.append(Problem("reject", "duplicate_player", "The same player is listed twice."))
        return stop()
    if len(players) < 2:
        problems.append(Problem("clarify", "no_opponent", "Who was your opponent, and what position were they in?"))
        return stop()
    if len(players) > MAX_PLAYERS:
        problems.append(Problem("decline", "too_many_players",
                                f"This hand has {len(players)} players involved. PCoach supports up to "
                                f"{MAX_PLAYERS} players (you and two opponents). You can enter the hand from the "
                                "point where three or fewer players remain, with the pot at that point."))
        return stop()
    stacks, positions = {}, {}
    for p in players:
        try:
            positions[p["id"]] = normalize_position(p.get("position"))
        except ValueError:
            problems.append(Problem("clarify", "missing_position", f"What position was {p['id']} in?"))
        stack = _num(p.get("stack"))
        stacks[p["id"]] = stack  # None means unknown: stack checks are skipped
        if stack is not None and stack <= 0:
            problems.append(Problem("reject", "bad_stack", f"{p['id']} has a stack of {stack}."))
    if len(set(positions.values())) != len(positions):
        problems.append(Problem("reject", "duplicate_position", "Two players are in the same position."))

    # ---- cards ---------------------------------------------------------
    seen = {}

    def take(card_text, where):
        try:
            card = normalize_card(card_text)
        except CardError:
            problems.append(Problem("reject", "bad_card", f"'{card_text}' ({where}) is not a valid card."))
            return None
        if card in seen:
            problems.append(Problem("reject", "duplicate_card",
                                    f"The card {card} appears twice: in {seen[card]} and in {where}."))
            return None
        seen[card] = where
        return card

    hero_cards = hand.get("hero_cards") or []
    if len(hero_cards) != 2:
        problems.append(Problem("clarify", "missing_hero_cards", "What two cards did you hold?"))
    else:
        hero_cards = [take(c, "your hand") for c in hero_cards]

    streets = hand.get("streets") or []
    names = [s.get("name") for s in streets]
    if names != STREETS[:len(names)] or not names:
        problems.append(Problem("clarify", "street_order",
                                "I could not follow the streets. Please describe the hand in order: "
                                "preflop, flop, turn, river."))
        return stop()
    board = []
    boards = {}
    for s in streets:
        cards = s.get("cards") or []
        need = BOARD_CARDS[s["name"]]
        if len(cards) != need:
            problems.append(Problem("clarify", "missing_board",
                                    f"What card(s) came on the {s['name']}? I need {need}."))
        board = board + [take(c, f"the {s['name']}") for c in cards]
        boards[s["name"]] = list(board)

    blinds = hand.get("stakes") or {}
    sb, bb = _num(blinds.get("small_blind")), _num(blinds.get("big_blind"))
    if not sb or not bb:
        problems.append(Problem("clarify", "missing_blinds", "What were the blinds?"))

    if problems:
        return stop()

    # ---- replay the betting --------------------------------------------
    dead = _num(hand.get("dead_money_preflop")) or 0.0
    if dead < 0:
        problems.append(Problem("reject", "bad_dead_money", "Dead money cannot be negative."))
        return stop()
    pot = dead
    active = list(ids)
    all_in = set()
    invested = {i: 0.0 for i in ids}
    decisions, street_summaries = [], []

    for s in streets:
        name = s["name"]
        put_in = {i: 0.0 for i in ids}
        current_bet = 0.0
        raises = 0
        street_start_pot = pot
        if name == "preflop":
            for i in ids:
                blind = sb if positions[i] == "SB" else bb if positions[i] == "BB" else 0.0
                if blind:
                    put_in[i] = blind
                    invested[i] += blind
                    pot += blind
            current_bet = bb
        if len(active) < 2:
            problems.append(Problem("reject", "action_after_end",
                                    f"The hand was already over before the {name}."))
            return stop()
        for n, a in enumerate(s.get("actions") or [], start=1):
            who, act = a.get("player"), str(a.get("action", "")).lower()
            where = f"{name}, action {n}"
            if who not in ids:
                problems.append(Problem("reject", "unknown_player", f"Unknown player '{who}' ({where})."))
                return stop()
            if who not in active:
                problems.append(Problem("reject", "acts_after_fold", f"{who} acts after folding ({where})."))
                return stop()
            if who in all_in:
                problems.append(Problem("reject", "acts_after_all_in", f"{who} acts after going all-in ({where})."))
                return stop()
            to_call = current_bet - put_in[who]
            if who == "hero":
                decisions.append({
                    "street": name, "board": boards[name], "action": act,
                    "pot_now": round(pot, 2), "to_call": round(to_call, 2),
                    "pot_before_bet": round(pot - to_call, 2),
                    "opponents_in": [i for i in active if i != "hero"],
                    "situation": ("facing_bet" if to_call > 0 else "betting" if act in ("bet", "raise") else "checking"),
                    "raises_before": raises,
                })
            if act == "fold":
                active.remove(who)
                if who == "hero":
                    decisions[-1]["amount"] = 0
                continue
            if act == "check":
                if to_call > 0:
                    problems.append(Problem("reject", "illegal_check",
                                            f"{who} cannot check when facing a bet of {to_call:g} ({where})."))
                    return stop()
                if who == "hero":
                    decisions[-1]["amount"] = 0
                continue
            if act == "call":
                if to_call <= 0:
                    problems.append(Problem("reject", "illegal_call", f"{who} calls but there is no bet ({where})."))
                    return stop()
                target = current_bet
            elif act in ("bet", "raise"):
                target = _num(a.get("amount"))
                if target is None or target <= 0:
                    problems.append(Problem("clarify", "missing_bet_size",
                                            f"How much did {who} {act} on the {name}?"))
                    return stop()
                if target <= current_bet:
                    problems.append(Problem("reject", "raise_too_small",
                                            f"{who} {act}s to {target:g}, which is not more than the current "
                                            f"bet of {current_bet:g} ({where})."))
                    return stop()
            else:
                problems.append(Problem("reject", "unknown_action", f"Unknown action '{act}' ({where})."))
                return stop()
            if act in ("bet", "raise"):
                raises += 1
            add = target - put_in[who]
            stack = stacks[who]
            if stack is not None:
                left = stack - invested[who]
                if add > left + 1e-9:
                    if act == "call":
                        add = left  # calling for less: all-in
                    else:
                        problems.append(Problem("reject", "bet_exceeds_stack",
                                                f"{who} {act}s to {target:g} but only has {left:g} left ({where})."))
                        return stop()
                if abs(add - left) < 1e-9:
                    all_in.add(who)
            put_in[who] += add
            invested[who] += add
            pot += add
            current_bet = max(current_bet, put_in[who])
            if who == "hero":
                decisions[-1]["amount"] = round(add, 2)
        # The street must be settled before the next one starts.
        unsettled = [i for i in active if i not in all_in and put_in[i] < current_bet]
        is_last = s is streets[-1]
        if unsettled and len(active) > 1:
            if is_last:
                who = unsettled[0]
                problems.append(Problem("clarify", "missing_response",
                                        f"What did {who} do facing the bet on the {name}?"))
            else:
                problems.append(Problem("reject", "street_not_settled",
                                        f"The {name} betting is not finished: {', '.join(unsettled)} still "
                                        "owe(s) chips, but the hand moves to the next street."))
            return stop()
        street_summaries.append({"street": name, "board": boards[name],
                                 "pot_at_start": round(street_start_pot, 2), "pot_at_end": round(pot, 2),
                                 "players_in": list(active)})

    if "hero" in active and len(active) > 1 and names[-1] != "river" and not all_in:
        problems.append(Problem("clarify", "hand_unfinished",
                                f"The hand stops after the {names[-1]} with players still in. What happened next?"))
        return stop()
    if not decisions:
        problems.append(Problem("clarify", "no_hero_action", "I could not find any action that you took in this hand."))
        return stop()

    return {"ok": True, "problems": [],
            "replay": {"hero_cards": hero_cards, "positions": positions, "stacks": stacks,
                       "streets": street_summaries, "decisions": decisions, "final_pot": round(pot, 2)}}


def key_decisions(replay: dict) -> list:
    """One decision per street to review: hero's last action on that street that involved a choice
    about chips, falling back to the last action."""
    chosen = {}
    for d in replay["decisions"]:
        current = chosen.get(d["street"])
        if current is None or d["situation"] != "checking" or current["situation"] == "checking":
            chosen[d["street"]] = d
    return [chosen[s] for s in STREETS if s in chosen]
