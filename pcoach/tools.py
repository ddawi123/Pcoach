"""The calculators. Everything here is plain code: no AI, same answer every time.

The coach agent may only quote numbers that one of these functions returned.
"""
import itertools
import random

import eval7

from .cards import to_cards, live_combos, combo_key, parse_range

EXACT_LIMIT = 400000   # largest number of showdowns to enumerate exactly
SIM_TRIALS = 40000
SIM_SEED = 7


def pct(x: float) -> float:
    """A fraction as a percentage with one decimal: 0.2857 -> 28.6"""
    return round(100.0 * x, 1)


def pot_odds(pot: float, bet: float) -> dict:
    """Equity needed to call. pot = pot before the bet, bet = amount hero must call."""
    if pot < 0 or bet <= 0:
        raise ValueError("pot must be 0 or more and bet must be greater than 0")
    return {"pot": pot, "bet": bet, "needed_equity_pct": pct(bet / (pot + 2 * bet)),
            "formula": "bet / (pot + 2 * bet)"}


def mdf(pot: float, bet: float) -> dict:
    """Minimum defense frequency against a bet (heads-up pots only)."""
    if pot <= 0 or bet <= 0:
        raise ValueError("pot and bet must be greater than 0")
    return {"pot": pot, "bet": bet, "mdf_pct": pct(pot / (pot + bet)),
            "formula": "pot / (pot + bet)"}


def bet_size(pot: float, bet: float) -> dict:
    """Facts about a bet hero makes: its size, and how many bluffs keep it balanced."""
    if pot <= 0 or bet <= 0:
        raise ValueError("pot and bet must be greater than 0")
    return {"pot": pot, "bet": bet,
            "bet_pct_of_pot": pct(bet / pot),
            "balanced_bluff_share_pct": pct(bet / (pot + 2 * bet)),
            "opponent_needs_equity_pct": pct(bet / (pot + 2 * bet)),
            "note": "A balanced betting range has this share of bluffs. The opponent needs this much equity to call."}


def _hero_share(hero_cards, villain_hands, board) -> float:
    """1 if hero wins, a split share if hero ties for best, else 0."""
    mine = eval7.evaluate(hero_cards + board)
    theirs = [eval7.evaluate(h + board) for h in villain_hands]
    best = max(theirs)
    if mine > best:
        return 1.0
    if mine == best:
        return 1.0 / (1 + theirs.count(best))
    return 0.0


def equity(hero, board, villain_ranges) -> dict:
    """Hero's share of the pot against one opponent range, or two ranges at once.

    villain_ranges: one range string, or a list of one or two range strings.
    Small cases are exact (every remaining card combination is checked). Large
    cases use a simulation with a fixed seed, so the same input always gives
    the same number.
    """
    if isinstance(villain_ranges, str):
        villain_ranges = [villain_ranges]
    villain_ranges = [r for r in villain_ranges if r]
    if not 1 <= len(villain_ranges) <= 2:
        raise ValueError("Give one or two opponent ranges.")
    hero_cards, board_cards = to_cards(hero), to_cards(board)
    known = hero_cards + board_cards
    combo_lists = [live_combos(r, known) for r in villain_ranges]
    if any(not c for c in combo_lists):
        raise ValueError("No hands in that range are possible with the visible cards.")
    deck = [c for c in eval7.Deck().cards if c not in known]
    missing = 5 - len(board_cards)

    # Every way the opponents can hold hands without sharing a card.
    def deals():
        if len(combo_lists) == 1:
            for combo in combo_lists[0]:
                yield [list(combo)]
        else:
            for c1 in combo_lists[0]:
                for c2 in combo_lists[1]:
                    if not (set(c1) & set(c2)):
                        yield [list(c1), list(c2)]

    runouts_per_deal = len(list(itertools.combinations(range(len(deck) - 2 * len(combo_lists)), missing)))
    n_deals = len(combo_lists[0]) * (len(combo_lists[1]) if len(combo_lists) == 2 else 1)
    total, count = 0.0, 0
    if n_deals * runouts_per_deal <= EXACT_LIMIT:
        method = "exact"
        for hands in deals():
            used = [c for h in hands for c in h]
            rest = [c for c in deck if c not in used]
            for runout in itertools.combinations(rest, missing):
                total += _hero_share(hero_cards, hands, board_cards + list(runout))
                count += 1
    else:
        method = f"simulation ({SIM_TRIALS} trials, fixed seed)"
        rng = random.Random(SIM_SEED)
        while count < SIM_TRIALS:
            hands = [list(rng.choice(c)) for c in combo_lists]
            used = [c for h in hands for c in h]
            if len(set(used)) < len(used):
                continue
            rest = [c for c in deck if c not in used]
            total += _hero_share(hero_cards, hands, board_cards + rng.sample(rest, missing))
            count += 1
    if count == 0:
        raise ValueError("These ranges cannot both be held with the visible cards.")
    return {"equity_pct": pct(total / count), "opponents": len(villain_ranges),
            "combos": [len(c) for c in combo_lists], "method": method, "ranges": villain_ranges}


def range_read(hero, board, villain_range: str, previous_range: str | None = None) -> dict:
    """Count the range: how many combos beat hero right now, lose, or tie.

    Also checks the range against the previous street's range. A hand that was
    ruled out earlier may not come back, so any new hands are reported as violations.
    Preflop (no board) has no made hands, so only the combo count is returned.
    """
    hero_cards, board_cards = to_cards(hero), to_cards(board)
    known = hero_cards + board_cards
    combos = live_combos(villain_range, known)
    if not combos:
        raise ValueError("No hands in that range are possible with the visible cards.")
    result = {"range": villain_range, "combos": len(combos)}
    if len(board_cards) >= 3:
        hero_score = eval7.evaluate(hero_cards + board_cards)
        beats = loses = ties = 0
        for combo in combos:
            score = eval7.evaluate(list(combo) + board_cards)
            if score > hero_score:
                beats += 1
            elif score < hero_score:
                loses += 1
            else:
                ties += 1
        n = len(combos)
        result.update({"beat_hero": beats, "lose_to_hero": loses, "tie": ties,
                       "beat_hero_pct": pct(beats / n), "lose_to_hero_pct": pct(loses / n)})
    if previous_range:
        allowed = {combo_key(c) for c in parse_range(previous_range)}
        added = sorted({"".join(sorted(combo_key(c))) for c in combos if combo_key(c) not in allowed})
        result["subset_of_previous"] = not added
        result["hands_not_in_previous_range"] = added[:12]
        result["count_not_in_previous_range"] = len(added)
    return result
