"""Run PCoach from the terminal.

  python -m pcoach.cli sample_hands/01_heads_up_river_call.txt     review a hand from a file
  python -m pcoach.cli --check-key                                  test the Gemini key and list models
  python -m pcoach.cli --profile                                    show the saved leak profile
"""
import argparse
import json
import sys
from pathlib import Path

from . import config, pipeline
from .llm import GeminiLLM, LLMError, user_text
from .memory import Memory


def print_replay(replay: dict):
    print(f"\nYour hand: {' '.join(replay['hero_cards'])}   Positions: "
          + ", ".join(f"{p} {pos}" for p, pos in replay["positions"].items()))
    for s in replay["streets"]:
        print(f"  {s['street']:8} board: {' '.join(s['board']) or '-':16} pot {s['pot_at_start']:g} -> {s['pot_at_end']:g}")
    print(f"  final pot: {replay['final_pot']:g}")


def print_review(result: dict):
    review = result["review"]
    for s in review["streets"]:
        d = s["decision"]
        print(f"\n=== {s['street'].upper()} === you chose: {d['action']}   baseline: {s.get('baseline_action')}"
              f"   rating: {s.get('hero_action_rating')}" + ("   [calculator results only]" if s.get("fallback") else ""))
        for player, info in (s.get("ranges") or {}).items():
            line = f"  {player} range: {info['range']} ({info['combos']} combos"
            if "beat_hero" in info:
                line += f"; {info['beat_hero']} beat you, {info['lose_to_hero']} lose, {info['tie']} tie"
            if "bluff_combos" in info:
                line += f"; betting range: {info['value_combos']} value, {info['bluff_combos']} bluffs"
            print(line + ")")
        numbers = {k: v for k, v in (s.get("numbers") or {}).items() if v is not None}
        if numbers:
            print("  numbers:", numbers)
        facts = s.get("river_bet_facts")
        if facts:
            print(f"  {facts['player']} ({facts['role']}) line: {facts['line']}")
            if "combos" in facts:
                print(f"  their earlier range on this river: {facts['very_strong_combos']} very strong, "
                      f"{facts['top_pair_combos']} top pair, {facts['weaker_pair_combos']} weaker pair, "
                      f"{facts['missed_draw_combos']} missed draws, {facts['other_no_pair_combos']} other no pair")
        print("  " + str(s.get("explanation")))
        if s.get("no_bluffs_reason"):
            print("  why no bluffs:", s["no_bluffs_reason"])
        if s.get("alternative_read"):
            print("  other read:", s["alternative_read"])
        reco = s.get("recommendation")
        if reco:
            print("  how often (estimate, not calculated):", reco.get("frequency_estimate"))
            if reco.get("size"):
                print(f"  recommended size: {reco['size']:g} ({reco.get('size_pct_of_pot')}% of the pot, checked "
                      f"by bet_size). {reco.get('size_reason')}")
        if s.get("exploit_note"):
            print("  exploit note:", s["exploit_note"])
        if s.get("leak_tag"):
            print("  leak tag:", s["leak_tag"])
    summary = review["summary"]
    print("\nSUMMARY:", summary.get("headline"))
    if summary.get("pattern_note"):
        print("Pattern note:", summary["pattern_note"])
    stored = result["memory"]
    if stored:
        print("Memory:", "already saved as hand" if stored["duplicate"] else "saved as hand", stored["hand_id"])
        for p in stored["patterns"]:
            print(f"PATTERN: {p['tag']} has now shown up on {p['count']} hands ({p['meaning']}).")
    print("Totals:", result["trace"].totals())
    print("Trace saved to", result["trace_path"])


class _SavedTrace:
    """Just enough of a Trace to print totals for a run loaded from disk."""

    def __init__(self, data):
        self.data = data

    def totals(self):
        return self.data.get("totals", {})


