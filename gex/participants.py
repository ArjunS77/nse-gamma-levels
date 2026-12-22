"""NSE's daily participant-wise open interest: who holds index options, long or short.

One file per trading day, published after the close. It covers index options on every
index, strike and expiry together, so it is context and not an input to GEX.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta

from .clock import MarketCalendar
from .nse_client import NSEClient, NSEError

GROUPS = ["FII", "Pro", "Client", "DII"]
COLUMNS = {
    "call_long": "OPTION INDEX CALL LONG",
    "call_short": "OPTION INDEX CALL SHORT",
    "put_long": "OPTION INDEX PUT LONG",
    "put_short": "OPTION INDEX PUT SHORT",
}


def parse(text: str) -> dict[str, dict[str, int]]:
    """{'FII': {'call_long': ..., 'call_net': ..., 'put_net': ...}, ...} in contracts."""
    rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text)) if row]
    header_at = next((i for i, row in enumerate(rows) if row[0].upper() == "CLIENT TYPE"), None)
    if header_at is None:
        raise NSEError("NSE's participant file is not in the expected layout")
    header = [cell.upper() for cell in rows[header_at]]
    where = {name: header.index(title) for name, title in COLUMNS.items()}
    found = {}
    for row in rows[header_at + 1 :]:
        if row[0] in GROUPS:
            values = {name: int(float(row[i])) for name, i in where.items()}
            values["call_net"] = values["call_long"] - values["call_short"]
            values["put_net"] = values["put_long"] - values["put_short"]
            found[row[0]] = values
    if set(found) != set(GROUPS):
        raise NSEError("NSE's participant file is missing a participant type")
    return found


def latest(client: NSEClient, calendar: MarketCalendar, now: datetime, have: dict | None) -> dict | None:
    """The newest day available, reusing `have` when nothing newer can exist or be read."""
    day, tries = now.date(), 0
    if now.time() < calendar.close:
        day -= timedelta(days=1)
    while tries < 4:
        if calendar.is_trading_day(day):
            if have and have["date"] >= day.isoformat():
                return have
            tries += 1
            try:
                return {"date": day.isoformat(), "groups": parse(client.participant_oi(day))}
            except (NSEError, ValueError):
                pass  # not published yet, or a closure missing from the holiday list
        day -= timedelta(days=1)
    return have
