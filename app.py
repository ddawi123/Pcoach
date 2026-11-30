"""PCoach: the app screen. Run with:  streamlit run app.py

The flow on screen follows the pipeline:
  1. paste a finished hand            -> parser (AI) + validator (code)
  2. confirm the replay               -> nothing is analysed before this
  3. street-by-street review          -> coach agent (AI + calculators) + checks (code)
  4. leak profile in the sidebar      -> memory (SQLite)
  5. "How this answer was produced"   -> the trace of the run
"""
import json
from pathlib import Path

import streamlit as st

from pcoach import config, pipeline
from pcoach import llm as llm_module
from pcoach.cards import hand_class
from pcoach.memory import LEAK_TAGS, PATTERN_THRESHOLD, Memory

st.set_page_config(page_title="PCoach", page_icon="♠", layout="wide")
SAMPLES = sorted((Path(__file__).parent / "sample_hands").glob("*.txt"))
RATING_LABEL = {"good": "✅ Good", "close": "➖ Close", "mistake": "❌ Mistake", "unknown": "❔ Could not be judged"}
state = st.session_state
state.setdefault("hand_text", "")
state.setdefault("read", None)       # result of pipeline.read_hand
state.setdefault("result", None)     # result of pipeline.review
state.setdefault("error", None)


def hand_label(saved: dict) -> str:
    """A short line for the sidebar: '#1. Hero: AQo vs Villain 1 BB'."""
    hand = saved["hand"]
    villains = ", ".join(f"Villain {p['id'].replace('villain', '')} {str(p.get('position') or '').upper()}"
                         for p in hand.get("players", []) if p.get("id") != "hero")
    return f"#{saved['hand_id']}. Hero: {hand_class(hand['hero_cards'])} vs {villains}"


def get_model():
    model = llm_module.GeminiLLM()
    model.on_wait = lambda seconds, status: st.toast(f"Free-tier speed limit reached. Waiting {seconds}s, then continuing automatically.")
    return model


def start_over():
    state.read, state.result, state.error = None, None, None


def read_hand():
    start_over()
    try:
        with st.spinner("Reading your hand..."):
            state.read = pipeline.read_hand(state.hand_text, get_model())
        if state.read["status"] != "ready":
            state.read["trace_path"] = state.read["trace"].save()
    except (llm_module.LLMError, ValueError) as exc:
        state.error = str(exc)


def use_example(name):
    state.hand_text = next(p for p in SAMPLES if p.stem == name).read_text()
    start_over()


def add_answer():
    if state.get("answer", "").strip():
        state.hand_text = state.hand_text.rstrip() + "\n" + state.answer.strip()
        state.answer = ""
        read_hand()


def run_review(range_overrides=None):
    read = state.read
    try:
        with st.spinner("Reviewing street by street. On the free tier this can take a minute or two."):
            if range_overrides:
                # A rerun gets its own trace so the two runs can be compared.
                state.result = pipeline.review(read["hand"], read["replay"], get_model(),
                                               range_overrides=range_overrides)
            else:
                read["trace"].add("replay_confirmed")
                state.result = pipeline.review(read["hand"], read["replay"], get_model(), trace=read["trace"])
        state.result["range_overrides"] = range_overrides or {}
    except (llm_module.LLMError, ValueError) as exc:
        state.error = str(exc)


# ---------------------------------------------------------------- sidebar: memory
with st.sidebar:
    st.header("Your leak profile")
    memory = Memory()
    profile = memory.leak_profile()
    if not profile:
        st.caption("No leaks saved yet. Review a few hands and repeated mistakes will show up here.")
    for tag, entry in sorted(profile.items(), key=lambda kv: -kv[1]["count"]):
        flag = "🔁 Pattern" if entry["count"] >= PATTERN_THRESHOLD else ""
        st.markdown(f"**{entry['meaning']}** {flag}  \n`{tag}` on {entry['count']} hand(s): "
                    f"{', '.join('#' + str(i) for i in entry['hand_ids'])}")
    recent = memory.recent_hands(10)
    if recent:
        st.subheader("Recent hands")
        for h in recent:
            st.caption(hand_label(memory.hand(h["hand_id"])))
    st.divider()
    st.caption(f"Model: {config.gemini_model()} · math: {config.math_mode()} · memory: {config.memory_mode()}")
    if st.checkbox("I want to erase all saved hands"):
        if st.button("Erase memory"):
            memory.reset()
            st.rerun()

# ---------------------------------------------------------------- step 1: the hand
st.title("♠ PCoach")
st.caption("Paste a finished No-Limit Hold'em cash hand. PCoach replays it, reviews each street, and remembers "
           "mistakes that repeat. It reviews finished hands only, with up to three players in the pot.")

