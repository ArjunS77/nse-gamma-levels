"""Step 2: what happens after price touches each rank of wall, against random levels the same distance away.

  python backtest/older/walls.py DATA development check-method   score random sets as if they were walls
  python backtest/older/walls.py DATA development                the first two thirds
  python backtest/older/walls.py DATA final                      the last third, once

Follows PLAN_OLDER.md. Every session's prices are scored against every session's set of walls. The diagonal of that
table is the real walls, and the rest are the random sets.
"""

from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sessions import SIDES, SYMBOLS, Sessions  # noqa: E402

ROOM = 0.25  # EM beyond or back that settles a touch
RANKS = 7
STRIKES = {"NIFTY": 50, "BANKNIFTY": 100}
ROUND = {"NIFTY": 100, "BANKNIFTY": 500}
ENOUGH = 10  # random touches needed before the expiry-day match is used
DRAWS = 4000
FIELDS = ("in_play", "touched", "broke", "settled", "beyond", "furthest")
GROUPS = {"expiry day": (1, 1), "1 day before": (2, 2), "2 to 4 before": (3, 5), "5 or more before": (6, 999)}


def score(prices: np.ndarray, levels: np.ndarray) -> np.ndarray:
    """One row per level and one column per FIELDS. Prices and levels are in EM from the previous close, up is beyond."""
    opens, high, low, close = prices
    top = np.maximum.accumulate(high)
    end = len(high)
    touch = np.searchsorted(top, levels, side="left")
    broke = np.searchsorted(top, levels + ROOM, side="left")
    in_play = levels > opens[0]  # False for NaN
    touched = in_play & (touch < end)
    out = np.zeros((len(levels), len(FIELDS)), dtype=np.float32)
    out[:, 0], out[:, 1] = in_play, touched
    hit = np.flatnonzero(touched)
    if len(hit):
        back = low[None, :] <= (levels[hit] - ROOM)[:, None]
        back &= np.arange(end)[None, :] > touch[hit][:, None]  # the order within the touching minute is unknown
        held = np.where(back.any(axis=1), back.argmax(axis=1), end)
        went = broke[hit]
        settled = np.minimum(held, went) < end
        out[hit, 2] = settled * ((went < held) + 0.5 * (went == held))
        out[hit, 3] = settled
        out[hit, 4] = close[-1] - levels[hit]
        out[hit, 5] = top[-1] - levels[hit]
    return out


def distances(rows: pd.DataFrame, side: str) -> np.ndarray:
    """Every session's seven walls on one side, in EM from its previous close. NaN where there are fewer."""
    sign = 1 if side == "call" else -1
    return sign * (np.array(rows[side].tolist(), dtype=float) - rows["spot"].to_numpy()[:, None]) / rows["em"].to_numpy()[:, None]


def one_table(job) -> np.ndarray:
    """[price session, wall session, rank, field] for one index and side. `step` moves random levels to strikes."""
    rows, bars, side, step = job
    sign, away = 1 if side == "call" else -1, distances(rows, side)
    n, table = len(rows), np.zeros((len(rows), len(rows), RANKS, len(FIELDS)), dtype=np.float32)
    for j, row in enumerate(rows.itertuples()):
        prices = sign * (bars[j] - row.spot) / row.em
        if side == "put":
            prices = prices[[0, 2, 1, 3]]
        levels = away.copy()
        if step:
            levels = sign * (np.round((row.spot + sign * away * row.em) / step) * step - row.spot) / row.em
            levels[j] = away[j]
        table[j] = score(prices, levels.ravel()).reshape(n, RANKS, len(FIELDS))
    return table


def every_table(data: Sessions, period: str, steps: dict[str, int] | None) -> dict:
    part, jobs = data.period(period), {}
    for symbol in SYMBOLS:
        rows = data.rows[symbol].iloc[part].reset_index(drop=True)
        bars = [data.bars[symbol][day] for day in rows["day"]]
        for side in SIDES:
            jobs[symbol, side] = (rows, bars, side, steps[symbol] if steps else 0)
    with ProcessPoolExecutor(4) as pool:
        return dict(zip(jobs, pool.map(one_table, jobs.values())))


class Totals:
    """Each session's set of walls summed over every session's prices, by expiry day or not, and over all."""

    def __init__(self, tables: dict, expiry_day: dict[str, np.ndarray]):
        self.tables, self.expiry_day, self.sums = tables, expiry_day, {}
        self.n = len(next(iter(expiry_day.values())))
        self.own = np.arange(self.n)
        for (symbol, side), table in tables.items():
            for kind in (True, False, None):
                use = np.ones(self.n, bool) if kind is None else expiry_day[symbol] == kind
                real = table[self.own, self.own] * use[:, None, None]  # a wall is never its own random level
                self.sums[symbol, side, kind] = table[use].sum(axis=0, dtype=np.float64) - real


