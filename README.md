# NSE gamma levels

A free website that shows gamma exposure (GEX) levels for NIFTY and BANKNIFTY, refreshed every 30
minutes in market hours. The same code also runs as a command-line tool.

The website is static files on GitHub Pages. There is no server and nothing to pay for.

```
NSE option chain -> update_site.py -> site/data/*.json -> build_site.py -> GitHub Pages
```

Live site: <https://arjuns77.github.io/nse-gamma-levels/>

Updates are run by a **Windows laptop**, with **GitHub Actions** as a backup. NSE refuses some of GitHub's
servers and not others: on 23 December 2026 two test runs worked and the third got "HTTP 403".

## Set up your own copy

Needs a free GitHub account, [Git](https://git-scm.com) and Python 3.11 or newer.

1. Create a **public** repository on GitHub (free Pages needs public) and push this folder to it.
2. In the repository, open **Settings > Pages** and set **Source** to **GitHub Actions**.
3. Open **Actions > Update levels > Run workflow**. This fetches the levels and publishes the site.
4. Turn on the laptop schedule below too. Some GitHub runs will fail with "HTTP 403", because NSE blocks
   some of GitHub's servers.

## Turn updates on and off

You can use either one or both. Both run at 9:15, 9:45 and so on to 15:45 IST, Monday to Friday. The last one waits
for the closing chain. On NSE holidays they do nothing, using NSE's own list plus `extra_holidays` in `config.toml`.
With both on, the same snapshot is never stored twice, and a refused GitHub run leaves the site as it was.

If NSE still shows an earlier session's chain, for example on a closure missing from its list, the run counts as missed
and nothing is saved as a new session.

### GitHub Actions

On GitHub, open **Actions > Update levels**, then **...** at the top right, and choose **Disable
workflow** or **Enable workflow**. **Run workflow** updates the site straight away at any time.

GitHub starts scheduled jobs only when it has capacity. On 23 and 24 December 2026 it started 3 of 14 each day, all
after the close, so an outside timer starts them on time.

### Outside timer

A free [cron-job.org](https://cron-job.org) job asks GitHub to run **Update levels** at 15 and 45 minutes past each
hour from 9:15 to 15:45 IST, Monday to Friday. NSE still refuses some of GitHub's servers, so some updates fail.

- **Address:** `POST https://api.github.com/repos/ArjunS77/nse-gamma-levels/actions/workflows/update.yml/dispatches`
- **Body:** `{"ref": "main", "inputs": {"force": "false"}}`. With `false`, nothing is updated outside market hours.
- **Headers:** `Accept: application/vnd.github+json` and `Authorization: Bearer <key>`
- **Key:** a GitHub fine-grained token for this repository only, with **Actions: Read and write** and nothing else. It
  can start, cancel and switch off this repository's workflows, but it cannot change files. Never commit it. It
  expires within a year, so make a new one before then and replace it in the job.

To stop it, disable the job on cron-job.org, or delete the key on GitHub.

### Windows laptop

First time only: get a permanent copy of the project, because the schedule runs from wherever it was
turned on. In PowerShell:

```
git clone --single-branch https://github.com/ArjunS77/nse-gamma-levels.git $HOME\nse-gamma-levels
cd $HOME\nse-gamma-levels
pip install -r requirements.txt
```

Then, in that folder:

```
powershell -ExecutionPolicy Bypass -File laptop\schedule.ps1 on
powershell -ExecutionPolicy Bypass -File laptop\schedule.ps1 off
powershell -ExecutionPolicy Bypass -File laptop\schedule.ps1 status
powershell -ExecutionPolicy Bypass -File laptop\schedule.ps1 run
```

`run` updates once now. The laptop must be signed in to Windows. It wakes from sleep for each update if Windows allows
wake timers (Power Options > Sleep), which is normally only when plugged in, and stays awake until the update ends.
Otherwise it catches up when it next wakes. It does not wake on NSE's holidays: the schedule leaves out the next two, and
the updates add new ones as NSE announces them. Messages go to `output\site_update.log`.

### Run log and alerts

Every update on a trading day is recorded, whether it worked or not. An update slot counts as successful if the laptop or
GitHub saved a chain from that half hour for both indices. It is also marked partial if a later expiry was missing. That
happens when NSE has just listed an expiry that has no contracts yet, which the "all expiries" view leaves out.

- [LOG.md](https://github.com/ArjunS77/nse-gamma-levels/blob/chains/LOG.md) has one line per day: due, worked, missed, partial,
  and how many runs worked on each computer. `log.csv` has the same, and `runs/` has the details of every run.
- **Two missed in a row:** GitHub opens an issue assigned to the repository's owner, who gets an email, and closes it once
  updates work again. The laptop shows a Windows notification as well, in case GitHub is not running.
- **To test the alert:** Actions > Update levels > Run workflow, and tick "Only send a test alert".

## What the site shows

- **Spot** and the time of NSE's data. A warning appears if the data is more than 45 minutes old in
  market hours, or if updates stopped before the previous close.
- **Expected move** for the rest of today, as a band around spot.
- **Call wall, put wall, max gamma strike, zero gamma (as a range), net GEX, max pain, put-call ratio.**
- **Net GEX meter**: net GEX as a share of total GEX, with a neutral zone, ranked among similar past days.
- **Net GEX by expiry**: the nearest, all of them, and all but the nearest.
- **All call and put walls**: the main wall and the next six on each side, strongest first. These are untested open-interest
  levels, not support or resistance.
- **Net GEX by strike**, and how the levels moved through the day.
- **Nearest / All expiries.** BANKNIFTY has no weekly options, so its nearest expiry is monthly.
- **Who holds index options**: NSE's daily participant-wise open interest. This is end-of-day context
  for all index options together. It is not per strike and is not used in the levels.

After an expiry's 15:30 close, "Nearest" moves to the next expiry.

## What testing showed

Each close's levels were tested on the next session, twice, with the rules committed first:

| Test | Sessions | Results |
|---|---|---|
| First test | 90, from 13 August to 23 December 2026 | [backtest/RESULTS.md](backtest/RESULTS.md) |
| Older data | 1,136, from January 2022 to 12 August 2026 | [backtest/RESULTS_OLDER.md](backtest/RESULTS_OLDER.md) |

- **Walls failed** in both, as support and resistance. The older data also tested all seven ranks, and walls as breakout
  levels. Both failed.
- **Net GEX failed** in both as a guide to the next session's range, once IV was taken into account.
- **The expected move worked** in the first test.
- Inner walls, daily activity levels and strength ratings were tried in the first test, failed, and are not shown.

## Data files

These are published with the site and rebuilt on every refresh. GitHub Pages can serve a copy up to 10
minutes old, so check the time inside.

| Address | Contents |
|---|---|
| <https://arjuns77.github.io/nse-gamma-levels/latest.json> | Every level for both indices |
| <https://arjuns77.github.io/nse-gamma-levels/latest.txt> | The same as plain text |

The home page's HTML also contains these levels, so they show without JavaScript. `build_site.py` makes
all three from the first file below, when the site is published.

| File in the repository | Contents |
|---|---|
| `site/data/latest.json` | Current levels and GEX by strike for each index |
| `site/data/history/YYYY-MM-DD.json` | Every snapshot's levels for that day, kept permanently |
| `site/data/net_gex_history.csv` | Net and total GEX per index per trading day, for the meter |

### Saved option chains

NSE does not publish past intraday option chains, so each successful update also keeps the full chain it fetched, for
testing levels later. The laptop and GitHub both add theirs to the
[`chains` branch](https://github.com/ArjunS77/nse-gamma-levels/tree/chains), one file per index and NSE time, such as
`2026-12-24/NIFTY_154500.json.gz`. Each has the spot price, NSE's time, lot sizes, and every option's expiry, strike,
side, open interest, change in open interest, volume, last price and NSE's implied volatility.

- **Separate from the website.** The site is built from `main` only, so visitors never load the chains, and a normal copy
  of the project needs only `git clone --single-branch`.
- **No repeats.** Files are named by NSE's time, so the same chain is kept once, whichever computer fetched it. NSE revises
  open interest in the evening but leaves the closing chain's time as it was. The first copy stays. `saved_at` in the file
  shows when it was fetched. A copy is replaced only if it was missing some expiries.
- **Size:** about 26 kB per update for both indices. 14 updates a day from both computers come to 180 MB a year at most.
  GitHub asks for repositories to stay under 1 GB, so there is room for about five years. `LOG.md` shows the total.
- **On the laptop** they are in `data/chains/`, which is a copy of the branch, so it also has GitHub's.
- **Public.** Anyone can download them, as with everything in this repository.
- If a chain cannot be saved, the log says so and the site is updated as usual. If GitHub cannot be reached, the chain
  stays on the laptop and goes up with the next update.

To read one and work out its levels:

```python
from pathlib import Path
from gex.chain_store import read_chain
from gex.config import load_config
from gex.levels import analyse

chain, lot_sizes = read_chain(Path("data/chains/2026-12-24/NIFTY_154500.json.gz"))
print(analyse(chain, lot_sizes, load_config()).levels)
```

## Command line

```
pip install -r requirements.txt
```

| Command | What it does |
|---|---|
| `python main.py` | NIFTY and BANKNIFTY, nearest expiry: table, CSV and chart in `output/` |
| `python main.py --symbol NIFTY --expiry 05-Jan-2027` | One index, a chosen expiry |
| `python main.py --expiry all` | All expiries added together |
| `python main.py --by-expiry` | Each expiry's strikes, OI, time and GEX, then nearest against all |
| `python main.py --list-expiries` | Show the expiries NSE has |
| `python main.py --loop` | Refresh every 5 minutes in market hours and log to `output/levels_log.csv` |
| `python backfill.py` | Fill missing days in the meter's history from NSE's end-of-day files |
| `python update_site.py --force` | Refresh the website's data on this computer only |
| `python build_site.py` | Build the published site into `_site/` |
| `python -m http.server 8765 --directory _site` | View it at <http://localhost:8765> |
| `python -m pytest` and `node --test "tests/*.test.mjs"` | Run the tests |

### If NSE blocks the command-line tool

It retries 4 times, then looks in `data/manual_csv/` for a CSV you downloaded:

1. Open <https://www.nseindia.com/option-chain>. (It may move you to nseindia.in, also NSE's own site.)
2. On the **Equity Stock** tab, under **View Options Contracts for**, choose NIFTY or BANKNIFTY.
3. Choose the **Expiry Date** and wait for the table to reload. Leave **Strike Price** on "Select".
4. Note the **Underlying Index** value and the **As on** time above the table. The CSV has neither.
5. Click **Download (.csv)**, move the file to `data/manual_csv/` and keep its name.
6. Run:

```
python main.py --symbol NIFTY --csv "data/manual_csv/option-chain-ED-NIFTY-29-Dec-2026.csv" --spot 25465.20 --asof "2026-12-22 15:30"
```

## How the numbers are worked out

**GEX per strike** = spot² x gamma x open interest x lot size x 0.01, in Rs crore. Calls count as
positive, puts as negative. It is the value of index that dealers would need to trade to stay hedged
after a 1% move. NSE reports open interest in contracts, hence the lot size.

**Gamma** is Black-Scholes with a 6.5% rate and calendar time to 15:30 IST on expiry day, measured
from the chain's own timestamp. It has a floor of 5 minutes so that it stays finite at expiry.

**Implied volatility** starts from NSE's figure for each option, or is solved from the last price if NSE has
none. The call's and the put's are then combined into one IV per strike and expiry. If only one side has an
IV, both use it. If neither does, it is interpolated from neighbouring strikes.

A call and a put at the same strike should have the same IV. They differ mostly because the index and the
option prices are slightly out of step: at the close on 23 December 2026, option prices implied a NIFTY level
38 points below the index. That pushes the two IVs apart, each in proportion to its own delta. Weighting each
side by the other side's delta cancels it. This is an even average near spot, and further away it relies on
the out-of-the-money side, whose IV is more reliable.

**Net GEX at a strike** is its call GEX minus its put GEX. **Call wall** is the strike with the largest
positive net GEX at or above spot. **Put wall** is the strike with the largest negative net GEX at or
below spot. They can never be the same strike.

**Max gamma strike** is the strike with the most call and put GEX added together in size, wherever it is.
Close to expiry it is usually next to spot, where calls and puts can nearly cancel in the net figure.

**Zero gamma** (gamma flip): total net GEX is recalculated at index levels from 10% below to 10% above
spot, holding each option's IV and OI fixed. The flip is where it crosses zero, nearest to spot.
"Nearest" and "All expiries" have different flips, because later expiries add gamma of their own. The range shown
is every index level around the flip where net GEX would be in the meter's neutral zone.

**Expected move** is one standard deviation for the rest of the session. The variance that at-the-money options price
in until expiry is spread over the trading sessions left, which avoids distortion from weekends and holidays, and
today's remaining part is taken. It is then scaled by 0.64, because options price in more than the index moves within a
session. After the close it shows the next session's move from its open.

**Why "Nearest" and "All expiries" are often close.** Gamma at spot shrinks as time to expiry grows, and most
open interest is in the nearest expiry. On 23 December 2026 it held about 85% of NIFTY's total gamma, so the
walls matched. Run `python main.py --by-expiry` to see the current split. Each expiry is fetched separately
and uses its own time to expiry and lot size.

**Net GEX can move a lot within a day.** It is a small difference between two large numbers, so modest changes
in spot or open interest can change it by thousands of crore.

**Net GEX meter** shows net GEX divided by total GEX (calls plus puts), which can run from −100% to +100%. The dial
covers −30% to +30%, because every day from 12 August to 23 December 2026 was between −16% and +28%.

The **neutral zone** is as wide as the most that ratio changes when spot and implied volatility make their usual
30-minute move (0.14% in spot, and 0.9% of itself in IV), up or down, alone or together. Inside it, the sign could
change by the next update.

The **percentile** ranks the ratio among days in the last 90 with a similar number of trading sessions to the nearest
expiry. It starts with days within one session and widens until there are at least 20. Each day's value is its last
update, so during market hours a part-day value is ranked against closing ones.

Days before 23 December 2026 come from NSE's end-of-day files, marked `end-of-day file` in the history. Those files have
no implied volatility, so it is solved from last prices. For 22 December's nearest expiry this gives NIFTY +6,990 Cr
against +6,960 from the live chain, and BANKNIFTY +1,423 against +1,417. To fill days the updates missed, run
`python backfill.py`, then commit and push the CSV.

The zones are about hedging, not direction. To change the window, edit `lookback_days` or `similar_days` in
`config.toml` and push, or edit it on GitHub. The site republishes in about a minute.

**Max pain** is the settlement strike that pays option holders the least.

**Limits.** NSE does not publish what dealers hold at each strike. The usual convention assumes they
are long calls and short puts, which may be wrong on a given day. Treat the levels as estimates, not
signals or investment advice.

## Settings and code

`config.toml` holds the rate, backup lot sizes, extra holidays, the meter's lookback, the expected move's
scaling, and the site's refresh and stale times.
Changing `refresh_minutes` only changes the wording on the page. The real times are in
`.github/workflows/update.yml` and `laptop/schedule.ps1`.

| File | Role |
|---|---|
| `update_site.py`, `gex/site_data.py`, `gex/publish.py` | Website data, history, pushing to GitHub |
| `build_site.py` | The meter's reading, `latest.json`, `latest.txt` and the levels in the home page's HTML |
| `gex/intraday.py` | Expected move, neutral zone, zero gamma range, GEX by expiry |
| `gex/meter.py` | The Net GEX Meter: daily history, zones and percentile |
| `backtest/` | The test of the levels: rules, results and code |
| `backfill.py` | Fills gaps in the meter's history from NSE's end-of-day files |
| `gex/participants.py` | Participant-wise open interest |
| `site/` | The web page. `logic.js` has the rules, `app.js` loads and draws the levels, `style.css` lays them out |
| `site/effects.js`, `effects.css`, `effects/` | The 3D scene, start-up, radar, log, cursor and sound. They only listen to `app.js`, so the page still shows every level without them. The FX button switches between full, lite and still |
| `site/vendor/`, `site/fonts/` | Chart.js, Three.js, Orbitron and JetBrains Mono, kept here so the page needs no other website. `tools/three-entry.js` says how the Three.js file is made |
| `gex/nse_client.py`, `gex/csv_source.py`, `gex/loader.py`, `gex/reference.py` | Getting data |
| `gex/chain_store.py`, `gex/archive.py` | Save the option chains, read them back, and share them on their branch |
| `gex/runlog.py`, `gex/alerts.py` | The record of due and missed updates, and the alerts |
| `gex/laptop.py`, `laptop/schedule.ps1` | The laptop's schedule, wake-ups and holidays |
| `gex/blackscholes.py`, `gex/levels.py` | The maths |
| `main.py`, `gex/report.py`, `gex/chart.py`, `gex/loop.py`, `gex/clock.py` | Command-line tool |

NSE's web addresses used here are not an official public API, so NSE can change or block them
without notice.
