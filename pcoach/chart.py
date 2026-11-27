"""A simplified preflop chart for 6-max cash games at about 100 big blinds.

IMPORTANT: this chart is hand-written and simplified. It is NOT solver output.
It exists so the coach has a fixed, inspectable baseline for preflop decisions
and a starting range for each opponent. Replace it with a cited published chart
if one is chosen later.
"""
from .cards import hand_class, parse_range, combo_key

POSITIONS = ["UTG", "HJ", "CO", "BTN", "SB", "BB"]

# Hands to raise first in, by position.
OPEN = {
    "UTG": "77+, ATs+, KJs+, QJs, JTs, AJo+, KQo",
    "HJ": "66+, A9s+, KTs+, QTs+, JTs, T9s, AJo+, KQo",
    "CO": "44+, A2s+, K9s+, Q9s+, J9s+, T9s, 98s, 87s, ATo+, KJo+, QJo",
    "BTN": "22+, A2s+, K5s+, Q8s+, J8s+, T8s+, 97s+, 87s, 76s, 65s, A7o+, K9o+, Q9o+, J9o+, T9o",
    "SB": "22+, A2s+, K7s+, Q9s+, J9s+, T8s+, 98s, 87s, A8o+, KTo+, QTo+, JTo",
}

# Facing a single raise.
THREE_BET = "QQ+, AKs, AKo, A5s"
CALL = "22-JJ, AQs-ATs, KQs-KTs, QJs, QTs, JTs, T9s, 98s, AQo"
CALL_BB_EXTRA = "A9s-A2s, K9s-K8s, Q9s, J9s, 87s, 76s, AJo-ATo, KQo-KJo"


def _contains(range_text: str, label: str) -> bool:
    wanted = {combo_key(c) for c in parse_range(label)}
    have = {combo_key(c) for c in parse_range(range_text)}
    return wanted <= have


def normalize_position(position: str) -> str:
    p = str(position).strip().upper()
    aliases = {"BUTTON": "BTN", "BU": "BTN", "SMALL BLIND": "SB", "BIG BLIND": "BB",
               "CUTOFF": "CO", "HIJACK": "HJ", "MP": "HJ", "LJ": "UTG", "EP": "UTG", "UTG+1": "HJ"}
    p = aliases.get(p, p)
    if p not in POSITIONS:
        raise ValueError(f"Unknown position '{position}'. Use one of {POSITIONS}.")
    return p


def preflop_chart(hole_cards, position: str, situation: str) -> dict:
    """What the chart does with this hand.

    situation: 'open' (nobody has raised yet) or 'facing_raise' (one raise in front).
    """
    pos = normalize_position(position)
    label = hand_class(hole_cards)
    if situation == "open":
        if pos == "BB":
            return {"hand": label, "position": pos, "situation": situation,
                    "chart_action": "check", "note": "Big blind with no raise: check."}
        action = "raise" if _contains(OPEN[pos], label) else "fold"
    elif situation == "facing_raise":
        call_range = CALL + (", " + CALL_BB_EXTRA if pos == "BB" else "")
        if _contains(THREE_BET, label):
            action = "raise"
        elif _contains(call_range, label):
            action = "call"
        else:
            action = "fold"
    else:
        raise ValueError("situation must be 'open' or 'facing_raise'")
    return {"hand": label, "position": pos, "situation": situation, "chart_action": action,
            "source": "PCoach simplified hand-written chart (not solver output)"}


def villain_start_range(position: str, preflop_action: str) -> dict:
    """A starting range for an opponent, from the same chart.

    preflop_action: 'open' (raised first), 'call' (called a raise), or '3bet' (re-raised).
    """
    pos = normalize_position(position)
    if preflop_action == "open":
        if pos == "BB":
            raise ValueError("The big blind cannot open-raise first in.")
        text = OPEN[pos]
    elif preflop_action == "call":
        text = CALL + (", " + CALL_BB_EXTRA if pos == "BB" else "")
    elif preflop_action == "3bet":
        text = THREE_BET
    else:
        raise ValueError("preflop_action must be 'open', 'call' or '3bet'")
    return {"position": pos, "preflop_action": preflop_action, "range": text,
            "combos": len(parse_range(text)),
            "source": "PCoach simplified hand-written chart (not solver output)"}
