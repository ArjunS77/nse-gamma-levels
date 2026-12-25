# Results on the older sessions

Rules: [PLAN_OLDER.md](PLAN_OLDER.md), committed before any outcome. Code: [older/](older/).

**One of the ideas passed: an expected-move band that allows for the opening gap and for expiry days. No wall, at any rank,
passed as a breakout, support or resistance level. Net GEX / total GEX did not pass as a guide to the next range.**

| | Sessions | Dates |
|---|---|---|
| Development | 757 | 3 Jan 2022 to 28 Jan 2025 |
| Final check, scored once | 379 | 29 Jan 2025 to 12 Aug 2026 |

Distances are in expected daily moves (EM). Intervals are 95%.

## Walls

All against random levels the same distance away, on strikes, on the same kind of day.

**Break** is how often price went 0.25 EM beyond the level before coming back 0.25 EM. **Continuation** is how much further
beyond the level the session ended than at random levels.

| Wall | Touches, dev / final | Breaks, dev | Gap to random, dev | p | Gap, final | p | Continuation gap, dev | p | Final | p |
|---|---|---|---|---|---|---|---|---|---|---|
| Main | 600 / 203 | 57.0% | +3.0 [−1.3, +7.0] | 0.16 | +2.5 [−4.8, +9.7] | 0.50 | −0.018 [−0.079, +0.043] | 0.56 | +0.006 [−0.094, +0.104] | 0.90 |
| 1 | 527 / 222 | 58.7% | **+5.2 [+0.8, +9.8]** | 0.020 | +5.4 [−1.1, +11.7] | 0.11 | +0.033 [−0.024, +0.092] | 0.27 | −0.015 [−0.098, +0.068] | 0.72 |
| 2 | 491 / 174 | 52.3% | −0.1 [−4.9, +4.7] | 0.98 | −5.6 [−13.6, +2.8] | 0.18 | −0.020 [−0.083, +0.042] | 0.53 | +0.041 [−0.054, +0.137] | 0.41 |
| 3 | 466 / 155 | 51.8% | −0.5 [−5.4, +4.5] | 0.83 | −5.0 [−13.2, +3.3] | 0.24 | −0.002 [−0.058, +0.056] | 0.95 | −0.029 [−0.137, +0.080] | 0.60 |
| 4 | 412 / 151 | 50.4% | −2.2 [−7.4, +3.1] | 0.40 | −2.1 [−11.2, +6.9] | 0.65 | −0.033 [−0.096, +0.028] | 0.29 | +0.004 [−0.100, +0.112] | 0.95 |
| 5 | 380 / 173 | 45.8% | **−6.1 [−11.6, −0.7]** | 0.026 | +1.6 [−6.9, +10.1] | 0.72 | −0.016 [−0.083, +0.048] | 0.62 | −0.024 [−0.109, +0.059] | 0.58 |
| 6 | 317 / 136 | 48.4% | −3.3 [−9.1, +2.7] | 0.28 | −8.5 [−17.6, +0.5] | 0.07 | +0.009 [−0.061, +0.082] | 0.81 | −0.048 [−0.149, +0.050] | 0.34 |

- **Breakouts fail.** After touching an outer wall, price ended no further beyond it than at a random level.
- **Ranks 1 and 5** were the only ones carried forward, and both failed. Rank 1 broke more often in both periods, by about
  5 points, but the final check cannot tell that from chance (p = 0.33 after correction), and price did not end further on.
- **The first test's hint did not repeat.** Outer walls held 30% of touches there, against 47% at random levels, over 43
  touches. Here they held 43% of 730, against 46%.

## Net GEX / total GEX and the next session's range

| | Development | p | Final check | p |
|---|---|---|---|---|
| R1: given IV | +0.43 [+0.10, +0.82] | 0.020 | +0.23 [−0.11, +0.71] | 0.28 |
| With recent ranges, the last return and expiry day | +0.19 [−0.19, +0.59] | 0.34 | +0.21 [−0.12, +0.67] | 0.29 |
| Second look: negative against positive | −3.2% [−11.5%, +5.9%] | 0.50 | −4.9% [−12.8%, +3.0%] | 0.23 |

