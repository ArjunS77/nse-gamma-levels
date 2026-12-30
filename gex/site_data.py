"""Builds the JSON files the website reads. The maths all lives in levels.py.

  latest.json               the current view of each index, with GEX by strike
  history/YYYY-MM-DD.json   every snapshot's levels for one day
  net_gex_history.csv       net and total GEX per index per day, for the Net GEX Meter
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import replace
from datetime import datetime, timedelta
from datetime import time as clock_time
from pathlib import Path

import pandas as pd

from . import intraday, meter, participants
from .chain_store import save_chain
from .clock import IST, MarketCalendar, now_ist
from .config import Config
from .csv_source import CSVError
from .levels import GexResult, analyse, ranked_walls
from .loader import choose_expiries
from .nse_client import NSEClient, NSEError, dates_text
from .reference import lot_sizes_for

VIEWS = ("nearest", "all")
NEGLIGIBLE = 0.001  # an expiry with less than this share of the open interest cannot move the combined levels
WALLS_SHOWN = 7  # on each side, counting the main wall
HISTORY_FIELDS = [
    "chain_time", "expiry", "spot", "net_gex", "call_gex", "put_gex", "call_wall", "put_wall",
    "max_gamma", "flip", "max_pain", "pcr_oi", "pcr_volume",
]  # fmt: skip


def _number(value, digits: int = 2) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    rounded = round(float(value), digits)
    return int(rounded) if rounded.is_integer() else rounded


def make_view(result: GexResult, config: Config, calendar: MarketCalendar) -> dict:
    """Everything the page shows for one index and one choice of expiry."""
    snap, lv = result.snapshot, result.levels
    rate, settings, nearest = config.risk_free_rate, config.intraday, snap.expiries[0]
    balance = intraday.balance(result.legs["gex"])
    width = intraday.neutral_width(result.legs, snap.spot, rate, settings)
    flip_low, flip_high = intraday.zero_gamma_range(result.legs, lv.flip, width, rate)
    move = intraday.expected_move(result.legs, snap.spot, snap.asof, calendar, rate, settings)
    margin = config.site_strike_range_pct / 100
    levels = (snap.spot, lv.call_wall, lv.put_wall, lv.max_gamma, lv.flip)
    marked = [level for level in levels if level is not None]
    low = min(snap.spot * (1 - margin), *marked)
    high = max(snap.spot * (1 + margin), *marked)
    shown = result.strikes.loc[low:high]
    return {
        "chain_time": snap.asof.isoformat(),
        "expiry": nearest.isoformat(),
        "expiry_count": len(snap.expiries),
        "sessions_to_expiry": _number(
            intraday.session_left(snap.asof, calendar) + intraday.sessions_after(snap.asof, nearest, calendar)
        ),
        "spot": _number(snap.spot),
        "expected_move": move and {"points": _number(move.points), "next_session": move.next_session},
        "net_gex": _number(lv.net_gex),
        "call_gex": _number(lv.call_gex),
        "put_gex": _number(lv.put_gex),
        "gross_gex": _number(balance["gross"]),
        "ratio": _number(balance["ratio"], 4),
        "neutral_width": _number(width, 4),
        "call_wall": _number(lv.call_wall),
        "call_wall_net_gex": _number(lv.call_wall_net_gex),
        "put_wall": _number(lv.put_wall),
        "put_wall_net_gex": _number(lv.put_wall_net_gex),
        "walls": {
            side: [[_number(strike), _number(size)] for strike, size in walls]
            for side, walls in ranked_walls(result.strikes["net_gex"], snap.spot, WALLS_SHOWN).items()
        },
        "max_gamma": _number(lv.max_gamma),
        "max_gamma_gex": _number(lv.max_gamma_gex),
        "flip": _number(lv.flip),
        "flip_low": _number(flip_low),
        "flip_high": _number(flip_high),
        "all_flips": [_number(level) for level in lv.all_flips],
        "max_pain": _number(lv.max_pain),
        "pcr_oi": _number(lv.pcr_oi, 3),
        "pcr_volume": _number(lv.pcr_volume, 3),
        "lot_sizes": sorted(set(result.lot_sizes.values())),
        "strikes": [
            [_number(strike), _number(row.call_gex), _number(row.put_gex)]
            for strike, row in shown.iterrows()
        ],
    }


def split_view(result: GexResult) -> dict:
    """Nearest expiry, all of them, and all but the nearest, with the nearest one's share of total GEX."""
    parts = intraday.split_by_expiry(result.legs)
    total = parts["all"]["gross"]
    return {
        name: {
            "net_gex": _number(part["net"]),
            "ratio": _number(part["ratio"], 4),
            "share": _number(part["gross"] / total if total else 0.0, 4),
        }
        for name, part in parts.items()
    }


