"""Step 1: every day's levels, worked out from that day's close alone.

  python backtest/closes.py DATA

DATA/bhav holds NSE's end-of-day files, named YYYY-MM-DD.zip. Writes one file per day to DATA/closes, skipping
days already there. Never opens a price file.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import pandas as pd

LEGS = ["expiry", "strike", "sign", "oi", "lot_size", "years", "iv", "gex"]
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "backtest")]

from backfill import chain_at_close, read_bhavcopy  # noqa: E402
from candidates import activity  # noqa: E402
from gex import intraday  # noqa: E402
from gex.clock import MarketCalendar  # noqa: E402
from gex.config import load_config  # noqa: E402
from gex.levels import analyse  # noqa: E402


def calendar(config, sessions: list[date]) -> MarketCalendar:
    """Actual sessions for the past, and NSE's holiday list after the last one."""
    listed = json.loads((ROOT / "site/data/latest.json").read_text(encoding="utf-8"))["market"]["holidays"]
    gone = {d.date() for d in pd.bdate_range(sessions[0], sessions[-1])} - set(sessions)
    return MarketCalendar(config.market_open, config.market_close, gone | {date.fromisoformat(d) for d in listed})


def one_close(job) -> None:
    path, sessions, out = job
    config, day = load_config(), date.fromisoformat(path.stem)
    cal = calendar(config, sessions)
    options = read_bhavcopy(path.read_bytes())
    rows = []
    for symbol in config.symbols:
        chain, lots = chain_at_close(options, symbol, day, config)
        everything = analyse(chain, lots, config)
        first = chain.expiries[0]
        nearest = analyse(replace(chain, legs=chain.legs[chain.legs["expiry"] == first]), lots, config)
        spot = chain.spot
        move = intraday.expected_move(everything.legs, spot, chain.asof, cal, config.risk_free_rate, config.intraday)
        row = {
            "day": path.stem, "symbol": symbol, "spot": spot, "expiry": first, "iv": move.iv, "em": move.daily,
            "sessions_to_expiry": intraday.sessions_after(chain.asof, first, cal),
            "monthly": intraday.is_monthly(first, chain.expiries),
            "split": intraday.split_by_expiry(everything.legs),
        }  # fmt: skip
        for name, result in (("nearest", nearest), ("all", everything)):
            row[name] = {
                "net": result.strikes["net_gex"],
                "call_wall": result.levels.call_wall, "put_wall": result.levels.put_wall,
                "flip": result.levels.flip,
                "activity": activity(result.legs, spot),
                "legs": result.legs.loc[result.legs["oi"] > 0, LEGS] if name == "all" else None,
            }  # fmt: skip
        rows.append(row)
    pd.to_pickle(rows, out)


def read_closes(folder: Path) -> pd.DataFrame:
    return pd.DataFrame([row for path in sorted(folder.glob("*.pkl")) for row in pd.read_pickle(path)])


if __name__ == "__main__":
    data = Path(sys.argv[1])
    files = sorted((data / "bhav").glob("*.zip"))
    sessions = [date.fromisoformat(f.stem) for f in files]
    (data / "closes").mkdir(exist_ok=True)
    jobs = [(f, sessions, data / "closes" / f"{f.stem}.pkl") for f in files]
    with Pool(3) as pool:
        pool.map(one_close, [job for job in jobs if not job[2].exists()], chunksize=4)
    print(len(list((data / "closes").glob("*.pkl"))), "of", len(files), "days ready")
