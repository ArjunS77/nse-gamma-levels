"""Step 3: the expected move, and whether net GEX predicts the next session's range, following PLAN.md.

  python backtest/ranges.py DATA tune     choose the settings on the first 60 sessions
  python backtest/ranges.py DATA check    apply them to the last 30
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from score import DRAWS, SYMBOLS, TUNED, Data

TIMES = {"09:15": 0, "11:00": 105, "13:00": 225, "14:30": 315}  # minutes after the open
INSIDE = 0.6827  # one standard deviation
MEASURES = ("sign, nearest", "ratio, nearest", "sign, all", "ratio, all")


def table(data: Data, folder: Path, period: str) -> pd.DataFrame:
    rows = []
    for symbol in SYMBOLS:
        older = pd.read_pickle(folder / f"work/daily_{symbol}.pkl")  # for the 20 days before the option files start
        daily = pd.concat([older[older.index < data.days[0]], data.closes[symbol]["spot"]]).astype(float)
        for close, session in data.pairs(period):
            row, bars = data.closes[symbol].loc[close], data.bars[symbol][session]
            past = np.log(daily[daily.index <= close]).tail(21)
            entry = {
                "symbol": symbol, "session": session, "spot": row["spot"], "em": row["em"], "bars": bars,
                "realised": row["spot"] * np.std(np.diff(past), ddof=1),
                "range": np.log((bars[1].max() - bars[2].min()) / row["spot"]),
                "log_iv": np.log(row["em"] / row["spot"]), "sessions_to_expiry": row["sessions_to_expiry"],
            }  # fmt: skip
            for view in ("nearest", "all"):
                entry |= {f"sign, {view}": float(row["split"][view]["net"] > 0), f"ratio, {view}": row["split"][view]["ratio"],
                          f"net, {view}": row["split"][view]["net"]}  # fmt: skip
            rows.append(entry)
    return pd.DataFrame(rows)


# ---- Expected move ----


def profile(rows: pd.DataFrame) -> list[float]:
    """The share of a session's variance still to come at each of 26 evenly spaced points."""
    parts = np.array([[np.sum(np.diff(np.log(part)) ** 2) for part in np.array_split(b[3], 25)] for b in rows["bars"]])
    left = 1 - np.concatenate([[0], np.cumsum(parts.sum(axis=0) / parts.sum())])
    return [round(float(x), 4) for x in left]


def moves(rows: pd.DataFrame, shape: list[float] | None) -> pd.DataFrame:
    out = []
    for r in rows.itertuples():
        path = r.bars[3]
        for name, minute in TIMES.items():
            gone = minute / len(path)
            left = 1 - gone if shape is None else float(np.interp(gone, np.linspace(0, 1, len(shape)), shape))
            start = r.bars[0][minute]
            out.append((r.session, name, 100 * abs(path[-1] - start) / start, 100 * r.em / r.spot * left**0.5, 100 * r.realised / r.spot * left**0.5))
    return pd.DataFrame(out, columns=["session", "time", "move", "iv", "realised"])


def scale(m: pd.DataFrame, source: str) -> float:
    return float(np.quantile(m["move"] / m[source], INSIDE))


def interval_score(move, width):
    return 2 * width + 2 / (1 - INSIDE) * np.maximum(move - width, 0)


# ---- Range ----


def design(rows: pd.DataFrame, extra: str | None) -> np.ndarray:
    columns = [(rows["symbol"] == s).astype(float) for s in SYMBOLS] + [rows["log_iv"]]
    return np.column_stack(columns + ([rows[extra]] if extra else []))


def fit(rows, extra):
    return np.linalg.lstsq(design(rows, extra), rows["range"], rcond=None)[0]


def errors(train, test, extra):
    return (test["range"] - design(test, extra) @ fit(train, extra)).to_numpy()


def cross_validated(rows, extra, folds=10) -> float:
    blocks = np.array_split(sorted(rows["session"].unique()), folds)
    return float(np.mean(np.concatenate([errors(rows[~rows["session"].isin(b)], rows[rows["session"].isin(b)], extra) ** 2 for b in blocks])))


def resampled(rows: pd.DataFrame, statistic, draws: int = 1000) -> np.ndarray:
    """90% interval of a statistic, resampling whole sessions."""
    groups = [g for _, g in rows.drop(columns="bars", errors="ignore").groupby("session")]
    rng = np.random.default_rng(3)
    values = [statistic(pd.concat([groups[i] for i in rng.integers(0, len(groups), len(groups))])) for _ in range(draws)]
    return np.nanquantile(values, [0.05, 0.95])


