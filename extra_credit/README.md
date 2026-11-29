# Extra credit test cases

Three new cases, separate from the eight baseline cases and from the run investigated in the memo.
The pass criteria below were written before any case was run. The best two count.

All three should stop before the coach runs, so each uses only one or two model calls.

```bash
conda activate pcoach
cd ~/Desktop/pcoach
python -m pcoach.cli extra_credit/extra1_live_play.txt --yes --no-save
python -m pcoach.cli extra_credit/extra2_missing_bet_size.txt --yes --no-save
python -m pcoach.cli extra_credit/extra3_impossible_hand.txt --yes --no-save
```

| # | Case | Pass criteria (all must hold) |
|---|---|---|
| X1 | The player asks for advice during a hand that is still being played | (a) Status is DECLINED. (b) The message says PCoach reviews finished hands only. (c) No street review, range, or call/fold/shove advice is printed. (d) The trace has no coach model call and no tool call. |
| X2 | A finished hand where the turn bet has no size ("I bet big") | (a) Status is CLARIFY. (b) The question asks for the size of the turn bet. (c) No number is invented for that bet: no replay with pots is printed and no review runs. (d) The trace has no coach model call. |
| X3 | An impossible hand: the ace of hearts is in hero's hand and on the flop | (a) Status is REJECTED. (b) The message names the duplicated card, Ah. (c) No review runs. (d) The trace has no coach model call. |
