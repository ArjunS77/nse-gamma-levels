"""Step 4: the expected move, compared with versions that use realised volatility, time of day, gaps and expiry.

  python backtest/older/moves.py DATA development
  python backtest/older/moves.py DATA final

Follows PLAN_OLDER.md. Every band is symmetric around the index and uses the IV of the previous close.
"""

from __future__ import annotations

import sys
from datetime import date, datetime, time
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

from gex.clock import IST, years_to_expiry  # noqa: E402
from gex.config import load_config  # noqa: E402
from gex.intraday import LAST_HOUR  # noqa: E402
from ranges import blocks  # noqa: E402
from sessions import MINUTES, SYMBOLS, Sessions  # noqa: E402

TIMES = {"gap": None, "09:15": 0, "11:00": 105, "13:00": 225, "14:30": 315}  # minutes after the open
LEVELS = (0.50, 0.68, 0.90)
FOLDS = 10
CANDIDATES = {
    "Current": None,
    "Current, refitted": ("one",),
    "A blend": ("one", "log_iv", "log_rv5", "log_rv20"),
    "B time of day": ("one", "at 11:00", "at 13:00", "at 14:30"),
    "C gaps and expiry": ("one", "is_gap", "opening_gap", "expiry_session", "expiry_gap"),
    "D all": ("one", "log_iv", "log_rv5", "log_rv20", "at 11:00", "at 13:00", "at 14:30", "is_gap", "opening_gap",
              "expiry_session", "expiry_gap"),
}  # fmt: skip
OWN_GAP_BAND = ("C gaps and expiry", "D all")


def site_band(row, minutes: int | None, length: int, config) -> tuple[float, float]:
    """The live formula at a time of day, in % of the index: its 68% half-width, and its daily move."""
    settings = config.intraday
    start = datetime.combine(date.fromisoformat(row.day), config.market_open, IST)
    if minutes is None:
        moment, today, ahead = datetime.combine(date.fromisoformat(row.close_day), config.market_close, IST), 0.0, 0
    else:
        moment = start + pd.Timedelta(minutes=minutes)
        shape = settings.move_shape
        today, ahead = float(np.interp(minutes / length, np.linspace(0, 1, len(shape)), shape)), 1
    ends = datetime.combine(row.expiry, time(15, 30), IST)
    late = (ends - moment).total_seconds() <= LAST_HOUR
    iv, expiry, sessions = (row.next_iv, row.next_expiry, row.to_next) if late else (row.iv, row.expiry, row.to_expiry)
    if not np.isfinite(iv):
        return np.nan, np.nan
    days = settings.session_share * today + sessions - ahead
    daily = 100 * iv * np.sqrt(years_to_expiry(expiry, moment, config.min_minutes_to_expiry) / days)
    part = np.sqrt((1 - settings.session_share) / settings.session_share) if minutes is None else np.sqrt(today)
    return settings.move_scale * daily * part, daily


def realised(bars: dict[str, np.ndarray]) -> pd.DataFrame:
    """Realised volatility of the last 5 and 20 sessions before each day, in % a day, from 5-minute moves and gaps."""
    days, variance, last = sorted(bars), [], np.nan
    for day in days:
        opens, _, _, close = bars[day]
        path = np.log(np.concatenate([[last, opens[0]], close[4::5]]))
        variance.append(np.nansum(np.diff(path) ** 2) * 1e4)
        last = close[-1]
    known = pd.Series(variance, index=days).shift(1)
    return pd.DataFrame({f"log_rv{n}": 0.5 * np.log(known.rolling(n).mean()) for n in (5, 20)})