def main_expiries(legs: pd.DataFrame) -> list[str]:
    """The expiries with enough open interest to matter to the combined view."""
    held = legs.groupby("expiry")["oi"].sum()
    return [expiry.isoformat() for expiry in held.index[held >= NEGLIGIBLE * held.sum()]]


def fetch_views(
    symbol: str, config: Config, client: NSEClient, calendar: MarketCalendar, now=now_ist, needed=(),
) -> tuple[dict[str, dict], str | None]:  # fmt: skip
    """The nearest-expiry view, plus all expiries combined, and what was missing if anything was.

    An expiry that NSE has only just listed has no contracts yet, and the combined view goes ahead without it.
    `needed` are the expiries that mattered last time. If one of those is missing the combined view is not
    updated, because its levels would be wrong.
    """
    expiries = choose_expiries(client.expiries(symbol), "all", now())
    lots, warning = lot_sizes_for(config, client, symbol, expiries)
    if warning:
        print(f"{symbol}: {warning}")
    nearest = client.chain(symbol, expiries[:1])
    views = {"nearest": make_view(analyse(nearest, {expiries[0]: lots[expiries[0]]}, config), config, calendar)}
    views["nearest"]["monthly"] = intraday.is_monthly(expiries[0], expiries)
    arrived, problem = nearest, None
    try:
        if len(expiries) > 1:
            later = client.chain(symbol, expiries[1:])
            # Both views use the nearest expiry's spot and time, so they always agree.
            arrived = replace(nearest, legs=pd.concat([nearest.legs, later.legs], ignore_index=True))
        absent = [expiry for expiry in expiries if expiry not in arrived.expiries]
        if absent:
            problem = f"NSE sent no contracts for {dates_text(absent)}"
        if any(expiry.isoformat() in needed for expiry in absent):
            raise NSEError(problem)
        result = analyse(arrived, lots, config)
        views["all"] = make_view(result, config, calendar) | {
            "split": split_view(result), "main_expiries": main_expiries(arrived.legs),
        }  # fmt: skip
    except NSEError as error:
        problem = str(error)
        print(f"{symbol}: the all-expiries view was not updated ({problem})")
    save_chain(config.chains_dir, arrived, lots)  # even if later expiries are missing
    return views, problem and f"{len(arrived.expiries)} of {len(expiries)} expiries. {problem}"


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    """Write to a temporary file first, so a crash cannot leave half a file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def add_to_history(folder: Path, symbol: str, views: dict[str, dict]) -> str:
    """Record this snapshot in its day's file. The same chain time is never stored twice."""
    day = views["nearest"]["chain_time"][:10]
    path = folder / "history" / f"{day}.json"
    data = read_json(path, {"date": day, "indices": {}})
    for name, view in views.items():
        rows = data["indices"].setdefault(symbol, {}).setdefault(name, [])
        rows[:] = [row for row in rows if row["chain_time"] != view["chain_time"]]
        rows.append({field: view[field] for field in HISTORY_FIELDS})
        rows.sort(key=lambda row: row["chain_time"])
    write_json(path, data)
    return day


