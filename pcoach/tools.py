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


def range_read(hero, board, villain_range: str, previous_range: str | None = None,
               bluffs: str | None = None) -> dict:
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
    if bluffs is not None:
        # Experiment 3: split a betting range into value hands and bluffs. Bluffs must be part of the range.
        in_range = {combo_key(c) for c in combos}
        bluff_combos = live_combos(bluffs, known) if bluffs.strip() else []
        outside = sorted({"".join(sorted(combo_key(c))) for c in bluff_combos if combo_key(c) not in in_range})
        if outside:
            raise ValueError(f"These bluff hands are not in the range you gave: {outside[:8]}. "
                             "Bluffs must be a part of the range.")
        result.update({"bluffs": bluffs, "bluff_combos": len(bluff_combos),
                       "value_combos": len(combos) - len(bluff_combos),
                       "bluff_share_pct": pct(len(bluff_combos) / len(combos))})
    if previous_range:
        allowed = {combo_key(c) for c in parse_range(previous_range)}
        added = sorted({"".join(sorted(combo_key(c))) for c in combos if combo_key(c) not in allowed})
        result["subset_of_previous"] = not added
        result["hands_not_in_previous_range"] = added[:12]
        result["count_not_in_previous_range"] = len(added)
    return result


# ----------------------------------------------------------------------------
# Experiment 2: facts for bet-or-check decisions
# ----------------------------------------------------------------------------
RANK_ORDER = "23456789TJQKA"
HIGH_RANKS = "AKQ"
ADVANTAGE_GAP = 2.0   # a side has the advantage when its share is at least this many points higher


def _is_very_strong(combo, board_cards) -> bool:
    """Two pair or better, made with the player's own cards."""
    hole = [str(c)[0] for c in combo]
    board = [str(c)[0] for c in board_cards]
    kind = eval7.handtype(eval7.evaluate(list(combo) + board_cards))
    if kind in ("High Card", "Pair"):
        return False
    if kind == "Two Pair":   # on a paired board, two pair is only one real pair
        return len(set(board)) == len(board)
    if kind == "Trips":      # three of a kind must use a hole card
        return any((hole + board).count(r) >= 3 for r in hole)
    return True


def very_strong_share(range_text: str, board, dead=()) -> float:
    """Percent of the range that holds two pair or better on this board."""
    board_cards = to_cards(board)
    combos = live_combos(range_text, board_cards + to_cards(dead))
    if not combos:
        raise ValueError("No hands in that range are possible with the visible cards.")
    return pct(sum(_is_very_strong(c, board_cards) for c in combos) / len(combos))


def board_texture(board, hero_range: str | None, villain_ranges: dict, hero_cards=()) -> dict:
    """Facts for a bet-or-check decision: what the board looks like and who holds more very strong hands.

    hero_range is the chart range for what hero did preflop (hero's real cards are not used for it).
    villain_ranges: {player: the range registered for this street}.
    'nut_advantage' goes to the side whose share of very strong hands is at least 2 points higher.
    """
    cards = to_cards(board)
    ranks, suits = [str(c)[0] for c in cards], [str(c)[1] for c in cards]
    most_suited = max(suits.count(s) for s in set(suits))
    spots = sorted({RANK_ORDER.index(r) for r in ranks})
    result = {"board": list(board),
              "highest_card": max(ranks, key=RANK_ORDER.index),
              "high_cards": sum(r in HIGH_RANKS for r in ranks),
              "paired": len(set(ranks)) < len(ranks),
              "suits": {1: "all different", 2: "two of one suit"}.get(most_suited, f"{most_suited} of one suit"),
              # three board cards close together in rank (for example 9-8-7 or J-T-8): many straight draws
              "connected": any(c - a <= 4 for a, c in zip(spots, spots[2:])),
              "very_strong_means": "two pair or better"}
    shares = {}
    for player, text in villain_ranges.items():
        shares[player] = very_strong_share(text, board, hero_cards)
        result[f"{player}_range_very_strong_pct"] = shares[player]
    if hero_range and shares:
        mine = very_strong_share(hero_range, board)
        result["hero_range"] = hero_range
        result["hero_range_very_strong_pct"] = mine
        gap = mine - max(shares.values())
        result["nut_advantage"] = "hero" if gap >= ADVANTAGE_GAP else "opponent" if gap <= -ADVANTAGE_GAP else "neither"
    else:
        result["nut_advantage"] = "unknown"
    return result


# ----------------------------------------------------------------------------
# Experiment 3: what a player's range became by the river
# ----------------------------------------------------------------------------
def _had_draw(combo, turn_cards) -> bool:
    """On the turn: four cards to a flush or to a straight, using at least one of the player's own cards."""
    hole, cards = list(combo), list(combo) + list(turn_cards)
    for suit in "cdhs":
        if sum(str(c)[1] == suit for c in cards) == 4 and any(str(c)[1] == suit for c in hole):
            return True
    spots = {RANK_ORDER.index(str(c)[0]) + 2 for c in cards}
    if 14 in spots:
        spots.add(1)                                   # the ace also plays low
    hole_spots = {RANK_ORDER.index(str(c)[0]) + 2 for c in hole}
    if 14 in hole_spots:
        hole_spots.add(1)
    for low in range(1, 11):
        window = set(range(low, low + 5))
        if len(window & spots) == 4 and window & hole_spots:
            return True
    return False


def _label(combo) -> str:
    a, b = sorted((str(c) for c in combo), key=lambda c: RANK_ORDER.index(c[0]), reverse=True)
    return a[0] + b[0] + ("" if a[0] == b[0] else "s" if a[1] == b[1] else "o")


def river_makeup(range_text: str, board, dead=()) -> dict:
    """Sort every combo of a range by what it holds on the river (board = all five cards).

    very strong      two pair or better made with the player's own cards
    top pair         a pair with the highest board card, or a pocket pair above the board
    weaker pair      any other pair made with the player's own cards
    missed draw      no pair, and on the turn it had four cards to a flush or a straight
    other no pair    no pair and no draw on the turn
    """
    cards = to_cards(board)
    if len(cards) != 5:
        raise ValueError("river_makeup needs all five board cards.")
    combos = live_combos(range_text, cards + to_cards(dead))
    if not combos:
        raise ValueError("No hands in that range are possible with the visible cards.")
    board_ranks = [str(c)[0] for c in cards]
    top = max(board_ranks, key=RANK_ORDER.index)
    groups = {"very_strong": [], "top_pair": [], "weaker_pair": [], "missed_draw": [], "other_no_pair": []}
    for combo in combos:
        hole = [str(c)[0] for c in combo]
        pocket = hole[0] == hole[1]
        if _is_very_strong(combo, cards):
            kind = "very_strong"
        elif top in hole or (pocket and RANK_ORDER.index(hole[0]) > RANK_ORDER.index(top)):
            kind = "top_pair"
        elif pocket or any(r in board_ranks for r in hole):
            kind = "weaker_pair"
        elif _had_draw(combo, cards[:4]):
            kind = "missed_draw"
        else:
            kind = "other_no_pair"
        groups[kind].append(_label(combo))
    result = {"range": range_text, "combos": len(combos)}
    for kind, labels in groups.items():
        result[f"{kind}_combos"] = len(labels)
        result[f"{kind}_hands"] = sorted(set(labels), key=labels.index)[:12]
    return result
