# Test results

The rules are in [PLAN.md](PLAN.md), committed before any outcome was calculated. The settings in `tuned.json` were
committed before the last 30 sessions were opened, and those sessions were scored once.

**None of the levels beat random levels or round numbers. Net GEX did not predict the next session's range. Only the
expected move passed.**

| Idea | Verdict | On the site |
|---|---|---|
| Outer walls (the existing ones) | Fail | Kept, with this result beside them |
| Inner walls | Fail | Dropped |
| Activity levels (previous day's) | Fail | Dropped |
| Strong / medium / weak ratings | Fail | Dropped |
| Positive or negative net GEX as a range signal | Fail | Wording about calm or trending days removed |
| Expected move | Pass | Added |

## Walls and activity levels

Hold rate: how often price moved back 0.25 of an expected daily move before going 0.25 beyond. Both indices and both
sides together. Brackets are 90% intervals, in percentage points.

**Last 30 sessions (the check)**

| Level | Touched / in play | Held | Hold rate | Random | Round | Gap to random | Gap to round |
|---|---|---|---|---|---|---|---|
| Outer, nearest expiry | 15 / 117 | 2 of 11 | 18% | 46% | 49% | −28 [−48, −8] | −31 [−52, −9] |
| Outer, all expiries | 12 / 117 | 2 of 9 | 22% | 46% | 48% | −23 [−47, +2] | −26 [−51, 0] |
| Inner | 50 / 111 | 22 of 44 | 50% | 47% | 50% | +3 [−10, +15] | 0 [−20, +20] |
| Activity | 64 / 95 | 31 of 58 | 53% | 47% | 46% | +7 [−3, +17] | +7 [−11, +25] |

**First 60 sessions (tuning)**

| Level | Touched / in play | Held | Hold rate | Random | Round | Gap to random | Gap to round |
|---|---|---|---|---|---|---|---|
| Outer, nearest expiry | 35 / 233 | 11 of 32 | 34% | 47% | 49% | −12 [−25, 0] | −14 [−32, +4] |
| Outer, all expiries | 31 / 235 | 8 of 28 | 29% | 47% | 48% | −18 [−31, −5] | −19 [−36, −1] |
| Inner | 77 / 220 | 31 of 73 | 42% | 48% | 55% | −5 [−13, +2] | −12 [−23, −1] |
| Activity | 86 / 191 | 32 of 83 | 39% | 46% | 49% | −8 [−15, 0] | −10 [−21, +1] |

- **Outer walls broke more often than random levels, in both periods.** Over all 90 sessions they held 13 of 43 times
  (30%) against 47% for random levels, a gap of −17 [−28, −6]. This is the opposite of what a wall is meant to do. It was
  not a hypothesis set in advance and rests on 43 touches, so it is not evidence for trading breakouts.
- **Touch rates** were about the same as random: 14% against 17% for outer walls and 38% against 39% for inner walls.
- **Requiring a clear lead made inner walls worse.** In tuning, hold rates fell from 41–43% with no filter to 28% when the
  leader had to be 1.5 times the next strike. So no filter was chosen, and "no clear level" almost never applied.
- **Other distances** (0.15 and 0.40 of an expected daily move) over all 90 sessions gave no level a higher hold rate than
  either baseline.

## Ratings

| | Strong | Medium | Weak | Strong − weak |
|---|---|---|---|---|
| Outer, first 60 | 4 of 10 | 4 of 11 | 3 of 11 | +13 [−24, +50] |
| Outer, last 30 | 0 of 1 | 0 of 5 | 2 of 5 | −40 [−75, 0] |
| Inner, first 60 | 7 of 25 | 5 of 16 | 19 of 32 | −31 [−52, −9] |
| Inner, last 30 | 7 of 11 | 6 of 15 | 9 of 18 | +14 [−22, +47] |

The sign changes between periods for both kinds.

## Expected move

In the last 30 sessions, 2 indices and 4 times a day (240 readings that overlap within a day):

| Band from | Inside (target 68%) | Interval score, lower is better |
|---|---|---|
| Implied volatility | 64% [55%, 73%] | 1.594 |
| Last 20 days' realised volatility | 80% [71%, 87%] | 1.705 |

The difference in score is −0.11 [−0.18, −0.04]. In the first 60 sessions the two were level (1.259 and 1.261).

Taken as they are, option prices overstate the move within a session: the band had to be scaled by 0.64, partly because
about 30% of a day's variance came overnight.

## Net GEX and the next session's range

| | First 60 | Last 30 | All 90 |
|---|---|---|---|
| Effect of positive net GEX on the log of the range, given IV | +0.06 [−0.07, +0.18] | −0.22 [−1.77, +0.36] | +0.03 [−0.08, +0.15] |
| Range / expected daily move, positive days | 1.21 (96) | 1.27 (58) | 1.24 (154) |
| Range / expected daily move, negative days | 1.06 (24) | 1.48 (2) | 1.10 (26) |

Counts are index-days. Adding net GEX raised the error in the last 30 sessions from 0.1090 to 0.1100, and all four
versions of it raised the cross-validated error in the first 60. **Only 2 index-days were negative in the last 30**, so
that period says almost nothing about negative gamma. Over all 90 there is no sign of the usual claim that positive gamma
means smaller ranges.

## How much this sample could show

- Made-up prices with no effect gave false alarms 5–6% of the time, as they should. An effect that raised the hold rate from
  about 48% to 66% was found in 84–89% of 90-session runs.
- In the last 30 sessions alone, only gaps of about 31–33 points (outer), 18–30 (inner) and 15–28 (activity) would be
  found 80% of the time. Smaller real effects could be missed. Over all 90, the figures are 16–20, 10–16 and 9–15.
- The index rose over the period (NIFTY 4.5%, BANKNIFTY 8.8%). Other markets may differ.

## Not tested

NSE does not publish past intraday option chains, so these could not be tested: today's activity levels, walls
recalculated during the day, the expected move from live IV, and intraday net GEX readings including the neutral zone.

## Run it again

```
python backtest/fetch.py data/backtest
python backtest/closes.py data/backtest
python backtest/score.py data/backtest tune
python backtest/ranges.py data/backtest tune
python backtest/score.py data/backtest check
python backtest/ranges.py data/backtest check
```