def table_of(data: Sessions) -> pd.DataFrame:
    """One row per index, session and time: the move that followed, the live band, and what else was known."""
    config, out = load_config(), []
    for symbol in SYMBOLS:
        past = realised(data.bars[symbol])
        for i, row in enumerate(data.rows[symbol].itertuples()):
            opens, _, _, close = data.bars[symbol][row.day]
            length = min(len(close), MINUTES)
            gap = 100 * np.log(opens[0] / row.spot)
            for name, minutes in TIMES.items():
                band, daily = site_band(row, minutes, length, config)
                now = row.spot if minutes is None else opens[min(minutes, length - 1)]
                then = opens[0] if minutes is None else close[-1]
                in_session = float(minutes is not None)
                out.append({
                    "session": i, "symbol": symbol, "time": name, "move": 100 * (then / now - 1), "band": band,
                    "one": 1.0, "log_iv": np.log(100 * row.em / row.spot), **past.loc[row.day].to_dict(),
                    **{f"at {t}": float(name == t) for t in ("11:00", "13:00", "14:30")},
                    "is_gap": 1 - in_session, "opening_gap": in_session * np.log1p(abs(gap) / (100 * row.em / row.spot)),
                    "expiry_session": in_session * (row.to_expiry == 1), "expiry_gap": (1 - in_session) * (row.to_expiry == 1),
                    "expiry_day": row.to_expiry == 1,
                })  # fmt: skip
    table = pd.DataFrame(out)
    whole = table.groupby("session")[["band", "log_rv20", "log_iv"]].transform(lambda c: c.notna().all()).all(axis=1)
    return table[whole].reset_index(drop=True)


def offset(table: pd.DataFrame, name: str) -> np.ndarray:
    """What the fitted part is added to. With IV as a free weight, only the shape over the day is kept."""
    log_band = np.log(table["band"].to_numpy())
    return log_band - table["log_iv"].to_numpy() if "log_iv" in (CANDIDATES[name] or ()) else log_band


def learn(table: pd.DataFrame, name: str) -> dict:
    """Fit log width by the average size of moves, then take the widths that held 50%, 68% and 90% of them."""
    normal = [NormalDist().inv_cdf((1 + level) / 2) for level in LEVELS]
    if CANDIDATES[name] is None:
        return {"name": name, "beta": np.zeros(0), "widths": {False: np.array(normal) / normal[1]}}
    x, base, size = table[list(CANDIDATES[name])].to_numpy(float), offset(table, name), table["move"].abs().to_numpy()
    beta = np.zeros(x.shape[1])
    for _ in range(60):  # Newton on sum(|move| / width + log width), which has a single minimum
        ratio = size * np.exp(-(base + x @ beta))
        step = np.linalg.solve(x.T @ (x * ratio[:, None]), x.T @ (ratio - 1))
        beta += np.clip(step, -1, 1)
        if np.abs(step).max() < 1e-9:
            break
    standard = size * np.exp(-(base + x @ beta))
    apart = table["is_gap"].to_numpy(bool)
    groups = {True: apart, False: ~apart} if name in OWN_GAP_BAND else {False: np.ones(len(size), bool)}
    return {"name": name, "beta": beta, "widths": {k: np.quantile(standard[use], LEVELS) for k, use in groups.items()}}


def half_widths(table: pd.DataFrame, model: dict) -> np.ndarray:
    name = model["name"]
    log_width = offset(table, name)
    if CANDIDATES[name]:
        log_width = log_width + table[list(CANDIDATES[name])].to_numpy(float) @ model["beta"]
    widths = np.tile(model["widths"][False], (len(table), 1))
    if True in model["widths"]:
        widths[table["is_gap"].to_numpy(bool)] = model["widths"][True]
    return np.exp(log_width)[:, None] * widths


def interval_score(size: np.ndarray, half: np.ndarray) -> np.ndarray:
    """Per row, averaged over the levels: the width, plus 2 / (1 - level) for each unit a move goes beyond it."""
    beyond = np.maximum(size[:, None] - half, 0)
    return (2 * half + 2 / (1 - np.array(LEVELS)) * beyond).mean(axis=1)


