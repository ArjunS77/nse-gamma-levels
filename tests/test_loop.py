"""Loop timing on a fake clock, and the log file."""

from datetime import date, datetime, time, timedelta

import pytest

from gex.clock import IST, MarketCalendar
from gex.loop import run_loop
from gex.report import LEVEL_FIELDS, append_rows

CALENDAR = MarketCalendar(time(9, 15), time(15, 30), {date(2026, 12, 25)})


def simulate(start, job_seconds=20, **kwargs):
    clock, runs, said = [start], [], []

    def job():
        runs.append(clock[0])
        clock[0] += timedelta(seconds=job_seconds)

    def sleep(seconds):
        assert seconds > 0
        clock[0] += timedelta(seconds=seconds)

    run_loop(job, CALENDAR, kwargs.pop("minutes", 5), now=lambda: clock[0], sleep=sleep, say=said.append, **kwargs)
    return runs, said


def test_full_day_runs_every_five_minutes():
    runs, _ = simulate(datetime(2026, 12, 23, 8, 0, tzinfo=IST))
    assert len(runs) == 75
    assert (runs[0].time(), runs[1].time(), runs[-1].time()) == (time(9, 15), time(9, 20), time(15, 25))


def test_midday_start_runs_now_then_on_the_grid():
    runs, _ = simulate(datetime(2026, 12, 23, 11, 2, tzinfo=IST), max_runs=3)
    assert [r.time() for r in runs] == [time(11, 2), time(11, 5), time(11, 10)]


@pytest.mark.parametrize("day,hour", [(25, 11), (26, 11), (23, 16)])  # holiday, Saturday, after close
def test_does_not_run_when_closed(day, hour):
    runs, said = simulate(datetime(2026, 12, day, hour, tzinfo=IST))
    assert runs == [] and "closed" in said[0]


def test_last_market_moment():
    monday_morning = datetime(2026, 12, 28, 8, 0, tzinfo=IST)  # Friday the 25th is a holiday
    assert CALENDAR.last_market_moment(monday_morning) == datetime(2026, 12, 24, 15, 30, tzinfo=IST)


def test_log_with_older_columns_is_kept_and_a_new_one_started(tmp_path):
    log = tmp_path / "levels_log.csv"
    log.write_text("run_time,spot\n1,2\n")
    append_rows(log, [dict.fromkeys(LEVEL_FIELDS, 1)])
    assert log.read_text().splitlines()[0] == ",".join(LEVEL_FIELDS)
    kept = list(tmp_path.glob("levels_log_until_*.csv"))
    assert len(kept) == 1 and kept[0].read_text() == "run_time,spot\n1,2\n"


def test_log_has_one_header_and_survives_a_locked_file(tmp_path, monkeypatch):
    log, row = tmp_path / "levels_log.csv", dict.fromkeys(LEVEL_FIELDS, 1)
    append_rows(log, [row])
    append_rows(log, [row])
    assert len(log.read_text().splitlines()) == 3

    import gex.report as report

    real = report._append
    monkeypatch.setattr(
        report, "_append", lambda p, r: (_ for _ in ()).throw(PermissionError()) if p == log else real(p, r)
    )
    other = append_rows(log, [row])
    assert other != log and len(other.read_text().splitlines()) == 2
