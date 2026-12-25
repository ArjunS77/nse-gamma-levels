"""Step 3: does net GEX / total GEX say anything about the next session's range that IV does not?

  python backtest/older/ranges.py DATA development
  python backtest/older/ranges.py DATA final

Tests R1 and D3 of PLAN_OLDER.md. Both indices are pooled, each with its own constant.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sessions import SYMBOLS, Sessions  # noqa: E402
from walls import DRAWS, GROUPS, summary  # noqa: E402

BLOCK = 10  # sessions resampled together, because volatility comes in runs


def table_of(data: Sessions) -> pd.DataFrame:
    """One row per index and session: what is predicted, and what was known at the previous close."""
    parts = []
    for number, symbol in enumerate(SYMBOLS):
        rows, bars = data.rows[symbol], data.bars[symbol]
        before = rows["spot"].to_numpy()
        spread = np.array([bars[day][1].max() - bars[day][2].min() for day in rows["day"]])
        ranges = pd.Series(np.log(spread / before))
        parts.append(pd.DataFrame({
            "session": np.arange(len(rows)), "bank": float(number), "range": ranges, "em": np.log(rows["em"] / before),
            "ratio_near": rows["ratio_near"], "ratio_all": rows["ratio_all"],
            "negative": (rows["ratio_near"] < 0).astype(float), "to_expiry": rows["to_expiry"],
            "expiry_day": (rows["to_expiry"] == 1).astype(float), "last_return": 100 * np.log(rows["spot"]).diff(),
            "range1": ranges.shift(1), "range5": ranges.shift(1).rolling(5).mean(), "range20": ranges.shift(1).rolling(20).mean(),
        }))  # fmt: skip
    return pd.concat(parts, ignore_index=True)


BASIC = ("bank", "em")
CONTROLS = (*BASIC, "last_return", "range1", "range5", "range20", "expiry_day")


def design(table: pd.DataFrame, columns) -> tuple[np.ndarray, np.ndarray]:
    return np.column_stack([np.ones(len(table)), *(table[c] for c in columns)]), table["range"].to_numpy()


def blocks(n: int, seed: int = 1, draws: int = DRAWS) -> np.ndarray:
    """Session numbers for each resample, in runs of BLOCK sessions."""
    starts = np.random.default_rng(seed).integers(0, n - BLOCK + 1, (draws, -(-n // BLOCK)))
    return (starts[:, :, None] + np.arange(BLOCK)).reshape(draws, -1)[:, :n]


def fit(table: pd.DataFrame, columns, chosen: np.ndarray, first: int) -> dict:
    """Least squares; the interval is for the last column. `first` is the session number `chosen` counts from."""
    x, y = design(table, columns)
    n, at = chosen.max() + 1, table["session"].to_numpy() - first
    squares, products = np.zeros((n, x.shape[1], x.shape[1])), np.zeros((n, x.shape[1]))
    np.add.at(squares, at, x[:, :, None] * x[:, None, :])
    np.add.at(products, at, x * y[:, None])
    beta = np.linalg.solve(squares.sum(axis=0), products.sum(axis=0))
    squares, products = squares[chosen].sum(axis=1), products[chosen].sum(axis=1)
    whole = np.linalg.matrix_rank(squares) == x.shape[1]  # a small group can be missing from a resample
    drawn = np.full(len(chosen), np.nan)
    drawn[whole] = np.linalg.solve(squares[whole], products[whole][..., None])[:, -1, 0]
    return {"beta": beta, "n": len(y), **{k: float(v[0]) for k, v in summary(beta[-1], drawn).items()}}


def line(name: str, r: dict) -> str:
    return f"  {name:38} n {r['n']:5}  {r['value']:+.3f} [{r['low']:+.3f}, {r['high']:+.3f}]  p {r['p']:.4f}"


def main() -> None:
    folder, period = Path(sys.argv[1]), sys.argv[2]
    data = Sessions(folder)
    table, part = table_of(data), data.period(period)
    sessions = np.arange(len(data.days))[part]
    now = table[table["session"].isin(sessions)]
    n, first = len(sessions), sessions[0]
    chosen = blocks(n)
    print(f"{period}: {n} sessions, {data.days[part][0]} to {data.days[part][-1]}")
    print("Log range on the ratio. Negative means a low or negative ratio goes with a larger range.")
    main_result = fit(now, (*BASIC, "ratio_near"), chosen, first)
    print(line("R1: nearest expiry, given IV", main_result))
    full = now.dropna(subset=list(CONTROLS))
    controlled = fit(full, (*CONTROLS, "ratio_near"), chosen, first)
    print(line("    with the extra controls", controlled))
    crossed = now.assign(cross=now["ratio_near"] * now["expiry_day"])
    d3 = fit(crossed, (*BASIC, "expiry_day", "ratio_near", "cross"), chosen, first)
    print(line("D3: expiry days minus others", d3))
    print("Second looks:")
    print(line("ratio of all expiries", fit(now, (*BASIC, "ratio_all"), chosen, first)))
    print(line("ratio of all expiries, controls", fit(full, (*CONTROLS, "ratio_all"), chosen, first)))
    print(line("negative against positive", fit(now, (*BASIC, "negative"), chosen, first)))
    print(line("negative against positive, controls", fit(full, (*CONTROLS, "negative"), chosen, first)))
    for symbol, number in zip(SYMBOLS, (0.0, 1.0)):
        print(line(symbol, fit(now[now["bank"] == number], ("em", "ratio_near"), chosen, first)))
    for label, (low, high) in GROUPS.items():
        some = now[now["to_expiry"].between(low, high)]
        if len(some) >= 30:
            both = BASIC if some["bank"].nunique() == 2 else ("em",)
            print(line(label, fit(some, (*both, "ratio_near"), chosen, first)))
    low, high = now["ratio_near"].quantile([0.1, 0.9])
    change = 100 * (np.exp(main_result["value"] * (low - high)) - 1)
    print(f"Ratio at its 10th percentile ({low:+.3f}) against its 90th ({high:+.3f}): range {change:+.1f}%")
    change_in_error = {}
    if period == "final":
        old = table[table["session"] < first]
        for name, columns in (("IV alone", BASIC), ("with extra controls", CONTROLS)):
            error = {}
            for with_ratio in (False, True):
                cols = (*columns, "ratio_near") if with_ratio else columns
                learn, check = old.dropna(subset=list(cols)), now.dropna(subset=list(cols))
                x, y = design(learn, cols)
                beta = np.linalg.lstsq(x, y, rcond=None)[0]
                x, y = design(check, cols)
                error[with_ratio] = float(np.mean((y - x @ beta) ** 2))
            change_in_error[name] = 100 * (error[True] / error[False] - 1)
            print(f"Prediction error, {name}: {error[False]:.5f} without the ratio, {error[True]:.5f} with it ({change_in_error[name]:+.2f}%)")
    pd.to_pickle({"R1": (main_result["value"], main_result["p"]), "R1 controls": (controlled["value"], controlled["p"]),
                  "D3": (d3["value"], d3["p"]), "R1 error": change_in_error.get("IV alone")}, folder / f"ranges_{period}.pkl")  # fmt: skip


if __name__ == "__main__":
    main()