def show_saved(path: str) -> int:
    """Print a finished run again from its trace file. Nothing is recomputed and no model is called."""
    data = json.loads(Path(path).read_text())
    events = data.get("events", [])
    print(f"SAVED RUN {data.get('run_id')} from {data.get('started_at')} (printed from its trace file; no model call)")
    for e in events:
        if e["type"] == "ignored_instructions":
            for sentence in e["items"]:
                print("Ignored an instruction inside the hand text:", sentence)
    status = next((e for e in events if e["type"] == "read_hand_result"), None)
    final = next((e for e in events if e["type"] == "final_review"), None)
    if not final:
        if status:
            print(f"\n{status['status'].upper()}:")
            for message in status["messages"]:
                print(" -", message)
        return 0
    stored = next(({k: v for k, v in e.items() if k not in ("n", "t", "type")}
                   for e in events if e["type"] == "memory_write"), None)
    print_review({"review": final["review"], "memory": stored, "trace": _SavedTrace(data), "trace_path": path})
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PCoach: review a finished poker hand.")
    ap.add_argument("file", nargs="?", help="text file with the hand description")
    ap.add_argument("--yes", action="store_true", help="skip the 'is this replay right?' question")
    ap.add_argument("--no-save", action="store_true", help="do not save this hand to memory")
    ap.add_argument("--check-key", action="store_true", help="test the Gemini key and list usable models")
    ap.add_argument("--show", metavar="TRACE", help="print a finished run again from its trace file (no model call)")
    ap.add_argument("--profile", action="store_true", help="print the saved leak profile and exit")
    args = ap.parse_args(argv)

    if args.show:
        return show_saved(args.show)
    if args.profile:
        memory = Memory()
        print(memory.context_for_coach("summary"))
        print(json.dumps(memory.recent_hands(10), indent=1))
        return 0
    try:
        model = GeminiLLM()
        model.on_wait = lambda seconds, status: print(f"  (Gemini said {status}; waiting {seconds}s and retrying)")
        if args.check_key:
            names = model.list_models()
            print(f"Key works. {len(names)} models available, for example:")
            print("  " + "\n  ".join(n for n in names if "flash" in n))
            # Listed models are not always callable on a free key, so try a one-word call on each text model.
            skip = ("image", "tts", "omni", "live", "audio", "embedding")
            candidates = [n for n in names if "flash" in n and not any(word in n for word in skip)]
            working = []
            for name in [model.model] + [n for n in reversed(candidates) if n != model.model]:
                status = model.try_model(name)
                print(f"  {name:32} {status}")
                if status.startswith("works"):
                    working.append(name)
            if model.model in working:
                print(f"\nYour current model ({model.model}) works. Nothing to change.")
            elif working:
                print(f"\nYour current model ({model.model}) does not work. In .env set:  GEMINI_MODEL={working[0]}")
            else:
                print("\nNo flash model answered. Wait a minute and run this again.")
            return 0
        if not args.file:
            ap.print_help()
            return 1
        text = Path(args.file).read_text()
        print(f"Model: {model.model}   math mode: {config.math_mode()}   memory mode: {config.memory_mode()}")
        first = pipeline.read_hand(text, model)
        for sentence in first["ignored_instructions"]:
            print("Ignored an instruction inside the hand text:", sentence)
        if first["status"] != "ready":
            print(f"\n{first['status'].upper()}:")
            for message in first["messages"]:
                print(" -", message)
            print("Trace saved to", first["trace"].save())
            return 2
        print_replay(first["replay"])
        if not args.yes and input("\nIs this replay right? [y/n] ").strip().lower() not in ("y", "yes"):
            print("Stopped. Edit the hand text and run again.")
            return 2
        first["trace"].add("replay_confirmed")
        result = pipeline.review(first["hand"], first["replay"], model, trace=first["trace"], save=not args.no_save)
        print_review(result)
        return 0
    except LLMError as exc:
        print("ERROR:", exc)
        return 3


if __name__ == "__main__":
    sys.exit(main())
