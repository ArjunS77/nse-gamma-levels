"""Command line entry point. Run `python main.py --help` for the options."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from gex import chart, report
from gex.clock import IST, now_ist
from gex.config import load_config
from gex.csv_source import CSVError
from gex.levels import analyse
from gex.loader import Request, load_chain
from gex.loop import run_loop
from gex.nse_client import NSEClient, NSEError
from gex.reference import lot_sizes_for, market_calendar


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Gamma exposure (GEX) levels for NIFTY and BANKNIFTY options.")
    p.add_argument("--symbol", nargs="+", metavar="NAME", help="indices to run (default: from config.toml)")
    p.add_argument("--expiry", default="nearest", help="nearest (default), all, or a date like 29-Dec-2026")
    p.add_argument("--list-expiries", action="store_true", help="show the available expiries and exit")
    p.add_argument("--by-expiry", action="store_true", help="show each expiry's OI and GEX, then nearest against all")
    p.add_argument("--csv", nargs="+", type=Path, metavar="FILE", help="use CSVs downloaded from NSE")
    p.add_argument("--spot", type=float, help="index level for --csv (one symbol only)")
    p.add_argument("--asof", help="when the CSV was taken, IST, like '2026-12-22 15:30'")
    p.add_argument("--rate", type=float, help="risk-free rate, like 0.065 (default: from config.toml)")
    p.add_argument("--loop", action="store_true", help="refresh during market hours and log the levels")
    p.add_argument("--interval", type=float, help="minutes between refreshes in --loop")
    p.add_argument("--max-runs", type=int, help="stop --loop after this many refreshes")
    p.add_argument("--ignore-hours", action="store_true", help="let --loop run while the market is closed")
    p.add_argument("--config", type=Path, help="another config file")
    args = p.parse_args()
    if args.loop and args.csv:
        p.error("--loop needs live data, so it cannot be used with --csv")
    if args.by_expiry:
        args.expiry = "all"
    if args.interval is not None and args.interval <= 0:
        p.error("--interval must be more than 0")
    return args


class App:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.config = load_config(args.config)
        if args.rate is not None:
            self.config.risk_free_rate = args.rate
        self.symbols = [s.upper() for s in args.symbol or self.config.symbols]
        if args.spot is not None and len(self.symbols) > 1:
            raise ValueError("--spot applies to one index. Add --symbol NIFTY or --symbol BANKNIFTY.")
        self.client = NSEClient(self.config)
        self.calendar, self.calendar_warning = market_calendar(self.config, self.client)
        self.request = Request(
            expiry=args.expiry if args.expiry in ("nearest", "all") else args.expiry.strip(),
            csv_files=args.csv,
            spot=args.spot,
            asof=datetime.fromisoformat(args.asof).replace(tzinfo=IST) if args.asof else None,
            allow_csv_fallback=not args.loop,
        )
        self.last_logged: dict[str, datetime] = {}

    def analyse_symbol(self, symbol: str):
        snapshot = load_chain(symbol, self.request, self.config, self.client, self.calendar)
        lots, warning = lot_sizes_for(self.config, self.client, symbol, snapshot.expiries)
        if warning:
            snapshot.notes.append(warning)
        return analyse(snapshot, lots, self.config)

    def analyse_all(self) -> list:
        results = []
        for symbol in self.symbols:
            try:
                results.append(self.analyse_symbol(symbol))
            except (NSEError, CSVError, ValueError, OSError) as error:
                print(f"\n{symbol} failed: {error}", file=sys.stderr)
        return results

    def _stem(self, result, run_time: datetime) -> str:
        expiries = result.snapshot.expiries
        which = f"{expiries[0]:%d%b%Y}" if len(expiries) == 1 else "all"
        return f"{result.snapshot.symbol}_{which}_{run_time:%Y%m%d_%H%M%S}"

    def run_once(self) -> bool:
        run_time, results = now_ist(), self.analyse_all()
        if not results:
            return False
        live = any(r.snapshot.source.startswith("NSE") for r in results)
        if live and not self.calendar.is_open(run_time):
            print(f"Market is closed ({run_time:%a %d-%b-%Y %H:%M} IST). Using the latest available chain.\n")
        print(report.summary_table(results))
        for result in results:
            print("\n" + (report.expiry_table(result) if self.args.by_expiry else report.strike_table(result)))
        print("\nNotes")
        for result in results:
            for note in report.notes(result):
                print(f"  - {note}")
        if self.calendar_warning:
            print(f"  - {self.calendar_warning}")

        out = self.config.output_dir
        saved = []
        for result in results:
            stem = self._stem(result, run_time)
            saved.append(report.save_strikes(result, out / f"{stem}_strikes.csv"))
            saved.append(chart.save_chart(result, out / f"{stem}.png", self.config.chart_range_pct))
        rows = [report.level_row(r, run_time, self.config.risk_free_rate) for r in results]
        saved.append(report.append_rows(out / f"levels_{run_time:%Y%m%d_%H%M%S}.csv", rows))
        print("\nSaved")
        for path in saved:
            print(f"  {path}")
        return len(results) == len(self.symbols)

    def loop_job(self) -> None:
        """One refresh: log the levels, keep the strikes, and redraw the latest chart."""
        run_time, out = now_ist(), self.config.output_dir
        for result in self.analyse_all():
            snap, lv = result.snapshot, result.levels
            prefix = f"{run_time:%H:%M:%S} {snap.symbol:<10}"
            if self.last_logged.get(snap.symbol) == snap.asof:
                print(f"{prefix} no new data since {snap.asof:%H:%M:%S}, not logged")
                continue
            if snap.asof.date() != run_time.date() and not self.args.ignore_hours:
                print(f"{prefix} NSE is still showing {snap.asof:%d-%b-%Y %H:%M}, not logged")
                continue
            self.last_logged[snap.symbol] = snap.asof
            row = report.level_row(result, run_time, self.config.risk_free_rate)
            log = report.append_rows(out / "levels_log.csv", [row])
            report.save_strikes(result, out / "loop" / f"{self._stem(result, run_time)}_strikes.csv")
            chart.save_chart(result, out / f"{snap.symbol}_latest.png", self.config.chart_range_pct)
            flip = "none" if lv.flip is None else f"{lv.flip:,.0f}"
            print(
                f"{prefix} spot {snap.spot:,.2f} | net GEX {lv.net_gex:+,.0f} Cr "
                f"| call wall {report.strike_text(lv.call_wall)} | put wall {report.strike_text(lv.put_wall)} "
                f"| max gamma {report.strike_text(lv.max_gamma)} | flip {flip} | logged to {log.name}"
            )

    def list_expiries(self) -> None:
        for symbol in self.symbols:
            dates = ", ".join(f"{e:%d-%b-%Y}" for e in self.client.expiries(symbol))
            print(f"{symbol}: {dates}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace", line_buffering=True)
    args = parse_args()
    try:
        app = App(args)
        if args.list_expiries:
            app.list_expiries()
            return 0
        if args.loop:
            minutes = args.interval or app.config.interval_minutes
            print(f"Refreshing every {minutes:g} minutes in market hours. Press Ctrl+C to stop.")
            run_loop(app.loop_job, app.calendar, minutes, args.max_runs, args.ignore_hours)
            return 0
        return 0 if app.run_once() else 1
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0
    except (NSEError, CSVError, ValueError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
