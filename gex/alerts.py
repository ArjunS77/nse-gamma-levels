"""Says so when two or more updates in a row are missed.

On GitHub this opens an issue assigned to the repository's owner, which GitHub emails to them, and closes it once
updates work again. On the laptop it shows a Windows notification, in case GitHub itself is not running.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from . import runlog
from .clock import MarketCalendar
from .config import Config

LABEL = "missed-updates"


def check(folder: Path, calendar: MarketCalendar, now: datetime, config: Config, send, channel: str) -> list[str]:
    """Report each new gap today or on the last trading day before it. `send(title, text)` delivers it.

    A note of each report is kept with the runs, so the same gap is reported once.
    """
    sent, day = [], now.date()
    while True:  # the last trading day before today
        day -= timedelta(days=1)
        if calendar.is_trading_day(day):
            break
    for when in (day, now.date()):
        if when < config.log_start or not calendar.is_trading_day(when):
            continue
        for gap in runlog.gaps(*runlog.missed(folder, when, now, config)):
            note = folder / "runs" / when.isoformat() / f"alert_{gap[0].replace(':', '')}_{channel}.json"
            if note.exists():
                continue
            title, text = message(folder, when, gap)
            if not send(title, text):
                continue
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text(json.dumps({"missed": gap, "sent": now.isoformat(timespec="seconds")}) + "\n", newline="\n")
            sent.append(title)
    return sent


def message(folder: Path, day: date, gap: list[str]) -> tuple[str, str]:
    tried = [run for run in runlog.runs_on(folder, day) if run["slot"] in gap]
    lines = [f"- {run['started'][11:16]} {run['source']}: {runlog.describe(run)}" for run in tried]
    title = f"NSE levels: {len(gap)} updates in a row missed on {day:%d %b} ({gap[0]} to {gap[-1]})"
    if not lines:
        lines = ["- Nothing ran at all. The laptop was off or asleep, and the outside timer did not reach GitHub."]
    return title, "\n".join(["What happened:", "", *lines])


def on_github() -> bool:
    return os.environ.get("GITHUB_ACTIONS") == "true"


def open_issue(title: str, text: str, session=requests) -> bool:
    """Open an issue, or add to the one already open. False if GitHub refused."""
    where = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/issues"
    try:
        current = _open_issues(where, session)
        if current:
            reply = session.post(f"{where}/{current[0]}/comments", json={"body": f"**{title}**\n\n{text}"}, **_with())
        else:
            owner = os.environ["GITHUB_REPOSITORY_OWNER"]
            issue = {"title": title, "body": text, "labels": [LABEL], "assignees": [owner]}
            reply = session.post(where, json=issue, **_with())
        reply.raise_for_status()
        return True
    except requests.RequestException as error:
        print(f"The alert could not be sent: {error}")
        return False


def close_issues(text: str, session=requests) -> int:
    """Close any open alert with a comment. Returns how many there were."""
    where = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/issues"
    try:
        numbers = _open_issues(where, session)
        for number in numbers:
            session.post(f"{where}/{number}/comments", json={"body": text}, **_with()).raise_for_status()
            session.patch(f"{where}/{number}", json={"state": "closed"}, **_with()).raise_for_status()
        return len(numbers)
    except requests.RequestException as error:
        print(f"The alert could not be closed: {error}")
        return 0


def _open_issues(where: str, session) -> list[int]:
    reply = session.get(where, params={"labels": LABEL, "state": "open"}, **_with())
    reply.raise_for_status()
    return [issue["number"] for issue in reply.json()]


def _with() -> dict:
    return {
        "headers": {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"},
        "timeout": 20,
    }


def notify(title: str, text: str) -> bool:
    """A Windows notification. The words go in through the environment, so they cannot run as a command."""
    script = """
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$kind = [Windows.UI.Notifications.ToastTemplateType]::ToastText02
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent($kind)
$words = $xml.GetElementsByTagName('text')
[void]$words.Item(0).AppendChild($xml.CreateTextNode($env:GEX_TITLE))
[void]$words.Item(1).AppendChild($xml.CreateTextNode($env:GEX_TEXT))
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show($toast)
"""
    if os.name != "nt":
        return False
    done = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=60,
        env=os.environ | {"GEX_TITLE": title, "GEX_TEXT": text}, creationflags=subprocess.CREATE_NO_WINDOW,
    )  # fmt: skip
    if done.returncode or done.stderr.strip():
        print(f"The notification could not be shown: {done.stderr.strip()[:300]}")
    return done.returncode == 0 and not done.stderr.strip()


if __name__ == "__main__":  # a test, from the workflow's "Only send a test alert" or on the laptop
    test = ("NSE levels: this is a test alert", "Real ones look like this and say which updates were missed.")
    if on_github():
        opened = open_issue(*test)
        time.sleep(15)  # GitHub's list of open issues takes a few seconds to include a new one
        raise SystemExit(0 if opened and close_issues("The test worked, so this is closed.") else 1)
    raise SystemExit(0 if notify(*test) else 1)
