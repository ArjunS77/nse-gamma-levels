"""Terminal summary and CSV output."""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from .clock import expiry_datetime
from .levels import GexResult

LEVEL_FIELDS = [
    "run_time", "chain_time", "symbol", "expiry", "spot", "net_gex_cr", "call_gex_cr", "put_gex_cr",
    "call_wall", "call_wall_net_gex_cr", "put_wall", "put_wall_net_gex_cr",
    "max_gamma_strike", "max_gamma_gex_cr", "gamma_flip", "max_pain",
    "pcr_oi", "pcr_volume", "lot_size", "risk_free_rate", "source",
]  # fmt: skip


def expiry_label(expiries: list[date]) -> str:
    if len(expiries) == 1:
        return f"{expiries[0]:%d-%b-%Y}"
    return f"all {len(expiries)} expiries"


def _lots(result: GexResult) -> str:
    return "/".join(str(size) for size in sorted(set(result.lot_sizes.values())))


def _signed(value: float) -> str:
    return f"{value:+,.0f}"


def expiry_table(result: GexResult) -> str:
    """Each expiry's share of the all-expiries figures, to compare with the nearest expiry alone."""
    legs = result.legs
    gross = legs["gex"].abs().sum()
    lines = [
        f"{result.snapshot.symbol}: GEX by expiry, Rs crore per 1% move",
        f"{'Expiry':<13}{'Days':>7}{'Strikes':>9}{'Call OI':>12}{'Put OI':>12}"
        f"{'Call GEX':>11}{'Put GEX':>11}{'Net GEX':>10}{'Share':>8}",
    ]

    def line(name: str, days: str, part) -> str:
        calls, puts = part[part["side"] == "CE"], part[part["side"] == "PE"]
        return (
            f"{name:<13}{days:>7}{part['strike'].nunique():>9}{calls['oi'].sum():>12,.0f}{puts['oi'].sum():>12,.0f}"
            f"{_signed(calls['gex'].sum()):>11}{_signed(puts['gex'].sum()):>11}{_signed(part['gex'].sum()):>10}"
            f"{part['gex'].abs().sum() / gross:>8.1%}"
        )

    by_expiry = list(legs.groupby("expiry"))
    lines += [line(f"{expiry:%d-%b-%Y}", f"{part['years'].iloc[0] * 365:.1f}", part) for expiry, part in by_expiry]
    lines += ["", line("Nearest", "", by_expiry[0][1]), line("All", "", legs)]
    lines.append("OI is in contracts. Days is the time to expiry used for that expiry's gamma. Share is of total gamma.")
    return "\n".join(lines)


def strike_text(strike: float | None) -> str:
    return "none" if strike is None else f"{strike:,.0f}"


def summary_table(results: list[GexResult]) -> str:
    """One column per index."""
    rows: list[tuple[str, list[str]]] = []

    def add(label, make):
        rows.append((label, [make(r) for r in results]))

    def expiry(r):
        first = r.snapshot.expiries[0]
        days = (expiry_datetime(first) - r.snapshot.asof).total_seconds() / 86400
        label = expiry_label(r.snapshot.expiries)
        return f"{label} ({days:.1f} days)" if len(r.snapshot.expiries) == 1 else label

    def flip(r):
        level, spot = r.levels.flip, r.snapshot.spot
        return "none in range" if level is None else f"{level:,.0f} ({level / spot - 1:+.2%})"

    def regime(r):
        return "positive gamma" if r.levels.net_gex > 0 else "negative gamma"

    add("Chain time (IST)", lambda r: f"{r.snapshot.asof:%d-%b-%Y %H:%M}")
    add("Expiry", expiry)
    add("Lot size", _lots)
    add("Spot", lambda r: f"{r.snapshot.spot:,.2f}")
    rows.append(("", []))
    add("Total net GEX", lambda r: _signed(r.levels.net_gex))
    add("  Calls", lambda r: _signed(r.levels.call_gex))
    add("  Puts", lambda r: _signed(r.levels.put_gex))
    add("Regime at spot", regime)
    rows.append(("", []))
    add("Call wall", lambda r: f"{strike_text(r.levels.call_wall)} ({_signed(r.levels.call_wall_net_gex)})")
    add("Put wall", lambda r: f"{strike_text(r.levels.put_wall)} ({_signed(r.levels.put_wall_net_gex)})")
    add("Max gamma strike", lambda r: f"{strike_text(r.levels.max_gamma)} ({r.levels.max_gamma_gex:,.0f})")
    add("Gamma flip", flip)
    add("Max pain", lambda r: f"{r.levels.max_pain:,.0f}")
    add("Put-call ratio (OI)", lambda r: f"{r.levels.pcr_oi:.2f}")
    add("Put-call ratio (volume)", lambda r: f"{r.levels.pcr_volume:.2f}")

    names = [r.snapshot.symbol for r in results]
    widths = [max(len(n), *(len(v[i]) for _, v in rows if v)) for i, n in enumerate(names)]
    label_width = max(len(label) for label, _ in rows)

    def line(label, values):
        return label.ljust(label_width) + "".join("   " + v.rjust(w) for v, w in zip(values, widths))

    rule = "-" * len(line("", names))
    body = [line(label, values) if values else "" for label, values in rows]
    return "\n".join(["GEX LEVELS (Rs crore per 1% move)", rule, line("", names), rule, *body, rule])


