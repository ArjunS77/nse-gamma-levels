"""The laptop's helpers: holidays to leave out, and waiting for Wi-Fi."""

from datetime import date
from types import SimpleNamespace

import pytest

from gex import laptop
from gex.clock import MarketCalendar

TODAY = date(2026, 12, 28)


@pytest.fixture
def calendar(config):
    days = {date(2026, 12, 25), date(2027, 1, 26), date(2027, 2, 27), date(2027, 3, 22), date(2027, 3, 26)}
    return MarketCalendar(config.market_open, config.market_close, days)


def test_the_next_two_weekday_holidays(calendar):
    assert laptop.next_holidays(calendar, TODAY) == [date(2027, 1, 26), date(2027, 3, 22)]  # 27 February is a Saturday
    assert laptop.next_holidays(calendar, date(2026, 12, 25))[0] == date(2026, 12, 25)


@pytest.mark.parametrize(
    "built,rebuilds",
    [("2027-01-26,2027-03-22", False), ("2026-12-25,2027-01-26,2027-03-22\n", False), ("2026-12-25", True),
     ("2027-01-14,2027-01-26", True), (None, True)],
)  # fmt: skip
def test_the_schedule_is_rebuilt_only_when_the_holidays_change(calendar, tmp_path, built, rebuilds):
    skips, calls = tmp_path / "skips.txt", []
    if built:
        skips.write_text(built)

    def run(command, **kwargs):
        calls.append(command[-1])
        return SimpleNamespace(stdout="On.", stderr="")

    assert laptop.update_wakeups(calendar, TODAY, skips, run) is rebuilds
    assert calls == (["refresh"] if rebuilds else [])


def test_waits_for_the_network():
    naps, answers = [], [OSError(), OSError(), SimpleNamespace(close=lambda: None)]

    def connect(address, timeout):
        answer = answers.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return answer

    assert laptop.wait_for_network(60, naps.append, connect) and naps == [5, 5]

    def dead(address, timeout):
        raise OSError

    assert not laptop.wait_for_network(20, naps.append, dead)