def should_run(calendar: MarketCalendar, moment: datetime) -> bool:
    """On trading days from the open until 18:00, which leaves room for a late last run."""
    return calendar.is_trading_day(moment.date()) and calendar.open <= moment.time() and moment.hour < 18


def is_behind(views: dict[str, dict], calendar: MarketCalendar, last_update: clock_time, moment: datetime) -> bool:
    """Whether NSE should show a newer chain within minutes: just after the open, and for the closing chain.

    The closing chain carries the time options stop trading, which is also when the last update starts.
    """
    if not calendar.is_trading_day(moment.date()) or moment.time() < calendar.open:
        return False
    shown = datetime.fromisoformat(views["nearest"]["chain_time"])
    if calendar.is_open(moment):
        return shown.date() != moment.date()
    closing = datetime.combine(moment.date(), last_update, IST)
    return closing <= moment < closing + timedelta(minutes=15) and shown < closing


def update(
    config: Config, client: NSEClient, calendar: MarketCalendar, folder: Path,
    now=now_ist, sleep=time.sleep, patience: int = 5, results: dict | None = None,
) -> list[str]:  # fmt: skip
    """Fetch every index and rewrite the JSON. Returns the symbols that were updated.

    Just after the open NSE can still be showing the previous day's chain. In that case
    this waits a minute and tries again, up to `patience` times, before giving up.
    An index that fails keeps its previous numbers, which the page will mark as old.
    `results` receives each index's chain time and what was missing, or None and what went wrong, for the run log.
    """
    latest_path = folder / "latest.json"
    latest = read_json(latest_path, {"indices": {}})
    updated, results = [], {} if results is None else results
    for symbol in config.symbols:
        needed = latest["indices"].get(symbol, {}).get("all", {}).get("main_expiries", ())
        try:
            views, missing = fetch_views(symbol, config, client, calendar, now, needed)
            while patience > 0 and is_behind(views, calendar, config.site_last_update, now()):
                shown = views["nearest"]["chain_time"][:16]
                print(f"{symbol}: NSE is still showing the chain from {shown}. Trying again in a minute.")
                patience -= 1
                sleep(60)
                views, missing = fetch_views(symbol, config, client, calendar, now, needed)
        except Exception as error:  # one index failing in any way must not stop the other, or the run log
            problem = str(error) if isinstance(error, (NSEError, CSVError)) else f"{type(error).__name__}: {error}"
            print(f"{symbol} failed: {problem}")
            results[symbol] = (None, problem)
            continue
        results[symbol] = (views["nearest"]["chain_time"], missing)
        add_to_history(folder, symbol, views)
        meter.record(folder / meter.HISTORY_FILE, symbol, views)
        latest["indices"].setdefault(symbol, {}).update(views)
        updated.append(symbol)
        near = views["nearest"]
        print(
            f"{symbol}: {near['chain_time'][:16]} spot {near['spot']} net GEX {near['net_gex']} Cr, "
            f"call wall {near['call_wall']}, put wall {near['put_wall']}, max gamma {near['max_gamma']}, "
            f"flip {near['flip']}"
        )
    if not updated:
        return []
    latest.update(
        generated_at=now().isoformat(timespec="seconds"),
        history_date=max(_day(views) for views in latest["indices"].values()),
        refresh_minutes=config.site_refresh_minutes,
        stale_minutes=config.site_stale_minutes,
        market={
            "open": f"{calendar.open:%H:%M}",
            "close": f"{calendar.close:%H:%M}",
            "holidays": sorted(day.isoformat() for day in calendar.holidays),
        },
        participants=participants.latest(client, calendar, now(), latest.get("participants")),
    )
    write_json(latest_path, latest)
    return updated


def _day(views: dict[str, dict]) -> str:
    return views["nearest"]["chain_time"][:10]
