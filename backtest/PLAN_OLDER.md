# Test rules for the older sessions

Written and committed before any outcome was calculated. Anything decided later is listed at the end.

The [first test](PLAN.md) used 90 sessions from 13 August 2026. Those are not used here, to choose or to check anything.

## Data

- **Levels:** NSE's end-of-day option files, 31 December 2021 to 11 August 2026.
- **Prices:** 1-minute NIFTY, BANKNIFTY and India VIX bars, 3 January 2022 to 12 August 2026 (1,143 days).
- **Left out:** sessions with under 95% of their minutes, or over 30 minutes without a price change. That removes four
  Diwali evening sessions, two short Saturday sessions and 7 March 2022, and leaves 1,136 sessions.
- **No lookahead:** a session uses only the option file of the last trading day before it, and earlier prices.
- **Split by time:** the first 757 sessions are for development. **The last 379 are the final check, scored once.**

### Things that changed over the period

| Change | How it is handled |
|---|---|
| Expiry days (Thursday, Wednesday, Tuesday) and holidays | Expiry dates are read from each file, and time is counted in actual sessions |
| BANKNIFTY weekly options ended in November 2024 | "Nearest expiry" is whatever the file has, as on the site |
| Lot sizes | Not needed: the files count units, and GEX uses units |
| File format, from January 2024 | The older one has no index price, so the official daily close is used, and it has a closing price but no last price |
| Closing auction from 3 August 2026 | Continuous trading ends at 15:15 from then and at 15:30 before. The auction is never used |

Distances are in *expected daily moves* (EM): one standard deviation from close to close, from at-the-money IV at the
previous close.

## Walls

The site's rule, unchanged: on each side of the previous close, the seven strikes with the largest net GEX of that side's
sign, nearest expiry. "Main" is the wall on the site, and walls 1 to 6 follow.

A level is **in play** if the session opens on its near side, and **touched** when a 1-minute bar first reaches it. For
each touch:

- **Break:** price goes 0.25 EM beyond the level before it moves back 0.25 EM. If neither happens it counts for neither.
- **Continuation:** how far beyond the level the session ends, in EM. Negative if it ended back on the near side.

The largest move beyond the level is reported too, but is not a test of its own.

### Random sets

Each session's whole set (both sides, all seven, with its distances in EM) is placed on every other session in the same
period, and each level is moved to the nearest strike (50 points for NIFTY, 100 for BANKNIFTY). So the random sets have the
same number of levels, the same spacing, and also sit on strikes. The only thing they lack is that day's open interest.

**Each touched wall is compared with random levels the same distance away:** its own distance, on every other session where
that level was touched, for the same index and side. Being nearer, or having more levels, gives no advantage. The average
difference is the *gap*. Levels not moved to strikes, and main walls moved to round numbers (100 and 500 points), are
shown as second looks.

## Tests

| Tests | Question | Statistic |
|---|---|---|
| C0–C6 | Does price continue further after touching each rank of wall? (C0 is the outer wall as a breakout level) | Continuation gap |
| B0–B6 | Does each rank break more, or hold more, than random? | Break-rate gap |
| R1 | Does a lower net GEX / total GEX mean a larger range next session, given IV? | Coefficient on the ratio |
| D1–D3 | Do C0, B0 and R1 differ on expiry days? | Expiry-day value minus the rest |

That is 18 tests, all two-sided. Intervals are 95%, from resampling whole sessions, so both indices and all levels of a
session stay together. For R1 and D3 blocks of 10 sessions are resampled, because volatility comes in runs. p-values use the
normal distribution with the resampled standard error.

**R1:** log of (high − low) / previous close, on a constant for each index, log(EM / close), and net GEX / total GEX for the
nearest expiry. Second looks: all expiries, and negative against positive. It must also keep its sign and p < 0.05 with
these added: the previous session's return, log ranges of the last 1, 5 and 20 sessions, and an expiry-day constant. Net GEX
falls when the index falls, and ranges grow after falls for other reasons.