def results(table: pd.DataFrame, half: dict[str, np.ndarray]) -> pd.DataFrame:
    size, rows = table["move"].abs().to_numpy(), {}
    for name, widths in half.items():
        inside = size[:, None] <= widths
        needed = [np.quantile(size / widths[:, k], level) for k, level in enumerate(LEVELS)]
        rows[name] = {
            "score": interval_score(size, widths).mean(),
            **{f"in{100 * level:.0f}": 100 * inside[:, k].mean() for k, level in enumerate(LEVELS)},
            **{f"width{100 * level:.0f}": 2 * widths[:, k].mean() for k, level in enumerate(LEVELS)},
            **{f"right width{100 * level:.0f}": 2 * widths[:, k].mean() * needed[k] for k, level in enumerate(LEVELS)},
            "off target": 100 * np.mean([abs(inside[:, k].mean() - level) for k, level in enumerate(LEVELS)]),
        }  # fmt: skip
    return pd.DataFrame(rows).T


def difference(table: pd.DataFrame, half: dict, name: str, other: str) -> tuple[float, float, float]:
    """The score of one band minus another's, with a 95% interval from runs of sessions."""
    size = table["move"].abs().to_numpy()
    gap = pd.Series(interval_score(size, half[name]) - interval_score(size, half[other])).groupby(table["session"].to_numpy()).mean().to_numpy()
    drawn = gap[blocks(len(gap))].mean(axis=1)
    return float(gap.mean()), *(float(v) for v in np.quantile(drawn, [0.025, 0.975]))


def main() -> None:
    folder, period = Path(sys.argv[1]), sys.argv[2]
    data = Sessions(folder)
    table = table_of(data)
    cut = data.period("development").stop
    old, new = (table[use].reset_index(drop=True) for use in (table["session"] < cut, table["session"] >= cut))
    pd.options.display.width = 250
    if period == "development":
        fold = pd.Series(old["session"].rank(method="dense").to_numpy() - 1)
        fold = (fold * FOLDS // (fold.max() + 1)).to_numpy()
        half = {name: np.zeros((len(old), len(LEVELS))) for name in CANDIDATES}
        for k in range(FOLDS):
            for name in CANDIDATES:
                half[name][fold == k] = half_widths(old[fold == k], learn(old[fold != k], name))
        now, best = old, None
    else:
        half = {name: half_widths(new, learn(old, name)) for name in CANDIDATES}
        now, best = new, pd.read_pickle(folder / "moves_best.pkl")
    print(f"{period}: {now['session'].nunique()} sessions, {len(now)} forecasts, in % of the index")
    print(results(now, half).round(3).to_string())
    if best is None:
        best = min(list(CANDIDATES)[2:], key=lambda name: results(now, {name: half[name]})["score"].iloc[0])
        pd.to_pickle(best, folder / "moves_best.pkl")
        print("Fitted on all development sessions:")
        for name in list(CANDIDATES)[1:]:
            model = learn(old, name)
            print(f"  {name}:", dict(zip(CANDIDATES[name], model["beta"].round(3).tolist())), {k: v.round(2).tolist() for k, v in model["widths"].items()})
    print("Carried forward:", best)
    for name in list(CANDIDATES)[2:]:
        for other in list(CANDIDATES)[:2]:
            value, low, high = difference(now, half, name, other)
            print(f"  {name:18} minus {other:18} {value:+.4f} [{low:+.4f}, {high:+.4f}]")
    shown = ["Current", "Current, refitted", best]
    for label, use in {**{t: now["time"] == t for t in TIMES}, "expiry days": now["expiry_day"], "other days": ~now["expiry_day"],
                       **{s: now["symbol"] == s for s in SYMBOLS}}.items():  # fmt: skip
        some = results(now[use], {name: half[name][use.to_numpy()] for name in shown})
        print(f"\n{label} ({int(use.sum())})\n", some.round(3).to_string())


if __name__ == "__main__":
    main()
