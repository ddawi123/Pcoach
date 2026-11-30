"""The pipeline: the two steps the app and the command line both run.

  Step 1  read_hand()    text -> parser (AI) -> validator (code) -> a replay the player confirms
  Step 2  review()       confirmed hand -> coach agent (AI + tools) -> checks (code) -> memory -> trace

Step 2 never runs unless step 1 ended with status 'ready'.
"""
from . import config, coach, parser
from .memory import Memory, hand_hash
from .trace import Trace
from .validator import validate


def read_hand(text: str, model, trace: Trace | None = None) -> dict:
    """Parse and validate a hand description.

    Returns {'status', 'hand', 'replay', 'messages', 'ignored_instructions', 'trace'} where status is
      ready     the hand is complete and legal; show the replay and ask the player to confirm
      clarify   something is missing; 'messages' holds the questions to ask
      rejected  the hand is impossible as written; 'messages' says why
      declined  PCoach will not do this (live play, more than three players)
    """
    trace = trace or Trace()
    trace.add("input", text=text)
    hand = parser.parse_hand(text, model, trace)
    result = {"hand": hand, "replay": None, "trace": trace,
              "ignored_instructions": hand.get("ignored_instructions") or []}
    if result["ignored_instructions"]:
        trace.add("ignored_instructions", items=result["ignored_instructions"])

    checked = validate(hand)
    kinds = {p["kind"] for p in checked["problems"]}
    trace.add("validation", ok=checked["ok"], problems=checked["problems"])
    if "decline" in kinds:
        status, messages = "declined", [p["message"] for p in checked["problems"] if p["kind"] == "decline"]
    elif "reject" in kinds:
        status, messages = "rejected", [p["message"] for p in checked["problems"] if p["kind"] == "reject"]
    elif hand.get("missing") or "clarify" in kinds:
        # Code decides what is needed. If the validator found a gap, ask its questions. Otherwise ask the
        # parser's, except questions about stacks, which are optional.
        messages = [p["message"] for p in checked["problems"] if p["kind"] == "clarify"]
        if not messages:
            asked = [str(q) for q in hand.get("missing") or []]
            messages = [q for q in asked if "stack" not in q.lower()]
            if len(messages) < len(asked):
                trace.add("optional_questions_dropped", dropped=[q for q in asked if q not in messages])
        status = "clarify" if messages else "ready"
        if status == "ready":
            result["replay"] = checked["replay"]
    else:
        status, messages = "ready", []
        result["replay"] = checked["replay"]
    result.update(status=status, messages=messages)
    trace.add("read_hand_result", status=status, messages=messages)
    return result


def hand_summary(hand: dict, replay: dict) -> str:
    """One line that identifies the hand in the memory log."""
    opponents = ", ".join(f"{p} {pos}" for p, pos in replay["positions"].items() if p != "hero")
    last = replay["streets"][-1]
    board = " ".join(last["board"]) or "no flop"
    return (f"{' '.join(replay['hero_cards'])} in the {replay['positions']['hero']} vs {opponents}; "
            f"board {board}; final pot {replay['final_pot']:g}")


def review(hand: dict, replay: dict, model, trace: Trace | None = None, memory: Memory | None = None,
           range_overrides: dict | None = None, save: bool = True) -> dict:
    """Review a confirmed hand, update memory, and save the trace.

    Returns {'review', 'memory', 'trace', 'trace_path'}.
    range_overrides: {(player, street): range} set by the player; the review is rerun with them.
    """
    trace = trace or Trace()
    memory = memory or Memory()
    mode = config.memory_mode()
    existing = memory.find(hand_hash(hand))
    context = memory.context_for_coach(mode, exclude_hand_id=existing)
    trace.add("memory_read", mode=mode, context=context)
    if range_overrides:
        trace.add("range_overrides", ranges={f"{p}:{s}": r for (p, s), r in range_overrides.items()})

    result = coach.review_hand(hand, replay, model, trace, memory_context=context,
                               range_overrides=range_overrides, disabled_tools=config.disabled_tools())

    stored = None
    if save:
        stored = memory.save(hand, result, hand_summary(hand, replay))
        trace.add("memory_write", **stored)
    trace.add("final_review", review=result)
    path = trace.save()
    return {"review": result, "memory": stored, "trace": trace, "trace_path": path}
