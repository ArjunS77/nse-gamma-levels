"""The record of every update: which were due, which worked, and which computer did them.

  runs/YYYY-MM-DD/HHMMSS_source.json   one run, written by the computer that did it
  log.csv, LOG.md                      one line per trading day, worked out from those files

They sit next to the saved chains, on the `chains` branch. An update is due at every slot (9:15, 9:45 and so
on). A slot is covered if any computer saved a chain from around that time for every index. It is partial if one
of those chains was missing an expiry in every run.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from .clock import IST, MarketCalendar
from .config import Config

OLDEST = timedelta(minutes=15)  # a chain from longer before its slot than this is an old one
OK, PARTIAL, OLD, FAILED = "ok", "partial", "old", "failed"
SAVED = (OK, PARTIAL)  # today's chain was saved. A partial one has the nearest expiry but not every later one.
COLUMNS = [
    "date", "expected", "successful", "missed", "missed_times", "partial", "partial_times", "laptop_runs", "laptop_ok",
    "github_runs", "github_ok", "chains_saved",
]  # fmt: skip


def source(forced: bool) -> str:
    """Who is running this: laptop, github-timer (cron-job.org), github-schedule, or either by hand."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return "laptop-by-hand" if forced else "laptop"
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        return "github-schedule"
    return "github-by-hand" if forced else "github-timer"


def slots(day: date, config: Config) -> list[datetime]:
    """The times an update is due on a trading day."""
    at = datetime.combine(day, config.market_open, IST)
    last = datetime.combine(day, config.site_last_update, IST)
    found = []
    while at <= last:
        found.append(at)
        at += timedelta(minutes=config.site_refresh_minutes)
    return found


def slot_of(moment: datetime, config: Config) -> datetime | None:
    """The latest slot that has started. None before the first."""
    return next((slot for slot in reversed(slots(moment.date(), config)) if slot <= moment), None)


def outcome(chain_time: str | None, slot: datetime, problem: str | None = None) -> str:
    if chain_time is None:
        return FAILED
    if datetime.fromisoformat(chain_time) < slot - OLDEST:
        return OLD
    return PARTIAL if problem else OK


def record(folder: Path, started: datetime, finished: datetime, who: str, results: dict, config: Config) -> dict:
    """Save one run. `results` maps each index to its chain time and what was missing, or to None and the reason."""
    slot = slot_of(started, config)
    indices = {
        symbol: {"status": outcome(chain_time, slot, problem), "chain_time": chain_time, "problem": problem}
        for symbol, (chain_time, problem) in results.items()
    }
    run = {
        "slot": f"{slot:%H:%M}", "source": who, "started": started.isoformat(timespec="seconds"),
        "finished": finished.isoformat(timespec="seconds"),
        "ok": all(entry["status"] in SAVED for entry in indices.values()), "indices": indices,
    }  # fmt: skip
    path = _day(folder, started.date()) / f"{started:%H%M%S}_{who}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run, indent=1) + "\n", encoding="utf-8", newline="\n")
    return run


def runs_on(folder: Path, day: date) -> list[dict]:
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(_day(folder, day).glob("??????_*.json"))]


def missed(folder: Path, day: date, now: datetime, config: Config) -> tuple[list[str], list[str]]:
    """The slots due so far, and those of them that nobody covered, as 'HH:MM'.

    A slot that is still running counts as due once it is covered, or once a run in it has failed.
    """
    runs, due, lost = runs_on(folder, day), [], []
    times = slots(day, config)
    for at, end in zip(times, times[1:] + [datetime.combine(day, datetime.min.time(), IST) + timedelta(hours=18)]):
        label = f"{at:%H:%M}"
        tried = [run for run in runs if run["slot"] == label]
        covered = _have(tried, SAVED) >= set(config.symbols)
        if covered or tried or end <= now:
            due.append(label)
            if not covered:
                lost.append(label)
    return due, lost


def partial(folder: Path, day: date, covered: list[str], config: Config) -> list[str]:
    """The covered slots in which no run saved every expiry of some index."""
    runs = runs_on(folder, day)
    return [
        label for label in covered
        if not _have([run for run in runs if run["slot"] == label], (OK,)) >= set(config.symbols)
    ]  # fmt: skip


