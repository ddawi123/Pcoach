"""Card and range helpers built on the eval7 library."""
import eval7

RANKS = "23456789TJQKA"
SUITS = "cdhs"
SUIT_SYMBOLS = {"♣": "c", "♦": "d", "♥": "h", "♠": "s"}


class CardError(ValueError):
    pass


def normalize_card(text: str) -> str:
    """Turn 'ah', 'A♥', '10d' into the standard form 'Ah', 'Td'."""
    t = str(text).strip()
    for symbol, letter in SUIT_SYMBOLS.items():
        t = t.replace(symbol, letter)
    t = t.replace("10", "T")
    if len(t) != 2:
        raise CardError(f"'{text}' is not a card")
    rank, suit = t[0].upper(), t[1].lower()
    if rank not in RANKS or suit not in SUITS:
        raise CardError(f"'{text}' is not a card")
    return rank + suit


def to_cards(names):
    return [eval7.Card(normalize_card(n)) for n in names]


def parse_range(text: str):
    """Parse a range string such as 'QQ+, AKs, T9s'. Returns a list of two-card combos."""
    try:
        hand_range = eval7.HandRange(text)
    except Exception as exc:  # eval7 raises RangeStringError
        raise CardError(f"Could not read the range '{text}': {exc}") from exc
    combos = [combo for combo, weight in hand_range.hands if weight > 0]
    if not combos:
        raise CardError(f"The range '{text}' is empty")
    return combos


def combo_key(combo) -> frozenset:
    return frozenset(str(card) for card in combo)


def live_combos(range_text: str, dead_cards):
    """Combos in the range that do not use a card that is already visible."""
    dead = {str(c) for c in dead_cards}
    return [c for c in parse_range(range_text) if not (combo_key(c) & dead)]


def hand_class(card_names) -> str:
    """Turn two hole cards into a chart label: ['Ah','Qd'] -> 'AQo'."""
    a, b = (normalize_card(c) for c in card_names)
    if RANKS.index(a[0]) < RANKS.index(b[0]):
        a, b = b, a
    if a[0] == b[0]:
        return a[0] + b[0]
    return a[0] + b[0] + ("s" if a[1] == b[1] else "o")
