# Results on the older sessions

Rules: [PLAN_OLDER.md](PLAN_OLDER.md), committed before any outcome. Code: [older/](older/).

**No wall, at any rank, passed as a breakout, support or resistance level. Net GEX / total GEX did not pass as a guide to
the next range.** The expected-move result is withdrawn; see below.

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

**Withdrawn.** An earlier version of this file said that a band allowing for the opening gap and for expiry days had passed.
The scoring was wrong. It kept the previous close's IV fixed while the clock ran towards expiry, which made the current
band about 21% too narrow after weekends and 30% too narrow on expiry days. Real IV rises to make up for the time that
passes, and the live band sees that. The new band only repaired the error.

The site's band has not changed. The wall and range tests do not use this step, so they are not affected.

## Trading

No wall or range test passed, so there is no signal to work out costs for.

## Limits

- Levels and IV are from the previous close. Intraday chains were not saved in those years, so live walls and live IV are
  still untested.
- The final check has 136 to 222 touches per rank. It would miss a difference in breaks smaller than about 10 points.
- The sessions left out are listed in the plan. One of them, 7 March 2022, had broken prices.