def _have(runs: list[dict], statuses: tuple[str, ...]) -> set[str]:
    return {symbol for run in runs for symbol, entry in run["indices"].items() if entry["status"] in statuses}


def gaps(due: list[str], lost: list[str]) -> list[list[str]]:
    """Stretches of two or more missed slots in a row."""
    found, current = [], []
    for label in due:
        if label in lost:
            current.append(label)
            continue
        found, current = found + [current], []
    return [gap for gap in found + [current] if len(gap) >= 2]


def write_log(folder: Path, calendar: MarketCalendar, now: datetime, config: Config) -> None:
    """Rewrite log.csv and LOG.md from every run on record."""
    rows, day = [], config.log_start
    while day <= now.date():
        if calendar.is_trading_day(day):
            rows.append(_summary(folder, day, now, config))
        day += timedelta(days=1)
    with open(folder / "log.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (folder / "LOG.md").write_text(_page(folder, rows, config), encoding="utf-8", newline="\n")


def _summary(folder: Path, day: date, now: datetime, config: Config) -> dict:
    due, lost = missed(folder, day, now, config)
    some = partial(folder, day, [label for label in due if label not in lost], config)
    row = {
        "date": day.isoformat(), "expected": len(due), "successful": len(due) - len(lost), "missed": len(lost),
        "missed_times": " ".join(lost), "partial": len(some), "partial_times": " ".join(some),
        "chains_saved": len(list((folder / day.isoformat()).glob("*.json.gz"))),
    }  # fmt: skip
    for place in ("laptop", "github"):
        mine = [run for run in runs_on(folder, day) if run["source"].startswith(place)]
        row |= {f"{place}_runs": len(mine), f"{place}_ok": sum(run["ok"] for run in mine)}
    return row


def _page(folder: Path, rows: list[dict], config: Config) -> str:
    size = sum(path.stat().st_size for path in folder.glob("????-??-??/*.gz")) / 1e6
    lines = [
        "# Update log", "",
        f"Saved chains take up {size:.1f} MB. GitHub asks for repositories to stay under 1,000 MB.", "",
        "Partial updates are counted as worked: the nearest expiry was saved, but a later one was missing.", "",
        "| Day | Due | Worked | Missed | Partial | Laptop worked | GitHub worked | Chains saved |",
        "|---|---|---|---|---|---|---|---|",
    ]  # fmt: skip
    for row in reversed(rows[-250:]):
        lost, some = (
            f"{row[name]} ({row[f'{name}_times'].replace(' ', ', ')})" if row[name] else "0"
            for name in ("missed", "partial")
        )
        lines.append(
            f"| {row['date']} | {row['expected']} | {row['successful']} | {lost} | {some} | {row['laptop_ok']} of "
            f"{row['laptop_runs']} | {row['github_ok']} of {row['github_runs']} | {row['chains_saved']} |"
        )
    if rows:
        day = date.fromisoformat(rows[-1]["date"])
        lines += ["", f"## Runs on {day}", "", "| Slot | Started | Source | Result |", "|---|---|---|---|"]
        for run in runs_on(folder, day):
            lines.append(f"| {run['slot']} | {run['started'][11:19]} | {run['source']} | {describe(run)} |")
    return "\n".join(lines) + "\n"


def describe(run: dict) -> str:
    """One run in words, such as 'NIFTY 09:15:42, BANKNIFTY failed: HTTP 403'."""
    parts = []
    for symbol, entry in run["indices"].items():
        time, problem = (entry["chain_time"] or "")[11:19], (entry["problem"] or "").replace("|", "/")
        parts.append({
            OK: f"{symbol} {time}", PARTIAL: f"{symbol} {time} (partial, {problem})",
            FAILED: f"{symbol} failed: {problem}",
            OLD: f"{symbol} old chain from {(entry['chain_time'] or '')[:10]} {time}",
        }[entry["status"]])  # fmt: skip
    return ", ".join(parts)


def verdict(run: dict) -> str:
    if not run["ok"]:
        return "missed"
    return "partial" if any(entry["status"] == PARTIAL for entry in run["indices"].values()) else "worked"


def _day(folder: Path, day: date) -> Path:
    return folder / "runs" / day.isoformat()