**By days to expiry:** every result is also shown for expiry day, 1, 2–4 and 5 or more sessions before it.

### Correcting for several tests

1. **Development:** a test is carried forward if p < 0.10.
2. **Final check:** p-values of the tests carried forward are adjusted together (Holm). **Pass** means adjusted p < 0.05 with
   the same sign as in development. R1 must also lower the prediction error in the final check.
3. Anything else fails. All 18 are reported either way, with Holm's correction over all 18 in development.

### Checks on the method

Before the real walls are scored, random sets are scored as if they were walls, 200 times. About 5% should have p < 0.05.

## Expected move

**Question:** how far the index ends from where it is now, at 09:15, 11:00, 13:00 and 14:30, and how far it opens from the
previous close. IV is from the previous close throughout, because past intraday chains do not exist. The live band uses
live IV, which this cannot test.

| Band | What it uses |
|---|---|
| Current | The site's band exactly as it is, with the settings from the first test |
| Current, refitted | The same, with its scale fitted on development sessions |
| A. Blend | IV and realised volatility of the last 5 and 20 sessions, combined in logs |
| B. Time of day | Current, refitted, with a time-of-day curve measured on development sessions |
| C. Gaps and expiry | Current, refitted, plus the size of today's opening gap, an expiry-day factor, and a separate band for the gap |
| D. All of them | A, B and C together |

Weights are fitted on development sessions. Each band has widths for 50%, 68% and 90%, from the development sessions' own
quantiles. The current band is only defined at 68%, so its 50% and 90% widths assume a normal distribution.

**Judged by the interval score**, averaged over the three levels, in % of the index. It adds the band's width to a penalty for
every miss, so a wider band scores worse unless it catches enough more. Coverage and width are shown separately, and also
the width each band would need to cover exactly the target.

- **Development:** the candidate among A to D with the best score in 10-fold cross-validation over blocks of time.
- **Final check, once:** it replaces the current band only if its score is better than *both* current versions, with a 95%
  interval of each difference below zero, and its average distance from the three coverage targets is no larger.

## Trading

For any wall test that passes, results per trade are worked out after brokerage, taxes, exchange charges and slippage:
enter at the touched level, leave at the end of continuous trading. Nothing is estimated for tests that fail.

## Changes after this was committed

All before any outcome was calculated:

1. **Random levels are also matched on expiry day.** A wall on an expiry day is compared only with random levels on other
   expiry days, and the same for other days. Walls sit closer to the index near expiry, and the index may move more or less
   than options price in on those days, which would otherwise look like an effect of walls. If fewer than 10 random touches
   are left, all days are used.
2. **The method check** draws its random sets from sessions of the same kind, for the same reason.
3. **Expected move, details the plan left open.** Realised volatility comes from 5-minute moves plus the overnight gap. The
   live band has no separate figure for the gap, so the gap that its own settings imply is used for both current versions.
   A to D are fitted by the average size of moves relative to the band's width. The first 20 sessions are left out, because
   realised volatility needs them. The five forecasts of a session (the gap and four times of day) count equally.
4. **The method check came out a little strict:** random sets had p < 0.05 in 4% of break tests and 2% of continuation tests.
   Sessions with large moves count for the walls and for the random levels alike, and resampling does not know that. The pass
   rule stays as it is. As a second look, each rank's gap is also compared with those of 400 shuffled sets.
5. The Diwali evening session of 12 November 2023 has no official close, so the next session uses the close before it.

After development, before the final check:

6. **Carried forward:** B1 (breaks more than random, p = 0.020), B5 (breaks less, p = 0.026) and R1 (a *higher* ratio goes
   with a larger range, p = 0.020). None survives Holm's correction over all 18. For the expected move, version C.

After the final check:

7. **The expected-move comparison was scored wrongly, and its result is withdrawn.** IV was held at the previous close's value
   while the time to expiry ran down, so every band shrank after each night and weekend. The daily move priced in at the
   close now stays the same all session, as in the first test. The final check had already been used, so it was not
   scored again.
