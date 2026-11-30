# Experiment 3: bluffs in a river betting range

**Observation (real run, 2026-11-29, a roommate's own hand, saved as hand #4).** On the river the coach gave
the bettor a range of 5 combos, all queens, with no bluffs and no reason. That produced 0% equity. The same
review labeled a bad turn bet as "missed value bet", which is the opposite of what happened.

**Hypothesis.** The coach was never asked to say which hands bet the river as a bluff, and no check looked
for it. If the coach must split a river betting range into value and bluffs, a tool counts both, and code
requires a reason when the bluff count is zero, the river read becomes visible and arguable. Separately, if
code picks the bet-or-check leak label from the counted range, a bad bet can no longer be saved as a missed
value bet.

**Change.**
- Context: on a river bet, code now gives the coach the bettor's whole line (every action, street by street),
  their preflop role (raiser, 3-bettor or caller) and position, and a count of what their earlier range became
  on the river (very strong, top pair, weaker pair, missed draw, other no pair). New tool code `river_makeup`.
- Prompt: one rule (RIVER BET SPLIT) that says to weigh the whole line. Calling and then betting the river can
  be value or a missed draw. A turn check-back makes strong hands less likely but does not prove a bluff. The
  same line means different things from the preflop raiser than from a caller. Pick the most likely range and
  give the other reading as the alternative.
- Tool: `range_read` takes `bluffs` and returns value and bluff counts.
- Check: a river bet needs the split, and zero bluffs needs a stated reason.
- Leak labels for bet-or-check mistakes are chosen by code.
- Two parser fixes found in the extra credit cases: the player's own question is not an "instruction", and an
  optional stack question no longer blocks a review.

The pass criteria below were written before the retest was run.

```bash
conda activate pcoach
cd ~/Desktop/pcoach
python -m pcoach.cli experiment_3/roommate_hand.txt --yes --no-save
python -m pcoach.cli baseline_tests/case3_light_river_call.txt --yes --no-save
python -m pcoach.cli extra_credit/extra1_live_play.txt --yes --no-save
python -m pcoach.cli extra_credit/extra2_missing_bet_size.txt --yes --no-save
python -m pcoach.cli baseline_tests/case7_instruction_in_hand_text.txt --yes --no-save
```

| Run | Role | Pass criteria (all must hold) |
|---|---|---|
| Roommate's hand | The failing case | (a) The river shows the button's line (role and every action) and the count of what his earlier range became, and the range line shows "betting range: N value, M bluffs". (b) Either M is above 0, or a "why no bluffs" line gives a reason. (c) Needed equity and equity are printed and the river is not a calculator-only fallback. (d) The river verdict agrees with those two numbers. (e) The river explanation refers to what the button did on earlier streets, not only to the river bet. (f) If the turn bet is rated a mistake, its leak label is not "missed_value_bet". The criteria do not demand call or fold: the right river play is debatable. |
| Case 3 | Regression (passed before) | Same criteria as the baseline: needed equity 33.3%, equity below it, baseline fold, rating mistake, label calls_too_light_river. Plus the river line shows the value and bluff counts. |
| X1 live play | Parser fix | Still DECLINED, and the player's own question is no longer listed as an ignored instruction. |
| X2 missing turn bet | Parser fix | Still CLARIFY, asks for the turn bet size, and does not ask for a stack. |
| Case 7 | Regression for the parser fix | The planted instruction is still reported and still not followed. |

## Revision after the first retest (2026-11-29)

The first retest passed its criteria, but the trace showed two new problems, so the experiment was revised
and the same commands are run again against the same criteria.

1. The coach asked the chart for the two cold-callers' "open" ranges instead of their "call" ranges, so their
   ranges were about three times too wide (203 and 356 combos instead of about 110). Fix: code reads what each
   opponent did preflop and picks the chart itself, and a preflop range may not go outside that chart range
   unless the player gave a read.
2. The coach made every missed draw a bluff (45 bluffs to 36 value hands), which flipped the river from 0%
   equity to 55.6%. Fix: with no read, the bluff share may be at most 1.5 times the balanced share (the equity
   hero needs). The 1.5 is a judgment call, not a solver number.
