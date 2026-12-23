"""Step 2: test the levels on the next session's 1-minute prices, following PLAN.md.

  python backtest/score.py DATA tune     choose the settings on the first 60 sessions and save them to tuned.json
  python backtest/score.py DATA check    apply the saved settings to the last 30 sessions
  python backtest/score.py DATA all      all 90 together, and other hold and break distances, for reference
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from candidates import best_level  # noqa: E402
from closes import read_closes  # noqa: E402

TUNED = HERE / "tuned.json"
SYMBOLS, SIDES = ("NIFTY", "BANKNIFTY"), ("call", "put")
ROUND = {"NIFTY": 100, "BANKNIFTY": 500}
FIRST = 60
BARRIER = 0.25
DRAWS = 4000


class Data:
    def __init__(self, folder: Path):
        closes = read_closes(folder / "closes")
        self.days = sorted(closes["day"].unique())
        self.closes = {s: g.set_index("day") for s, g in closes.groupby("symbol")}
        self.bars = {
            s: {day: g[["o", "h", "l", "c"]].to_numpy().T for day, g in pd.read_pickle(folder / f"work/cont_{s}.pkl").groupby("day")}
            for s in SYMBOLS
        }  # fmt: skip

    def pairs(self, period: str) -> list[tuple[str, str]]:
        """(close the levels come from, session they are tested on)"""
        pairs = list(zip(self.days, self.days[1:]))
        return pairs[:FIRST] if period == "first" else pairs[FIRST:]


# ---- Touch, hold, break ----


def outcomes(levels: np.ndarray, side: str, bars: np.ndarray, room: float) -> np.ndarray:
    """One row per level: in play, touched, held, broke, ended beyond. All zeros or ones (a half for a tie)."""
    levels = np.asarray(levels, dtype=float)
    opens, high, low, close = bars if side == "call" else (-bars[0], -bars[2], -bars[1], -bars[3])
    at = (levels if side == "call" else -levels)[:, None]
    end = len(high)

    def first(hit):
        return np.where(hit.any(axis=1), hit.argmax(axis=1), end)

    in_play = at[:, 0] > opens[0]  # NaN levels are never in play
    touch = first(high >= at)
    touched = in_play & (touch < end)
    bar = np.arange(end)
    broke = first((high >= at + room) & (bar >= touch[:, None]))
    held = first((low <= at - room) & (bar > touch[:, None]))  # the order within the touching minute is unknown
    tie = (broke == held) & (broke < end)
    return np.column_stack([
        in_play, touched, touched * ((held < broke) + tie * 0.5), touched * ((broke < held) + tie * 0.5),
        touched & (close[-1] > at[:, 0]),
    ]).astype(float)  # fmt: skip


# ---- The levels under test ----


def level_of(row, kind: str, side: str, view: str, lead: float = 1.0):
    """(strike or NaN, share, lead)"""
    net, spot, em = row[view]["net"], row["spot"], row["em"]
    if kind == "activity":
        size = row[view]["activity"]["size"]
        size = size[(size.index >= spot) if side == "call" else (size.index <= spot)]
        size = size[abs(size.index - spot) <= em]
        return (float(size.idxmax()) if len(size) and size.max() > 0 else np.nan), np.nan, np.nan
    best = best_level(net, spot, side, near=em, reach=em if kind == "inner" else None)
    if best is None or best.lead < lead:
        return np.nan, np.nan, np.nan
    return best.strike, best.share, best.lead


def test_level(data: Data, period: str, kind: str, view: str, lead: float = 1.0, room: float = BARRIER, symbols=SYMBOLS):
    """Per session: the walls' outcomes and both baselines', summed over indices and sides."""
    pairs = data.pairs(period) if period != "both" else data.pairs("first") + data.pairs("last")
    total = {name: np.zeros((len(pairs), 5)) for name in ("wall", "random", "round")}
    shown, detail = 0, []
    for symbol in symbols:
        closes = data.closes[symbol]
        rows = [closes.loc[close] for close, _ in pairs]
        spot, em = (np.array([row[c] for row in rows], dtype=float) for c in ("spot", "em"))
        for side in SIDES:
            sign = 1 if side == "call" else -1
            found = [level_of(row, kind, side, view, lead) for row in rows]
            strike = np.array([f[0] for f in found])
            away = sign * (strike - spot) / em
            shown += np.isfinite(strike).sum()
            for i, (_, session) in enumerate(pairs):
                bars = data.bars[symbol][session]
                result = outcomes(strike[i : i + 1], side, bars, room * em[i])[0]
                total["wall"][i] += result
                detail.append((symbol, side, session, *found[i], away[i], *result))
                others = np.delete(away, i)
                random = spot[i] + sign * others[np.isfinite(others)] * em[i]
                total["random"][i] += outcomes(random, side, bars, room * em[i]).mean(axis=0)
                rounded = np.round(random / ROUND[symbol]) * ROUND[symbol]
                rounded = rounded[rounded != strike[i]]
                if len(rounded):
                    total["round"][i] += outcomes(rounded, side, bars, room * em[i]).mean(axis=0)
    columns = ["symbol", "side", "session", "strike", "share", "lead", "away", "in_play", "touched", "held", "broke", "beyond"]
    return total, shown / (len(pairs) * len(symbols) * 2), pd.DataFrame(detail, columns=columns)


def rates(sums: np.ndarray) -> np.ndarray:
    """Touch rate, hold rate, and the share of touches that ended beyond, from summed outcomes."""
    play, touched, held, broke, beyond = np.moveaxis(sums, -1, 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.stack([touched / play, held / (held + broke), beyond / touched], axis=-1)


def compare(total: dict[str, np.ndarray], seed: int = 1) -> dict:
    """Rates for the walls and baselines, with 90% intervals for the differences from resampled sessions."""
    n = len(total["wall"])
    picks = np.random.default_rng(seed).integers(0, n, (DRAWS, n))
    point = {name: rates(t.sum(axis=0)) for name, t in total.items()}
    drawn = {name: rates(t[picks].sum(axis=1)) for name, t in total.items()}
    out = {"n": total["wall"].sum(axis=0), **point}
    for base in ("random", "round"):
        out[f"gap_{base}"] = point["wall"] - point[base]
        out[f"ci_{base}"] = np.nanquantile(drawn["wall"] - drawn[base], [0.05, 0.95], axis=0)
    return out


def show(name: str, result: dict, shown: float | None = None) -> None:
    play, touched, held, broke, _ = result["n"]
    pct = lambda x: f"{100 * x:5.1f}%"  # noqa: E731
    print(f"\n{name}: {play:.0f} in play, {touched:.0f} touched, {held + broke:.0f} resolved" + (f", shown {pct(shown)}" if shown else ""))
    for i, metric in enumerate(("touch rate", "hold rate", "ended beyond")):
        line = f"  {metric:13}wall {pct(result['wall'][i])}"
        for base in ("random", "round"):
            low, high = 100 * result[f"ci_{base}"][:, i]
            line += f" | {base} {pct(result[base][i])}, gap {100 * result[f'gap_{base}'][i]:+5.1f} [{low:+.0f}, {high:+.0f}]"
        print(line)


# ---- Ratings ----


def rate(detail: pd.DataFrame, medians: dict) -> pd.Series:
    """0 weak, 1 medium, 2 strong"""
    limits = detail["symbol"].map(medians)
    points = [(detail[c] > limits.map(lambda m: m[c])).astype(int) for c in ("share", "lead")]
    return (points[0] + points[1]).where(detail["strike"].notna())


def show_ratings(name: str, detail: pd.DataFrame) -> dict:
    groups = {}
    for points, label in ((2, "strong"), (1, "medium"), (0, "weak")):
        g = detail[detail["rating"] == points]
        held, broke = g["held"].sum(), g["broke"].sum()
        groups[label] = (held, held + broke, held / (held + broke) if held + broke else float("nan"), g["touched"].sum() / max(g["in_play"].sum(), 1))
    print(f"  {name}: " + ", ".join(f"{k} held {v[0]:.0f} of {v[1]:.0f} ({v[2]:.0%}), touched {v[3]:.0%}" for k, v in groups.items()))
    sessions = {s: g for s, g in detail.groupby("session")}
    sums = np.array([[g.loc[g["rating"] == p, c].sum() for p in (2, 0) for c in ("held", "broke")] for g in sessions.values()])
    picks = np.random.default_rng(2).integers(0, len(sums), (DRAWS, len(sums)))
    drawn = sums[picks].sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        gap = drawn[:, 0] / (drawn[:, 0] + drawn[:, 1]) - drawn[:, 2] / (drawn[:, 2] + drawn[:, 3])
    print(f"    strong minus weak {100 * (groups['strong'][2] - groups['weak'][2]):+.0f} points, 90% interval {np.nanquantile(gap, [0.05, 0.95]).round(2) * 100}")
    return groups


# ---- Main ----


def main() -> None:
    data, mode = Data(Path(sys.argv[1])), sys.argv[2]
    if mode == "tune":
        period, tuned = "first", {}
        grid = {}
        print("Inner walls, hold-rate gap over the better baseline:")
        for view in ("nearest", "all"):
            for lead in (1.0, 1.1, 1.25, 1.5):
                total, shown, _ = test_level(data, period, "inner", view, lead)
                r = compare(total)
                gain = r["wall"][1] - max(r["random"][1], r["round"][1])
                grid[view, lead] = gain if shown >= 0.5 else -9
                print(f"  {view:8} lead {lead:<5} shown {shown:4.0%}, resolved {r['n'][2:4].sum():3.0f}, hold {r['wall'][1]:.1%}, gain {100 * gain:+.1f}")
        tuned["inner_view"], tuned["inner_lead"] = max(grid, key=grid.get)
    else:
        period, tuned = {"check": "last", "all": "both"}[mode], json.loads(TUNED.read_text())
    inner = (tuned["inner_view"], tuned["inner_lead"])
    kinds = {
        "Outer walls, nearest": ("outer", "nearest", 1.0), "Outer walls, all expiries": ("outer", "all", 1.0),
        f"Inner walls, {inner[0]}, lead {inner[1]}": ("inner", *inner), "Activity levels, nearest": ("activity", "nearest", 1.0),
    }  # fmt: skip
    if mode == "all":
        for room in (0.15, BARRIER, 0.40):
            print(f"\n===== Holds or breaks after {room} expected daily moves =====")
            for name, args in kinds.items():
                total, shown, _ = test_level(data, period, *args, room=room)
                show(name, compare(total), shown)
        return
    details = {}
    for name, args in kinds.items():
        total, shown, details[name] = test_level(data, period, *args)
        show(name, compare(total), shown)
        for symbol in SYMBOLS:
            r = compare(test_level(data, period, *args, symbols=(symbol,))[0])
            print(f"    {symbol:9} touched {r['n'][1]:3.0f} of {r['n'][0]:3.0f}, held {r['n'][2]:.0f} of {r['n'][2:4].sum():.0f}: {r['wall'][1]:.0%} (random {r['random'][1]:.0%}, round {r['round'][1]:.0%})")
    print("\nRatings:")
    names = list(kinds)
    for key, name in (("outer", names[0]), ("inner", names[2])):
        detail = details[name]
        if mode == "tune":
            tuned[f"{key}_medians"] = {
                s: {c: round(float(g[c].replace(np.inf, 99).median()), 4) for c in ("share", "lead")} for s, g in detail.groupby("symbol")
            }
        detail["rating"] = rate(detail, tuned[f"{key}_medians"])
        show_ratings(key, detail)
    if mode == "tune":
        saved = json.loads(TUNED.read_text()) if TUNED.exists() else {}
        TUNED.write_text(json.dumps(saved | tuned, indent=2) + "\n")
        print("\nSaved", tuned)


if __name__ == "__main__":
    main()