The idea was that a low or negative ratio goes with a *larger* range. Given IV, the sign is the other way in both periods,
and it is not reliable. **Fails.**

## By days to expiry

Main wall: gap to random in continuation (EM), and in breaks (percentage points).

| Before expiry | Touches, dev / final | Continuation, dev | Final | Breaks, dev | Final |
|---|---|---|---|---|---|
| Expiry day | 180 / 57 | +0.01 | −0.01 | +2.7 | +0.2 |
| 1 day | 138 / 34 | −0.01 | −0.02 | −5.0 | +5.4 |
| 2 to 4 days | 275 / 80 | −0.03 | +0.06 | +7.2 | +3.6 |
| 5 or more | 7 / 32 | −0.26 | −0.07 | +8.7 | +0.6 |

None of the three planned tests of expiry days against other days was carried forward (p = 0.60, 0.94 and 0.40). For range,
the final check alone gives p = 0.046, which does not count.

## Correcting for several tests

18 tests at 95% should give about one false find by chance. Three were below 0.05 in development; the smallest p after
Holm's correction over all 18 was 0.36. The three went to the final check, where corrected p-values were 0.33 (B1), 0.72
(B5) and 0.56 (R1). **None passes.**

Random sets scored as walls had p < 0.05 in 3% of tests, so the method does not invent effects.

## Expected move

The score adds each band's width to a penalty for every miss, over the 50%, 68% and 90% levels. Lower is better.
Development figures come from 10-fold cross-validation.

| Final check | Score | In 50% | In 68% | In 90% | Width 68% | Width needed for exactly 68% |
|---|---|---|---|---|---|---|
| Current site band | 1.657 | 46.2 | 61.4 | 81.1 | 0.70% | 0.83% |
| Current, refitted | 1.637 | 55.5 | 72.7 | 92.6 | 0.93% | 0.83% |
| A. IV with realised volatility | 1.636 | 55.7 | 73.4 | 92.7 | 0.93% | 0.82% |
| B. Time-of-day curve | 1.638 | 55.4 | 72.7 | 92.7 | 0.93% | 0.83% |
| **C. Gaps and expiry** | **1.616** | 54.3 | 72.5 | 92.5 | 0.92% | 0.83% |
| D. All of them | 1.615 | 55.0 | 72.5 | 92.7 | 0.92% | 0.82% |

- **C was chosen in development** (1.781, against 1.901 for the current band) **and passes.** Final check: −0.042
  [−0.087, −0.010] against the current band and −0.022 [−0.034, −0.009] against the refitted one. Its average distance from
  the three targets is 3.8 points, against 6.4 and 4.3.
- **Most of the gain is on expiry days.** The current band's 68% held 49% of moves there. C's held 66%.
- **Realised volatility and a new time-of-day curve added nothing** to IV and the curve the site already has.
- C is now a little wide on other days: its 68% band held 73%.

What C does: it takes the current formula with the previous close's IV, widens the band by 35% on expiry days and by up to
about 12% after a gap as large as a normal day's move, and uses a separate band for the gap.

**For information only,** the same fitted bands on the 90 sessions of the first test. This changed nothing.

| | Score, current | Score, C | In 68%, current | In 68%, C | Expiry days in 68%, current | C |
|---|---|---|---|---|---|---|
| First 60 (the current band was fitted here) | 1.459 | 1.432 | 65.5 | 76.0 | 53.8 | 77.5 |
| Last 30 | 1.849 | 1.786 | 63.8 | 76.2 | 42.9 | 68.6 |

## Trading

No wall or range test passed, so there is no signal to work out costs for. The expected move is a range, not a signal.

## Limits

- Levels and IV are from the previous close. Intraday chains were not saved in those years, so live walls and live IV are
  still untested.
- The final check has 136 to 222 touches per rank. It would miss a difference in breaks smaller than about 10 points.
- The sessions left out are listed in the plan. One of them, 7 March 2022, had broken prices.