def gaps(totals: Totals, source: np.ndarray | None = None) -> dict:
    """Per session: summed gaps to random levels at the same distance, and their counts.

    `source[i]` is the session whose walls session i is scored with: itself for the real walls.
    """
    n = totals.n
    real = source is None
    source = totals.own if real else source
    names = ("broke", "settled", "broke_gap", "in_play", "touched", "beyond", "beyond_gap", "furthest", "furthest_gap",
             "random_touched", "matched")  # fmt: skip
    out = {name: np.zeros((n, RANKS)) for name in names}
    for (symbol, side), table in totals.tables.items():
        mine = table[totals.own, source].astype(np.float64)  # [session, rank, field]
        kind = totals.expiry_day[symbol][:, None, None]
        same = np.where(kind, totals.sums[symbol, side, True][source], totals.sums[symbol, side, False][source])
        every = totals.sums[symbol, side, None][source]
        if not real:  # what is being scored is not part of its own yardstick
            same, every = same - mine, every - mine
        base = np.where(same[:, :, 1:2] >= ENOUGH, same, every)
        with np.errstate(invalid="ignore", divide="ignore"):
            random_break = np.nan_to_num(base[:, :, 2] / base[:, :, 3])
            random_beyond, random_furthest = (np.nan_to_num(base[:, :, k] / base[:, :, 1]) for k in (4, 5))
            random_touch = np.nan_to_num(base[:, :, 1] / base[:, :, 0])
        mine = mine * (base[:, :, 1:2] >= ENOUGH)
        play, touched, broke, settled, beyond, furthest = np.moveaxis(mine, 2, 0)
        out["in_play"] += play
        out["random_touched"] += play * random_touch
        out["touched"] += touched
        out["matched"] += touched * (same[:, :, 1] >= ENOUGH)
        out["broke"] += broke
        out["settled"] += settled
        out["broke_gap"] += broke - settled * random_break
        out["beyond"] += beyond
        out["beyond_gap"] += beyond - touched * random_beyond
        out["furthest"] += furthest
        out["furthest_gap"] += furthest - touched * random_furthest
    return out


STATISTICS = {"C": ("beyond_gap", "touched"), "B": ("broke_gap", "settled")}


def resampled(top: np.ndarray, bottom: np.ndarray, picks: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore", divide="ignore"):
        return top[picks].sum(axis=1) / bottom[picks].sum(axis=1)


def summary(value, drawn) -> dict:
    error = np.nanstd(drawn, axis=0)
    p = np.array([2 * NormalDist().cdf(-abs(z)) for z in np.atleast_1d(value / error)])
    low, high = np.nanquantile(drawn, [0.025, 0.975], axis=0)
    return {"value": np.atleast_1d(value), "low": np.atleast_1d(low), "high": np.atleast_1d(high), "p": p}


def picks(n: int, seed: int = 1, draws: int = DRAWS) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, n, (draws, n))


def test(found: dict, chosen: np.ndarray) -> dict:
    """Each rank's gap with its interval and p-value, for continuation (C) and breaks (B)."""
    return {
        name: summary(found[top].sum(axis=0) / found[bottom].sum(axis=0), resampled(found[top], found[bottom], chosen))
        for name, (top, bottom) in STATISTICS.items()
    }


def expiry_contrast(found: dict[bool, dict], chosen: np.ndarray) -> dict:
    """The main wall's gap on expiry days (`found[True]`) minus its gap on other days."""
    out = {}
    for name, (top, bottom) in STATISTICS.items():
        parts = [(found[kind][top][:, 0], found[kind][bottom][:, 0]) for kind in (True, False)]
        value = parts[0][0].sum() / parts[0][1].sum() - parts[1][0].sum() / parts[1][1].sum()
        out[name] = summary(value, resampled(*parts[0], chosen) - resampled(*parts[1], chosen))
    return out


def only(tables: dict, data: Sessions, period: str, keep) -> dict:
    """The tables with every session whose walls fail `keep(sessions to expiry)` left out as a wall."""
    out = {}
    for (symbol, side), table in tables.items():
        days = data.rows[symbol]["to_expiry"].iloc[data.period(period)].to_numpy()
        copy = table.copy()
        lost = np.flatnonzero(~keep(days))
        copy[lost, lost] = 0
        out[symbol, side] = copy
    return out


def shuffles(kind: np.ndarray, count: int, seed: int = 5):
    """Walls dealt out to other sessions of the same kind: expiry days to expiry days, and the rest to the rest."""
    rng = np.random.default_rng(seed)
    for _ in range(count):
        source = np.arange(len(kind))
        for value in (True, False):
            order = rng.permutation(np.flatnonzero(kind == value))
            source[order] = np.roll(order, 1)
        yield source


def shuffled_p(totals: Totals, found: dict, count: int = 400) -> dict:
    """Second look: how far each rank's gap lies from the gaps of shuffled sets, as a two-sided p-value."""
    drawn = {name: [] for name in STATISTICS}
    for source in shuffles(totals.expiry_day["NIFTY"], count):
        some = gaps(totals, source)
        for name, (top, bottom) in STATISTICS.items():
            drawn[name].append(some[top].sum(axis=0) / some[bottom].sum(axis=0))
    out = {}
    for name, (top, bottom) in STATISTICS.items():
        z = (found[top].sum(axis=0) / found[bottom].sum(axis=0) - np.mean(drawn[name], axis=0)) / np.std(drawn[name], axis=0)
        out[name] = np.array([2 * NormalDist().cdf(-abs(v)) for v in z])
    return out


