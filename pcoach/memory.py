"""Persistent memory: a SQLite file holding the hand log and the leak profile.

A leak is a mistake that repeats. One hand cannot show it, so every reviewed hand
is saved with its leak tags, and the profile is read before the next review.
"""
import hashlib
import json
import sqlite3
import time

from . import config

LEAK_TAGS = {
    "calls_too_light_flop": "Calls flop bets without enough equity",
    "calls_too_light_turn": "Calls turn bets without enough equity",
    "calls_too_light_river": "Calls river bets without enough equity",
    "folds_too_much": "Folds when the hand has enough equity to continue",
    "loose_preflop": "Plays hands preflop that the chart folds",
    "tight_preflop": "Folds hands preflop that the chart plays",
    "passive_preflop": "Calls preflop where the chart raises",
    "missed_value_bet": "Checks or bets too small with a hand that beats most of the opponent's range",
    "missed_cbet": "Checks as the preflop raiser where a continuation bet is the better play",
    "bet_too_big_for_value": "Bets so big for value that only better hands call",
    "bluffs_wrong_spot": "Bluffs into a range that rarely folds",
}
PATTERN_THRESHOLD = 3  # a tag seen on this many hands is called a pattern


def hand_hash(hand: dict) -> str:
    """The same hand entered twice gives the same hash, so it is not counted twice."""
    core = {"hero_cards": sorted(hand.get("hero_cards") or []),
            "players": [(p.get("id"), p.get("position")) for p in hand.get("players") or []],
            "streets": [{"cards": s.get("cards"),
                         "actions": [(a.get("player"), a.get("action"), a.get("amount")) for a in s.get("actions") or []]}
                        for s in hand.get("streets") or []]}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]


class Memory:
    def __init__(self, path=None):
        self.path = str(path or (config.data_dir() / "pcoach.db"))
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS hands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hash TEXT UNIQUE, created_at TEXT, summary TEXT, hand_json TEXT, review_json TEXT);
            CREATE TABLE IF NOT EXISTS leaks (
                hand_id INTEGER, street TEXT, tag TEXT,
                FOREIGN KEY(hand_id) REFERENCES hands(id));
        """)

    # ---- reading ---------------------------------------------------------
    def find(self, hash_value: str) -> int | None:
        """The id of a saved hand with this hash, or None."""
        row = self.db.execute("SELECT id FROM hands WHERE hash=?", (hash_value,)).fetchone()
        return row["id"] if row else None

    def leak_profile(self, exclude_hand_id: int | None = None) -> dict:
        """{tag: {'count': n, 'hand_ids': [...], 'meaning': str}} over all saved hands."""
        rows = self.db.execute("SELECT tag, hand_id FROM leaks ORDER BY hand_id").fetchall()
        profile = {}
        for row in rows:
            if row["hand_id"] == exclude_hand_id:
                continue
            entry = profile.setdefault(row["tag"], {"count": 0, "hand_ids": [],
                                                    "meaning": LEAK_TAGS.get(row["tag"], row["tag"])})
            if row["hand_id"] not in entry["hand_ids"]:
                entry["hand_ids"].append(row["hand_id"])
                entry["count"] += 1
        return profile

    def recent_hands(self, limit: int = 10) -> list:
        rows = self.db.execute("SELECT id, created_at, summary FROM hands ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        result = []
        for row in rows:
            tags = [r["street"] + ":" + r["tag"] for r in
                    self.db.execute("SELECT street, tag FROM leaks WHERE hand_id=?", (row["id"],))]
            result.append({"hand_id": row["id"], "date": row["created_at"], "summary": row["summary"], "leaks": tags})
        return result

    def hand(self, hand_id: int) -> dict | None:
        row = self.db.execute("SELECT * FROM hands WHERE id=?", (hand_id,)).fetchone()
        if not row:
            return None
        return {"hand_id": row["id"], "date": row["created_at"], "summary": row["summary"],
                "hand": json.loads(row["hand_json"]), "review": json.loads(row["review_json"])}

    def context_for_coach(self, mode: str | None = None, exclude_hand_id: int | None = None) -> str:
        """The text placed in the coach's context before a review.

        exclude_hand_id: when the hand being reviewed is already saved, leave it out,
        so a hand is never counted as its own "earlier hand".
        """
        mode = mode or config.memory_mode()
        if mode == "none":
            return ""
        if mode == "raw":
            hands = [h for h in self.recent_hands(11) if h["hand_id"] != exclude_hand_id][:10]
            if not hands:
                return "Player history: no earlier hands saved."
            return "Player history (last 10 reviewed hands, newest first):\n" + json.dumps(hands, indent=1)
        profile = self.leak_profile(exclude_hand_id)
        if not profile:
            return "Leak profile: no earlier hands saved."
        lines = [f"- {tag}: seen on {e['count']} earlier hand(s), hand ids {e['hand_ids']} ({e['meaning']})"
                 for tag, e in sorted(profile.items(), key=lambda kv: -kv[1]["count"])]
        return "Leak profile from earlier hands:\n" + "\n".join(lines)

    # ---- writing ---------------------------------------------------------
    def save(self, hand: dict, review: dict, summary: str) -> dict:
        """Save a reviewed hand. Returns what happened, including any pattern this hand completes."""
        h = hand_hash(hand)
        existing = self.db.execute("SELECT id FROM hands WHERE hash=?", (h,)).fetchone()
        tags = [(s["street"], s["leak_tag"]) for s in review.get("streets", []) if s.get("leak_tag")]
        if existing:
            # The same hand reviewed again (for example after a range edit): keep one entry,
            # and let the latest review and its leak tags replace the earlier ones.
            self.db.execute("UPDATE hands SET review_json=? WHERE id=?", (json.dumps(review), existing["id"]))
            self.db.execute("DELETE FROM leaks WHERE hand_id=?", (existing["id"],))
            for street, tag in tags:
                self.db.execute("INSERT INTO leaks (hand_id, street, tag) VALUES (?,?,?)", (existing["id"], street, tag))
            self.db.commit()
            return {"saved": False, "duplicate": True, "hand_id": existing["id"], "tags": tags,
                    "patterns": self._patterns(tags, existing["id"])}
        cursor = self.db.execute(
            "INSERT INTO hands (hash, created_at, summary, hand_json, review_json) VALUES (?,?,?,?,?)",
            (h, time.strftime("%Y-%m-%d %H:%M"), summary, json.dumps(hand), json.dumps(review)))
        hand_id = cursor.lastrowid
        for street, tag in tags:
            self.db.execute("INSERT INTO leaks (hand_id, street, tag) VALUES (?,?,?)", (hand_id, street, tag))
        self.db.commit()
        return {"saved": True, "duplicate": False, "hand_id": hand_id, "tags": tags,
                "patterns": self._patterns(tags, hand_id)}

    def _patterns(self, tags, hand_id) -> list:
        profile = self.leak_profile()
        patterns = []
        for tag in sorted({t for _, t in tags}):
            entry = profile.get(tag)
            if entry and entry["count"] >= PATTERN_THRESHOLD:
                patterns.append({"tag": tag, "meaning": entry["meaning"], "count": entry["count"],
                                 "earlier_hand_ids": [i for i in entry["hand_ids"] if i != hand_id]})
        return patterns

    def reset(self):
        self.db.executescript("DELETE FROM leaks; DELETE FROM hands;")
        self.db.commit()
