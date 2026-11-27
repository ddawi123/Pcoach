# PCoach

A post-session poker coach. You paste one finished No-Limit Hold'em cash hand in your own
words. PCoach replays it, reviews your decision on each street (preflop, flop, turn, river),
and remembers mistakes that repeat across hands.

It reviews finished hands only (no live-play advice) and supports heads-up and three-player pots.

## How it works

```
your text
   │
   ▼
Parser (AI, one call)          pcoach/parser.py     text -> structured hand, invents nothing
   ▼
Validator (code)               pcoach/validator.py  duplicate cards, illegal actions, stacks, pot per street
   ▼
You confirm the replay         app.py               nothing is analysed before this
   ▼
Coach agent (AI + tools)       pcoach/coach.py      one decision per street; the model chooses which tools to call
   │   tools (code):           pcoach/tools.py      preflop_chart, range_read, pot_odds, mdf, bet_size, equity
   ▼
Checks (code)                  pcoach/checks.py     right tools called, ranges only narrow, every % came
   │                                                from a tool, verdict follows the numbers
   │   fail once -> the model rewrites; fail twice -> calculator results only
   ▼
Memory (SQLite)                pcoach/memory.py     hand log + leak tags; a tag on 3 hands is a pattern
   ▼
Trace (JSON)                   pcoach/trace.py      every model call, tool call, check and memory step
```

The two AI capabilities are the **tool-using agent** (the coach decides which calculators to call
and may only quote numbers they returned) and **persistent memory** (the leak profile is read
before each review and updated after it).

"GTO-based" here means solver-style principles computed with simple math: pot odds against
equity, minimum defense frequency, balanced bluff share for a bet size, and one simplified
preflop chart. It is not a solver. A read you give about an opponent goes into a separate
exploit note and does not change the baseline verdict.

## Set up (about 10 minutes)

You need Python 3.10 or newer.

```bash
cd pcoach
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Get a free Gemini API key at https://aistudio.google.com/apikey (no card needed), open `.env`,
and paste it after `GEMINI_API_KEY=`. The `.env` file is listed in `.gitignore`, so the key
never goes to GitHub. Do not paste the key anywhere else and do not screenshot it.

Check that the key works:

```bash
python -m pcoach.cli --check-key
```

If it says the model is unknown, pick a "flash" model from the list it prints and put that
name after `GEMINI_MODEL=` in `.env`.

## Run

```bash
streamlit run app.py                                             # the app
python -m pcoach.cli sample_hands/01_heads_up_river_call.txt     # the same pipeline in the terminal
python -m pytest                                                 # automated tests, no key needed
```

The free tier allows only a few model calls per minute. One hand takes roughly 12 to 18
calls, so a review can take a minute or two; when Gemini says "slow down" the app waits and retries.

## Where things are saved

- `data/pcoach.db`: the memory (hand log and leak tags). Delete the file, or use "Erase memory" in the app, to start fresh.
- `traces/<run id>.json`: one trace per run. The same trace is shown in the app under "How this answer was produced".

Both folders are in `.gitignore`.

## Switches for experiments

Set these in `.env`. Leave them alone for the baseline.

| Setting | Values | What it changes |
|---|---|---|
| `PCOACH_MATH_MODE` | `tools` (baseline), `model` | `model` removes the calculators and lets the model do the math. Code still recomputes the true numbers and records every difference in the trace. |
| `PCOACH_MEMORY_MODE` | `summary` (baseline), `raw`, `none` | What the coach sees from memory: the short leak profile, the last 10 hands, or nothing. |
| `PCOACH_DISABLE_TOOLS` | e.g. `equity` | Makes a calculator unavailable, to test that the coach says "could not be computed" instead of guessing. |

## Known limits of this first version

- The preflop chart (`pcoach/chart.py`) is a simplified chart written by hand for 6-max cash at about 100 big blinds. It is not solver output.
- Flop and turn verdicts compare raw equity with pot odds. They ignore future betting (implied odds, having to fold later).
- Opponent ranges are the model's estimate. The checks make sure a range only narrows and that the numbers match it, not that the range is a good read. You can edit any range in the app and rerun.
- One decision per street is reviewed (your last one that involved chips).
- Editing a range reruns the whole hand, not only the later streets.
- Cash games only: no tournaments, antes, straddles or side pots. Four or more players in the pot are declined.
- The automated tests use a scripted stand-in for the model. They prove the code around the model works; they say nothing about how good the real model's answers are. That is what the baseline test cases are for.