def show(found: dict, results: dict) -> pd.DataFrame:
    s = {k: v.sum(axis=0) for k, v in found.items()}
    rows = []
    for r in range(RANKS):
        b, c = (results[k] for k in "BC")
        rows.append({
            "wall": f"{r} main" if r == 0 else str(r), "in play": int(s["in_play"][r]), "touched": int(s["touched"][r]),
            "touch%": 100 * s["touched"][r] / s["in_play"][r], "random%": 100 * s["random_touched"][r] / s["in_play"][r],
            "settled": int(s["settled"][r]), "break%": 100 * s["broke"][r] / s["settled"][r],
            "B gap": 100 * b["value"][r], "B low": 100 * b["low"][r], "B high": 100 * b["high"][r], "B p": b["p"][r],
            "beyond": s["beyond"][r] / s["touched"][r],
            "C gap": c["value"][r], "C low": c["low"][r], "C high": c["high"][r], "C p": c["p"][r],
            "furthest gap": s["furthest_gap"][r] / s["touched"][r],
        })  # fmt: skip
    return pd.DataFrame(rows).set_index("wall")


def main() -> None:
    data, period = Sessions(Path(sys.argv[1])), sys.argv[2]
    part = data.period(period)
    n = len(data.days[part])
    print(f"{period}: {n} sessions, {data.days[part][0]} to {data.days[part][-1]}")
    expiry_day = {s: (data.rows[s]["to_expiry"].iloc[part] == 1).to_numpy() for s in SYMBOLS}
    tables, chosen = every_table(data, period, STRIKES), picks(n)
    totals = Totals(tables, expiry_day)
    if "check-method" in sys.argv:
        false_alarms, fewer = [], picks(n, 2, 600)
        for source in shuffles(expiry_day["NIFTY"], 200):
            result = test(gaps(totals, source), fewer)
            false_alarms.append(np.concatenate([result["C"]["p"], result["B"]["p"]]))
        rate = (np.array(false_alarms) < 0.05).mean(axis=0)
        print("Random sets scored as walls, share with p < 0.05:", rate.mean().round(3))
        print("  C0-C6", rate[:RANKS].round(3), " B0-B6", rate[RANKS:].round(3))
        return
    pd.options.display.width = 250
    found = gaps(totals)
    results = test(found, chosen)
    print(show(found, results).round(3).to_string())
    for name, p in shuffled_p(totals, found).items():
        print(f"second look, {name}0-{name}6 against 400 shuffled sets, p:", p.round(3))
    print("matched on expiry day:", (found["matched"].sum() / found["touched"].sum()).round(3))
    both = {kind: gaps(Totals(only(tables, data, period, lambda d, k=kind: (d == 1) == k), expiry_day)) for kind in (True, False)}
    contrast = expiry_contrast(both, chosen)
    for name, test_name in (("D1", "C"), ("D2", "B")):
        r = contrast[test_name]
        print(f"{name}: expiry days minus others, main wall {test_name}: {r['value'][0]:+.3f} [{r['low'][0]:+.3f}, {r['high'][0]:+.3f}] p {r['p'][0]:.3f}")
    print("\nBy sessions to expiry, main wall:")
    for label, (low, high) in GROUPS.items():
        part_found = gaps(Totals(only(tables, data, period, lambda d, a=low, b=high: (d >= a) & (d <= b)), expiry_day))
        if part_found["touched"][:, 0].any():
            print(f"  {label:17}", show(part_found, test(part_found, chosen)).iloc[0].round(3).to_dict())
    print("\nSecond looks, main wall:")
    for symbol in SYMBOLS:
        alone = gaps(Totals({k: t for k, t in tables.items() if k[0] == symbol}, expiry_day))
        print(f"  {symbol:17}", show(alone, test(alone, chosen)).iloc[0].round(3).to_dict())
    for side in SIDES:
        alone = gaps(Totals({k: t for k, t in tables.items() if k[1] == side}, expiry_day))
        print(f"  {side:17}", show(alone, test(alone, chosen)).iloc[0].round(3).to_dict())
    for label, steps in (("not on strikes", None), ("round numbers", ROUND)):
        other = gaps(Totals(every_table(data, period, steps), expiry_day))
        print(f"  {label:17}", show(other, test(other, chosen)).iloc[0].round(3).to_dict())
    p = {f"{k}{r}": (results[k]["value"][r], results[k]["p"][r]) for k in "CB" for r in range(RANKS)}
    p |= {"D1": (contrast["C"]["value"][0], contrast["C"]["p"][0]), "D2": (contrast["B"]["value"][0], contrast["B"]["p"][0])}
    pd.to_pickle(p, Path(sys.argv[1]) / f"walls_{period}.pkl")


if __name__ == "__main__":
    main()
