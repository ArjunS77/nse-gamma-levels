"""What the laptop's scheduled runs need: staying awake, waiting for the network, and not waking on holidays.

`python -m gex.laptop` prints the next weekday holidays, for laptop/schedule.ps1.
"""

from __future__ import annotations

import os
import socket
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path

from .clock import MarketCalendar, now_ist
from .config import ROOT, load_config
from .nse_client import NSEClient
from .reference import market_calendar

SKIPS = ROOT / "output" / "wake_skips.txt"  # the holidays the schedule leaves out, written by schedule.ps1
ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


def stay_awake() -> None:
    """Windows can sleep again two minutes after a scheduled wake-up. This stops it until the run ends."""
    if os.name == "nt":
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)


def wait_for_network(seconds: float = 120, sleep=time.sleep, connect=socket.create_connection) -> bool:
    """Wi-Fi takes a few seconds to come back after sleep."""
    for _ in range(int(seconds / 5)):
        try:
            connect(("www.nseindia.com", 443), timeout=5).close()
            return True
        except OSError:
            sleep(5)
    return False


def next_holidays(calendar: MarketCalendar, today: date, count: int = 2) -> list[date]:
    """The next holidays that fall on a weekday, today included. A task can hold triggers for only a few."""
    return sorted(day for day in calendar.holidays if day >= today and day.weekday() < 5)[:count]


def update_wakeups(calendar: MarketCalendar, today: date, skips: Path = SKIPS, run=subprocess.run) -> bool:
    """Rebuild the schedule if NSE's holiday list no longer matches the one it was built with."""
    wanted = [day.isoformat() for day in next_holidays(calendar, today)]
    built = skips.read_text().replace(",", " ").split() if skips.exists() else []
    if wanted == [day for day in built if day >= today.isoformat()]:
        return False
    script = ROOT / "laptop" / "schedule.ps1"
    done = run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "refresh"],
        capture_output=True, text=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )  # fmt: skip
    print(f"Wake-up times: {(done.stdout or done.stderr).strip()}")
    return True


if __name__ == "__main__":
    settings = load_config()
    found, _ = market_calendar(settings, NSEClient(settings))
    print(",".join(day.isoformat() for day in next_holidays(found, now_ist().date())))
