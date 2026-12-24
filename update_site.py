"""Refreshes the website's data. Run by GitHub Actions or by the laptop schedule."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from gex import alerts, archive, laptop, runlog
from gex.clock import MarketCalendar, now_ist
from gex.config import ROOT, Config, load_config
from gex.nse_client import NSEClient
from gex.publish import PublishError, discard, publish, sync
from gex.reference import market_calendar
from gex.site_data import read_json, should_run, update


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh the GEX website's data files.")
    parser.add_argument("--force", action="store_true", help="run even when the market is closed")
    parser.add_argument("--out", type=Path, default=ROOT / "site" / "data", help="where to write the JSON")
    parser.add_argument("--push", action="store_true", help="also pull and push: the data, the chains and the run log")
    parser.add_argument("--log", type=Path, help="write messages to this file instead of the screen")
    parser.add_argument("--scheduled", action="store_true", help="started by the laptop's schedule")
    args = parser.parse_args()
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(args.log, "a", encoding="utf-8", buffering=1)
        print(f"--- {now_ist():%Y-%m-%d %H:%M:%S} IST")
    if args.scheduled:
        laptop.stay_awake()
        if not laptop.wait_for_network():
            print("There is no network yet. Trying anyway.")

    config = load_config()
    client = NSEClient(config)
    # The last published holiday list is the backup if NSE's cannot be read.
    published = read_json(args.out / "latest.json", {}).get("market", {}).get("holidays", [])
    config.extra_holidays |= {date.fromisoformat(day) for day in published}
    calendar, warning = market_calendar(config, client)
    if warning and not published:
        print(warning)
    today = now_ist().date()
    if not any(day.year == today.year for day in calendar.holidays):
        print(f"No {today.year} holidays are known yet, so every weekday counts as a trading day.")
    try:
        return run(args, config, client, calendar)
    finally:
        if args.scheduled:
            laptop.update_wakeups(calendar, today)


def run(args: argparse.Namespace, config: Config, client: NSEClient, calendar: MarketCalendar) -> int:
    started = now_ist()
    trading = calendar.is_trading_day(started.date()) and started.time() >= calendar.open
    fetch = args.force or should_run(calendar, started)
    if not trading and not args.force:
        why = "before the open" if calendar.is_trading_day(started.date()) else "not a trading day"
        print(f"{started:%a %d-%b-%Y %H:%M} IST is {why}. Nothing to do.")
        return 0
    status, results = 0, {}
    synced = saving = False
    if args.push:
        synced = _try("The website's data could not be brought up to date", sync)
        saving = _try("The saved chains could not be brought up to date", archive.attach, config.chains_dir, ROOT)
        status = 0 if synced and saving else 1
    if fetch:
        updated = update(config, client, calendar, args.out, results=results)
        if not updated:
            print("No index could be updated.", file=sys.stderr)
        if synced and updated:
            message = f"Levels at {now_ist():%d %b %Y %H:%M} IST"
            if _try("The website was not updated", lambda: print(publish(message))):
                _tell_workflow("updated=true")
            else:
                status = 1
        elif args.push and not synced:
            discard()
    if trading and fetch:
        entry = runlog.record(config.chains_dir, started, now_ist(), runlog.source(args.force), results, config)
        print(f"Slot {entry['slot']}: {'worked' if entry['ok'] else 'missed'}. {runlog.describe(entry)}")
        if not entry["ok"] and alerts.on_github():
            print(f"::warning::{runlog.describe(entry)}")
        elif not entry["ok"]:
            status = 1
    if args.push:
        status = max(status, save_chains(config, calendar))
    return status


def save_chains(config: Config, calendar: MarketCalendar) -> int:
    """Send the chains and the run log to their branch, and report updates missed twice in a row."""

    def prepare() -> None:
        now = now_ist()
        send, channel = (alerts.open_issue, "issue") if alerts.on_github() else (alerts.notify, "laptop")
        for title in alerts.check(config.chains_dir, calendar, now, config, send, channel):
            print(f"Alert sent. {title}")
        if alerts.on_github() and calendar.is_trading_day(now.date()):
            due, lost = runlog.missed(config.chains_dir, now.date(), now, config)
            if due and due[-1] not in lost and alerts.close_issues(f"Updates are working again, at {due[-1]}."):
                print("Alert closed.")
        runlog.write_log(config.chains_dir, calendar, now, config)

    message = f"Chains at {now_ist():%d %b %Y %H:%M} IST"
    saved = _try(
        "The chains are only on this computer for now",
        lambda: print(archive.publish(config.chains_dir, message, prepare)),
    )
    return 0 if saved else 1


def _try(problem: str, action, *values) -> bool:
    """Git trouble in one place must not stop the rest of the run."""
    try:
        action(*values)
        return True
    except PublishError as error:
        print(f"{problem}: {error}", file=sys.stderr)
        return False


def _tell_workflow(line: str) -> None:
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")


if __name__ == "__main__":
    sys.exit(main())