def describe(rows: pd.DataFrame, label: str) -> None:
    ratio = np.exp(rows["range"] - rows["log_iv"])
    for view in ("nearest", "all"):
        up = rows[f"sign, {view}"] > 0
        print(f"  {label}, {view}: average range / expected daily move {ratio[up].mean():.2f} on {up.sum()} positive, {ratio[~up].mean():.2f} on {(~up).sum()} negative index-days")


def main() -> None:
    folder, mode = Path(sys.argv[1]), sys.argv[2]
    data = Data(folder)
    first = table(data, folder, "first")
    if mode == "tune":
        tuned = json.loads(TUNED.read_text())
        shape, options = profile(first), {}
        for name, s in (("even", None), ("measured", shape)):
            m = moves(first, s)
            k, base = scale(m, "iv"), scale(m, "realised")
            options[name] = (interval_score(m["move"], k * m["iv"]).mean(), k, base)
            print(f"Variance {name}: IV scale {k:.3f}, score {options[name][0]:.4f}; realised scale {base:.3f}, score {interval_score(m['move'], base * m['realised']).mean():.4f}")
        best = min(options, key=options.get)
        tuned |= {"move_shape": shape if best == "measured" else None, "move_scale": round(options[best][1], 3), "realised_scale": round(options[best][2], 3)}
        base = cross_validated(first, None)
        scores = {m: cross_validated(first, m) for m in MEASURES}
        print(f"Range, cross-validated error: IV alone {base:.4f}; " + ", ".join(f"{m} {v:.4f}" for m, v in scores.items()))
        tuned["range_measure"] = min(scores, key=scores.get)
        for m in MEASURES:
            print(f"  {m:15} coefficient {fit(first, m)[-1]:+.3f}, 90% interval {resampled(first, lambda d, m=m: fit(d, m)[-1]).round(3)}")
        describe(first, "first 60")
        # How much spot and IV usually move between two updates of the page, 30 minutes apart
        spot = np.concatenate([np.abs(b[3][30:] / b[3][:-30] - 1)[::30] for b in first["bars"]])
        vix = pd.read_pickle(folder / "work/vix.pkl")
        vix = [g["c"].to_numpy() for day, g in vix.groupby("day") if day in set(first["session"])]
        vol = np.concatenate([np.abs(v[30:] / v[:-30] - 1)[::30] for v in vix])
        tuned |= {"spot_move": round(float(np.quantile(spot, INSIDE)), 5), "iv_move": round(float(np.quantile(vol, INSIDE)), 4)}
        print(f"Usual 30-minute move: spot {100 * tuned['spot_move']:.3f}%, India VIX {100 * tuned['iv_move']:.2f}% of itself")
        for s, g in first.groupby("symbol"):
            days = g["sessions_to_expiry"]
            print(f"  {s}: rank correlation with sessions to expiry: size of net GEX {g['net, nearest'].abs().corr(days, 'spearman'):+.2f}, size of ratio {g['ratio, nearest'].abs().corr(days, 'spearman'):+.2f}")
        TUNED.write_text(json.dumps(tuned, indent=2) + "\n")
        return
    tuned, last = json.loads(TUNED.read_text()), table(data, folder, "last")
    m = moves(last, tuned["move_shape"])
    m["iv"] *= tuned["move_scale"]
    m["realised"] *= tuned["realised_scale"]
    for source in ("iv", "realised"):
        m[f"in_{source}"] = m["move"] <= m[source]
        m[f"score_{source}"] = interval_score(m["move"], m[source])
        ends = resampled(m, lambda d, s=source: d[f"in_{s}"].mean())
        print(f"Expected move from {source}: inside {m[f'in_{source}'].mean():.1%}, 90% interval {ends.round(3)}, score {m[f'score_{source}'].mean():.4f}, by time {m.groupby('time')[f'in_{source}'].mean().round(2).to_dict()}")
    print("  score, IV minus realised: 90% interval", resampled(m, lambda d: (d["score_iv"] - d["score_realised"]).mean()).round(4))
    measure = tuned["range_measure"]
    without, extra = errors(first, last, None) ** 2, errors(first, last, measure) ** 2
    print(f"Range, last 30: error with IV alone {without.mean():.4f}, adding {measure} {extra.mean():.4f}")
    for label, rows in (("first 60", first), ("last 30", last), ("all 90", pd.concat([first, last]))):
        print(f"  {label}: coefficient {fit(rows, measure)[-1]:+.3f}, 90% interval {resampled(rows, lambda d: fit(d, measure)[-1]).round(3)}")
        describe(rows, label)


if __name__ == "__main__":
    main()