def strike_table(result: GexResult, count: int = 8) -> str:
    """The strikes carrying the most gamma, in strike order."""
    strikes = result.strikes
    size = strikes["call_gex"] - strikes["put_gex"]
    top = strikes.loc[size.nlargest(count).index].sort_index(ascending=False)
    lines = [
        f"{result.snapshot.symbol}: strikes with the most gamma",
        f"{'Strike':>9} {'Call GEX':>10} {'Put GEX':>10} {'Net GEX':>10}",
    ]
    for strike, row in top.iterrows():
        marks = [
            name
            for name, level in (
                ("call wall", result.levels.call_wall),
                ("put wall", result.levels.put_wall),
                ("max gamma", result.levels.max_gamma),
            )
            if level == strike
        ]
        text = (
            f"{strike:>9,.0f} {_signed(row['call_gex']):>10} {_signed(row['put_gex']):>10} "
            f"{_signed(row['net_gex']):>10}"
        )
        lines.append(text + (f"  <- {', '.join(marks)}" if marks else ""))
    return "\n".join(lines)


def notes(result: GexResult) -> list[str]:
    symbol, mix = result.snapshot.symbol, result.iv_mix
    parts = [f"{share:.1%} {name}" for name, share in sorted(mix.items(), key=lambda kv: -kv[1]) if share > 0]
    found = [f"{symbol}: from {result.snapshot.source}. One IV per strike, by open interest: {', '.join(parts)}."]
    if len(result.snapshot.expiries) > 1:
        found.append(f"{symbol}: max pain and put-call ratios combine open interest from all expiries.")
    others = [level for level in result.levels.all_flips if level != result.levels.flip]
    if others:
        listed = ", ".join(f"{level:,.0f}" for level in others)
        found.append(f"{symbol}: net GEX also crosses zero at {listed}. The one nearest spot is shown.")
    return found + [f"{symbol}: {note}" for note in result.snapshot.notes]


def level_row(result: GexResult, run_time: datetime, rate: float) -> dict:
    snap, lv = result.snapshot, result.levels
    single = len(snap.expiries) == 1
    return {
        "run_time": f"{run_time:%Y-%m-%d %H:%M:%S}",
        "chain_time": f"{snap.asof:%Y-%m-%d %H:%M:%S}",
        "symbol": snap.symbol,
        "expiry": f"{snap.expiries[0]:%Y-%m-%d}" if single else "all",
        "spot": snap.spot,
        "net_gex_cr": round(lv.net_gex, 2),
        "call_gex_cr": round(lv.call_gex, 2),
        "put_gex_cr": round(lv.put_gex, 2),
        "call_wall": "" if lv.call_wall is None else lv.call_wall,
        "call_wall_net_gex_cr": round(lv.call_wall_net_gex, 2),
        "put_wall": "" if lv.put_wall is None else lv.put_wall,
        "put_wall_net_gex_cr": round(lv.put_wall_net_gex, 2),
        "max_gamma_strike": "" if lv.max_gamma is None else lv.max_gamma,
        "max_gamma_gex_cr": round(lv.max_gamma_gex, 2),
        "gamma_flip": "" if lv.flip is None else round(lv.flip, 2),
        "max_pain": lv.max_pain,
        "pcr_oi": round(lv.pcr_oi, 4),
        "pcr_volume": round(lv.pcr_volume, 4),
        "lot_size": _lots(result),
        "risk_free_rate": rate,
        "source": "nse" if snap.source.startswith("NSE") else "csv",
    }


def append_rows(path: Path, rows: list[dict]) -> Path:
    """Append to a CSV, writing the header first if it is new. Returns the file used.

    Excel locks files it has open, so if the log is locked the rows go to a new file
    beside it instead of being lost.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        return _append(path, rows)
    except PermissionError:
        return _append(path.with_name(f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}{path.suffix}"), rows)


def _append(path: Path, rows: list[dict]) -> Path:
    if path.exists():
        with open(path, encoding="utf-8") as handle:
            header = handle.readline().strip()
        if header and header != ",".join(LEVEL_FIELDS):
            # Written by a version with other columns. Keep it, and start a new log.
            path.rename(path.with_name(f"{path.stem}_until_{datetime.now():%Y%m%d_%H%M%S}{path.suffix}"))
    is_new = not path.exists() or path.stat().st_size == 0
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, LEVEL_FIELDS)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)
    return path


def save_strikes(result: GexResult, path: Path) -> Path:
    """One row per expiry and strike, with everything used in the calculation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    legs = result.legs.assign(iv_pct=result.legs["iv"] * 100)
    fields = ["oi", "chg_oi", "volume", "ltp", "iv_pct", "iv_source", "gamma", "gex"]
    sides = []
    for side, prefix in (("CE", "call"), ("PE", "put")):
        part = legs[legs["side"] == side].set_index(["expiry", "strike"])[fields]
        sides.append(part.add_prefix(f"{prefix}_"))
    table = pd.concat(sides, axis=1).sort_index()
    table["net_gex"] = table["call_gex"].fillna(0) + table["put_gex"].fillna(0)
    table.reset_index().round(8).to_csv(path, index=False)
    return path
