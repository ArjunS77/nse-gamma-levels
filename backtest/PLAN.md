# Test rules

Written and committed before any outcome was calculated. Anything decided later is listed at the end.

## Data

- **Levels:** NSE end-of-day option files for 91 closes, 12 August to 22 December 2026 (23 December's is not used).
- **Prices:** 1-minute NIFTY and BANKNIFTY bars for 90 sessions, 13 August to 23 December 2026. The Diwali evening
  session on 8 November is left out.
- **No lookahead:** a session is tested only against levels from the close before it.
- **Continuous trading only.** The closing auction (from 15:15 before 7 December, from 15:30 since) prints one price
  that nobody could have traded a level against, so it never counts as a touch.
- **Tune on the first 60 sessions** (13 August to 9 November). **Check once on the last 30** (11 November to 23 December).

Distances are in *expected daily moves* (EM): one standard deviation over one session, from at-the-money IV at the
previous close.

## Levels

| Name | Definition |
|---|---|
| Outer walls | The site's walls, nearest expiry (all expiries as a second look) |
| Inner walls | The same definition, only strikes within 1 EM of the close |
| Activity levels | The largest gamma-weighted OI change at or above, and at or below, the close, within 1 EM |

## Touch, hold, break

1. A level is **in play** if the session opens on the near side of it. If the open gaps past it, it is not tested.
2. It is **touched** when a 1-minute bar first reaches it.
3. After the touch it **holds** if price moves back 0.25 EM before going 0.25 EM beyond, and **breaks** if the
   opposite happens first. If neither happens before the close it is unresolved and counts for neither.
4. **Hold rate** = holds / (holds + breaks). **Touch rate** = touched / in play.

If levels mean nothing, the hold rate is near 50%. The 0.25 EM is fixed. 0.15 and 0.40 are shown for reference only.

## Baselines

- **Random:** the walls' own distances dealt out to every other session in the same period, same index and side.
- **Round numbers:** those random levels moved to the nearest multiple of 100 (NIFTY) or 500 (BANKNIFTY), leaving out
  any that land on that session's wall.

## Verdict for each kind of level, both indices and sides together

- **Pass:** in the last 30 sessions the hold rate beats both baselines, and the 90% interval of each difference is
  above zero.
- **Unproven:** it beats both baselines in the first 60 and in the last 30, but an interval includes zero.
- **Fail:** anything else.

Intervals come from resampling whole sessions, so both indices and both sides of a session stay together.

## Tuned on the first 60 sessions only

- Inner walls: nearest or all expiries, and the lead over the next strike needed to count as clear (1, 1.1, 1.25 or
  1.5), taking the largest hold-rate gain over the better baseline that still shows a level at least half the time.
- Ratings: a level gets one point for a share of nearby absolute GEX above the median, and one for a lead above the
  median (medians per index and kind). Two points is strong, one medium, none weak. Medians use no outcomes.
  Ratings pass if strong levels hold more often than weak ones in both periods.
- Expected move: one scale factor, and whether variance is spread evenly over the session or by its measured shape.
- Range test: which net GEX measure to use.

## Expected move

From prices at 09:15, 11:00, 13:00 and 14:30, using IV from the previous close: how often the end of continuous
trading lands inside the band. The target is 68%. The baseline is the same band built from the last 20 days' realised
volatility, with its own scale factor. Both are compared on coverage and on the interval score (lower is better).

## Does net GEX predict the next session's range?

- Outcome: log of (high − low) / previous close, in continuous trading.
- Control: log of EM / previous close, plus a constant per index.
- Candidates: sign or ratio of net GEX, nearest or all expiries. The best one by cross-validated error on the first
  60 sessions is checked on the last 30: does adding it lower the error against IV alone?
- **Pass** if the error falls in the last 30 and the 90% interval of the coefficient over those sessions excludes zero
  with the same sign as in the first 60.

## What this data cannot test

NSE does not publish past intraday option chains. So today's activity levels, levels recalculated during the day, the
live expected move and intraday net GEX readings cannot be tested. The previous day's versions are tested instead.
