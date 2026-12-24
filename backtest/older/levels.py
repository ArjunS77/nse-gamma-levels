"""Step 1: each close's walls, net GEX and expected daily move, from that day's option file alone.

  python backtest/older/levels.py DATA

DATA/bhav has one pickle per trading day, from fetch.py. Writes DATA/levels.pkl. Reads no intraday prices.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from gex import blackscholes as bs  # noqa: E402
from gex import intraday  # noqa: E402
from gex.chain import LEG_COLUMNS  # noqa: E402
from gex.clock import IST, MarketCalendar, expiry_datetime, years_to_expiry  # noqa: E402
from gex.config import load_config  # noqa: E402
from gex.levels import fill_iv, leg_gex, ranked_walls  # noqa: E402

RANKS = 7
OLD_NAMES = {
    "SYMBOL": "symbol", "EXPIRY_DT": "expiry", "STRIKE_PR": "strike", "OPTION_TYP": "side", "CLOSE": "ltp",
    "OPEN_INT": "oi", "CHG_IN_OI": "chg_oi", "CONTRACTS": "volume",
}  # fmt: skip
NEW_NAMES = {
    "TckrSymb": "symbol", "XpryDt": "expiry", "StrkPric": "strike", "OptnTp": "side", "LastPric": "ltp",
    "OpnIntrst": "oi", "ChngInOpnIntrst": "chg_oi", "TtlTradgVol": "volume",
}  # fmt: skip


def read_day(path: Path, closing_price: bool = False) -> tuple[pd.DataFrame, dict[str, float]]:
    """Options in one shape, with open interest in units, and the index prices if the file has them."""
    raw = pd.read_pickle(path)
    new = "TckrSymb" in raw
    names = dict(NEW_NAMES if new else OLD_NAMES)
    if new and closing_price:
        names = {"ClsPric": "ltp"} | {k: v for k, v in names.items() if v != "ltp"}
    table = raw.rename(columns=names)[list(names.values())].copy()
    for column in ("symbol", "side"):
        table[column] = table[column].str.strip()
    table["expiry"] = pd.to_datetime(table["expiry"], format="%Y-%m-%d" if new else "%d-%b-%Y").dt.date
    table["ltp"] = table["ltp"].astype(float).where(table["volume"] > 0, 0.0)  # an untraded price is out of date
    table["nse_iv"] = 0.0
    for column in ("strike", "oi", "chg_oi", "volume"):
        table[column] = table[column].astype(float)
    spots = raw.groupby("TckrSymb")["UndrlygPric"].first().astype(float).to_dict() if new else {}
    return table, spots


def one_close(job) -> list[dict]:
    path, days, daily, closing_price = job
    config, day = load_config(), date.fromisoformat(path.stem)
    listed = json.loads((ROOT / "site/data/latest.json").read_text(encoding="utf-8"))["market"]["holidays"]
    gone = {d.date() for d in pd.bdate_range(days[0], days[-1])} - set(days) | {date.fromisoformat(d) for d in listed}
    calendar, asof = MarketCalendar(config.market_open, config.market_close, gone), datetime.combine(day, config.market_close, IST)
    table, spots = read_day(path, closing_price)
    live = table["expiry"].map(lambda expiry: expiry_datetime(expiry) > asof)
    rows = []
    for symbol in ("NIFTY", "BANKNIFTY"):
        spot = spots.get(symbol) or daily[symbol].get(path.stem)
        legs = table[(table["symbol"] == symbol) & live]
        if spot is None or legs.empty:
            continue
        legs = legs[LEG_COLUMNS].reset_index(drop=True)
        legs["sign"], legs["lot_size"] = np.where(legs["side"] == "CE", 1.0, -1.0), 1.0
        legs["years"] = legs["expiry"].map(lambda e: years_to_expiry(e, asof, config.min_minutes_to_expiry))
        legs = legs[(legs["oi"] > 0) | (legs["ltp"] > 0)].reset_index(drop=True)
        fill_iv(legs, spot, config.risk_free_rate)
        legs["gamma"] = bs.gamma(spot, legs["strike"], legs["years"], config.risk_free_rate, legs["iv"]).fillna(0.0)
        legs["gex"] = leg_gex(legs, spot, legs["gamma"])
        first = min(legs["expiry"])
        near = legs[legs["expiry"] == first]
        move = intraday.expected_move(legs, spot, asof, calendar, config.risk_free_rate, config.intraday)
        later = sorted(set(legs["expiry"]) - {first})[:1]  # the live band moves to it in an expiry's last hour
        next_iv = intraday.atm_iv(legs, spot, later[0], config.risk_free_rate) if later else np.nan
        walls = ranked_walls(near.groupby("strike")["gex"].sum(), spot, RANKS)
        rows.append({
            "day": path.stem, "symbol": symbol, "spot": spot, "em": move.daily if move else np.nan,
            "iv": move.iv if move else np.nan, "expiry": first, "to_expiry": intraday.sessions_after(asof, first, calendar),
            "next_iv": next_iv, "next_expiry": later[0] if later else None,
            "to_next": intraday.sessions_after(asof, later[0], calendar) if later else np.nan,
            "ratio_near": intraday.balance(near["gex"])["ratio"], "ratio_all": intraday.balance(legs["gex"])["ratio"],
            **{side: [strike for strike, _ in walls[side]] + [np.nan] * (RANKS - len(walls[side])) for side in walls},
        })  # fmt: skip
    return rows


def every_close(data: Path, closing_price: bool = False, workers: int = 5, pick=slice(None)) -> pd.DataFrame:
    files = sorted((data / "bhav").glob("*.pkl"))
    days = [date.fromisoformat(f.stem) for f in files]
    daily = {s: pd.read_pickle(data / "prices" / f"daily_{s}.pkl").to_dict() for s in ("NIFTY", "BANKNIFTY")}
    with Pool(workers) as pool:
        found = pool.map(one_close, [(f, days, daily, closing_price) for f in files[pick]], chunksize=8)
    return pd.DataFrame([row for rows in found for row in rows])


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    table = every_close(folder)
    table.to_pickle(folder / "levels.pkl")
    print(table["day"].nunique(), "closes", table["day"].min(), "to", table["day"].max())
    print(table.groupby("symbol")[["em"]].agg(["size", "count"]))
