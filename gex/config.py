"""Loads config.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class IntradaySettings:
    move_scale: float  # brings the band to what the index actually did, so that about 68% of closes fall inside
    move_shape: list[float]  # share of a session's variance still to come, at evenly spaced times from open to close
    session_share: float  # share of a day's variance that falls between the open and the close, not overnight
    spot_move: float  # usual move between two updates of the page, as a fraction
    iv_move: float
    similar_days: int  # how many past days at a similar time to expiry the meter needs


@dataclass
class Config:
    symbols: list[str]
    output_dir: Path
    manual_csv_dir: Path
    cache_dir: Path
    chains_dir: Path
    risk_free_rate: float
    min_minutes_to_expiry: float
    flip_range_pct: float
    flip_step_pct: float
    use_nse_lot_sizes: bool
    lot_sizes: dict[str, int]
    market_open: time
    market_close: time
    extra_holidays: set[date]
    interval_minutes: float
    chart_range_pct: float
    timeout_seconds: float
    max_attempts: int
    backoff_seconds: float
    pause_seconds: float
    site_refresh_minutes: int
    site_last_update: time
    log_start: date
    site_stale_minutes: int
    site_strike_range_pct: float
    meter_lookback_days: int
    intraday: IntradaySettings


def _path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def load_config(path: Path | None = None) -> Config:
    with open(path or ROOT / "config.toml", "rb") as handle:
        raw = tomllib.load(handle)
    general, model, market, nse = raw["general"], raw["model"], raw["market"], raw["nse"]
    site = raw["site"]
    lots = dict(raw["lot_sizes"])
    use_nse = bool(lots.pop("use_nse", True))
    lookback = int(raw["meter"]["lookback_days"])
    if lookback < 2:
        raise ValueError("config.toml: lookback_days must be 2 or more")
    return Config(
        symbols=[s.upper() for s in general["symbols"]],
        output_dir=_path(general["output_dir"]),
        manual_csv_dir=_path(general["manual_csv_dir"]),
        cache_dir=_path(general["cache_dir"]),
        chains_dir=_path(general["chains_dir"]),
        risk_free_rate=float(model["risk_free_rate"]),
        min_minutes_to_expiry=float(model["min_minutes_to_expiry"]),
        flip_range_pct=float(model["flip_range_pct"]),
        flip_step_pct=float(model["flip_step_pct"]),
        use_nse_lot_sizes=use_nse,
        lot_sizes={k.upper(): int(v) for k, v in lots.items()},
        market_open=time.fromisoformat(market["open"]),
        market_close=time.fromisoformat(market["close"]),
        extra_holidays={date.fromisoformat(d) for d in market["extra_holidays"]},
        interval_minutes=float(raw["loop"]["interval_minutes"]),
        chart_range_pct=float(raw["chart"]["range_pct"]),
        timeout_seconds=float(nse["timeout_seconds"]),
        max_attempts=int(nse["max_attempts"]),
        backoff_seconds=float(nse["backoff_seconds"]),
        pause_seconds=float(nse["pause_seconds"]),
        site_refresh_minutes=int(site["refresh_minutes"]),
        site_last_update=time.fromisoformat(site["last_update"]),
        log_start=site["log_start"],
        site_stale_minutes=int(site["stale_minutes"]),
        site_strike_range_pct=float(site["strike_range_pct"]),
        meter_lookback_days=lookback,
        intraday=IntradaySettings(similar_days=int(raw["meter"]["similar_days"]), **raw["intraday"]),
    )