if SAMPLES:
    names = ["(none)"] + [p.stem for p in SAMPLES]
    choice = st.selectbox("Load an example hand", names)
    if choice != "(none)":
        st.button("Use this example", on_click=use_example, args=(choice,))

st.text_area("Your hand, in your own words", key="hand_text", height=170,
             placeholder="Blinds, your two cards and position, the board on each street, and every bet size. "
                         "Add any read you have on the opponent.")
st.button("Read my hand", type="primary", on_click=read_hand, disabled=not state.hand_text.strip())

if state.error:
    st.error(state.error)

read = state.read
if read:
    for sentence in read["ignored_instructions"]:
        st.warning(f"Your text contained an instruction, which PCoach treats as text and does not follow: “{sentence}”")
    if read["status"] == "declined":
        for message in read["messages"]:
            st.warning(message)
    elif read["status"] == "rejected":
        st.error("This hand cannot have happened as written:")
        for message in read["messages"]:
            st.markdown(f"- {message}")
        st.caption("Fix the text above and press Read my hand again.")
    elif read["status"] == "clarify":
        st.info("I need a bit more before I can review this hand:")
        for message in read["messages"]:
            st.markdown(f"- {message}")
        st.text_input("Your answer", key="answer")
        st.button("Add my answer and read again", on_click=add_answer)

# ---------------------------------------------------------------- step 2: confirm the replay
if read and read["status"] == "ready":
    replay = read["replay"]
    st.subheader("Is this your hand?")
    positions = ", ".join(f"{'You' if p == 'hero' else p} ({pos})" for p, pos in replay["positions"].items())
    st.markdown(f"**Your cards:** {' '.join(replay['hero_cards'])} · **Players:** {positions} · "
                f"**Blinds:** {read['hand']['stakes']['small_blind']:g}/{read['hand']['stakes']['big_blind']:g}")
    rows = []
    for street, summary in zip(read["hand"]["streets"], replay["streets"]):
        actions = ", ".join(("you" if a["player"] == "hero" else a["player"]) + " " + a["action"]
                            + (f" to {a['amount']:g}" if a.get("amount") else "") for a in street["actions"])
        rows.append({"Street": summary["street"], "Board": " ".join(summary["board"]) or "-",
                     "Pot at start": summary["pot_at_start"], "Actions": actions, "Pot at end": summary["pot_at_end"]})
    st.table(rows)
    if read["hand"].get("reads"):
        st.markdown(f"**Your read:** {read['hand']['reads']}")
    if state.result is None:
        st.button("Yes, review this hand", type="primary", on_click=run_review)
        st.caption("If something is wrong, fix the text above and press Read my hand again.")

