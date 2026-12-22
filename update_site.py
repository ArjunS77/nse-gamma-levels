"""Refreshes the website's data. Run by GitHub Actions or by the laptop schedule."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from gex.clock import now_ist
from gex.config import ROOT, load_config
from gex.nse_client import NSEClient
from gex.reference import market_calendar
from gex.publish import PublishError, publish, sync
from gex.site_data import read_json, should_run, update


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh the GEX website's data files.")
    parser.add_argument("--force", action="store_true", help="run even when the market is closed")
    parser.add_argument("--out", type=Path, default=ROOT / "site" / "data", help="where to write the JSON")
    parser.add_argument("--push", action="store_true", help="pull first, then commit and push the new data")
    parser.add_argument("--log", type=Path, help="write messages to this file instead of the screen")
    args = parser.parse_args()
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(args.log, "a", encoding="utf-8", buffering=1)
        print(f"--- {now_ist():%Y-%m-%d %H:%M:%S} IST")

    config = load_config()
    client = NSEClient(config)
    # The last published holiday list is the backup if NSE's cannot be read.
    published = read_json(args.out / "latest.json", {}).get("market", {}).get("holidays", [])
    config.extra_holidays |= {date.fromisoformat(day) for day in published}
    calendar, warning = market_calendar(config, client)
    if warning and not published:
        print(warning)
    moment = now_ist()
    if not args.force and not should_run(calendar, moment):
        print(f"{moment:%a %d-%b-%Y %H:%M} IST is outside market hours. Nothing to do.")
        return 0
    try:
        if args.push:
            sync()
        updated = update(config, client, calendar, args.out)
        if not updated:
            print("No index could be updated.", file=sys.stderr)
            return 1
        if args.push:
            print(publish(f"Levels at {now_ist():%d %b %Y %H:%M} IST"))
    except PublishError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