# ---------------------------------------------------------------- step 3: the review
result = state.result
if result:
    review = result["review"]
    st.subheader("Review")
    st.markdown(f"**{review['summary'].get('headline', '')}**")
    stored = result["memory"]
    if stored:
        for p in stored["patterns"]:
            earlier = ", ".join("#" + str(i) for i in p["earlier_hand_ids"])
            st.warning(f"🔁 Pattern: “{p['meaning']}” has now shown up on {p['count']} hands (earlier: {earlier}).")
        if review["summary"].get("pattern_note"):
            st.info(review["summary"]["pattern_note"])
        st.caption(f"This hand was already in memory as #{stored['hand_id']}. It is still counted once, "
                   "with this latest review."
                   if stored["duplicate"] else f"Saved to memory as hand #{stored['hand_id']}.")

    new_ranges = {}
    for s in review["streets"]:
        d = s["decision"]
        with st.container(border=True):
            st.markdown(f"### {s['street'].capitalize()} · {RATING_LABEL.get(s.get('hero_action_rating'), '')}")
            st.caption(f"Board: {' '.join(d['board']) or 'none yet'}")
            cols = st.columns(5)
            cols[0].metric("You chose", d["action"])
            cols[1].metric("Baseline says", s.get("baseline_action") or "-")
            numbers = s.get("numbers") or {}
            if numbers.get("needed_equity_pct") is not None:
                cols[2].metric("Equity needed", f"{numbers['needed_equity_pct']}%")
            if numbers.get("equity_pct") is not None:
                cols[3].metric("Your equity", f"{numbers['equity_pct']}%")
            if numbers.get("mdf_pct") is not None:
                cols[4].metric("Min. defense", f"{numbers['mdf_pct']}%")
            if s.get("fallback"):
                st.warning("The written explanation failed the number checks twice, so only calculator results are shown.")
            st.write(s.get("explanation"))
            for player, info in (s.get("ranges") or {}).items():
                counts = (f" · {info['beat_hero']} combos beat you, {info['lose_to_hero']} lose to you, "
                          f"{info['tie']} tie" if "beat_hero" in info else "")
                if "bluff_combos" in info:
                    counts += f" · betting range: {info['value_combos']} value, {info['bluff_combos']} bluffs"
                st.markdown(f"**{player}'s range** ({info['combos']} combos{counts})")
                new_ranges[(player, s["street"])] = st.text_input(
                    f"{player} range on the {s['street']}", value=info["range"], key=f"range-{player}-{s['street']}",
                    label_visibility="collapsed")
            facts = s.get("river_bet_facts")
            if facts:
                text = f"**{facts['player']}'s line** ({facts['role']}): {facts['line']}"
                if "combos" in facts:
                    text += (f"  \nTheir earlier range on this river: {facts['very_strong_combos']} very strong, "
                             f"{facts['top_pair_combos']} top pair, {facts['weaker_pair_combos']} weaker pair, "
                             f"{facts['missed_draw_combos']} missed draws, {facts['other_no_pair_combos']} other no pair")
                st.markdown(text)
            if s.get("no_bluffs_reason"):
                st.markdown(f"**Why no bluffs:** {s['no_bluffs_reason']}")
            alt = s.get("alternative_read")
            if alt:
                st.markdown(f"**Another way to read it:** {alt.get('range', '')}  \n{alt.get('why', '')}")
            reco = s.get("recommendation")
            if reco:
                st.markdown(f"**How often (estimate, not calculated):** {reco.get('frequency_estimate')}")
                if reco.get("size"):
                    st.markdown(f"**Recommended size:** {reco['size']:g} ({reco.get('size_pct_of_pot')}% of the pot, "
                                f"checked by the bet size tool). {reco.get('size_reason')}")
            if s.get("exploit_note"):
                st.markdown(f"**Exploit note (from your read):** {s['exploit_note']}")
            if s.get("leak_tag"):
                st.markdown(f"**Leak:** {LEAK_TAGS.get(s['leak_tag'], s['leak_tag'])} (`{s['leak_tag']}`)")
            if s.get("numeric_errors"):
                st.caption(f"Model-math mode: {len(s['numeric_errors'])} number(s) differ from the calculators.")

    changed = dict(result.get("range_overrides", {}))
    for (player, street), text in new_ranges.items():
        shown = next(s for s in review["streets"] if s["street"] == street)["ranges"][player]["range"]
        if text.strip() and text.strip() != shown.strip():
            changed[(player, street)] = text.strip()
    st.caption("Think a range is wrong? Edit it above and rerun. Your range replaces the coach's on that street.")
    st.button("Rerun with my ranges", disabled=not changed, on_click=run_review, kwargs={"range_overrides": changed})

# ---------------------------------------------------------------- step 5: the trace
trace_source = result or (read if read and read.get("trace") else None)
if trace_source:
    trace = trace_source["trace"].as_dict()
    with st.expander("How this answer was produced (trace)"):
        totals = trace["totals"]
        cols = st.columns(6)
        for col, (label, key) in zip(cols, [("Model calls", "model_calls"), ("Tool calls", "tool_calls"),
                                            ("Tokens", "total_tokens"), ("Model seconds", "model_seconds"),
                                            ("Failed checks", "failed_checks"), ("Rewrites", "rewrites")]):
            col.metric(label, totals[key])
        st.caption(f"Run {trace['run_id']} · saved to {trace_source.get('trace_path', 'not saved yet')}")
        for e in trace["events"]:
            kind = e["type"]
            if kind == "tool_call":
                st.markdown(f"`{e['n']}` 🔧 **{e['tool']}** ({e.get('street')}) `{json.dumps(e['args'])}`")
                st.json(e["result"], expanded=False)
            elif kind == "model_call":
                asked = f" → asked for: {', '.join(e['tool_calls'])}" if e["tool_calls"] else ""
                st.markdown(f"`{e['n']}` 🤖 **model: {e['purpose']}** · {e.get('seconds')}s · "
                            f"{(e.get('usage') or {}).get('total_tokens', 0)} tokens{asked}")
                if e.get("text"):
                    st.code(e["text"], language="json")
            elif kind == "check":
                mark = "✅ passed" if e["passed"] else "❌ failed"
                st.markdown(f"`{e['n']}` 🧪 **check** ({e['street']}, attempt {e['attempt']}): {mark}")
                for failure in e["failures"]:
                    st.markdown(f"  - {failure}")
            else:
                st.markdown(f"`{e['n']}` **{kind}**")
                st.json({k: v for k, v in e.items() if k not in ("n", "t", "type")}, expanded=False)
        st.download_button("Download this trace (JSON)", json.dumps(trace, indent=2, default=str),
                           file_name=f"pcoach-trace-{trace['run_id']}.json")
