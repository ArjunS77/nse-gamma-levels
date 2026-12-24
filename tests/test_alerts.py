"""Alerts after two missed updates in a row, with GitHub replaced by a stand-in."""

from datetime import date

import pytest
import requests
from test_runlog import CALENDAR_HOLIDAYS, add, at

from gex import alerts
from gex.clock import MarketCalendar


@pytest.fixture
def calendar(config):
    return MarketCalendar(config.market_open, config.market_close, CALENDAR_HOLIDAYS)


@pytest.fixture
def check(config, calendar):
    sent = []

    def run(now, works=True, channel="issue"):
        def send(title, text):
            sent.append((title, text))
            return works

        return alerts.check(config.chains_dir, calendar, now, config, send, channel)

    run.sent = sent
    return run


def test_one_miss_is_quiet_and_the_second_is_not(config, check):
    add(config, "09:15:30")
    add(config, "09:45:30", "github-timer", nifty=None, bank=None)
    assert check(at("09:47")) == []
    add(config, "10:15:30", "github-timer", nifty=None, bank=None)
    assert check(at("10:17")) == ["NSE levels: 2 updates in a row missed on 28 Dec (09:45 to 10:15)"]
    assert "10:15 github-timer: NIFTY failed: HTTP 403" in check.sent[0][1]


def test_the_same_gap_is_reported_once_and_a_new_one_again(config, check):
    for time in ("09:15:30", "09:45:30", "10:15:30"):
        add(config, time, nifty=None, bank=None)
        check(at(time))
    assert len(check.sent) == 1
    add(config, "10:45:30")
    assert check(at("12:20")) == ["NSE levels: 2 updates in a row missed on 28 Dec (11:15 to 11:45)"]
    assert "Nothing ran at all" in check.sent[1][1]
    assert len(check(at("12:20"), channel="laptop")) == 2  # the laptop has not said anything yet


def test_a_failed_alert_is_tried_again(config, check):
    assert check(at("10:20"), works=False) == []
    assert len(check(at("10:20"))) == 1


def test_a_whole_missed_day_is_reported_on_the_next_one(config, check):
    assert check(at("09:16", date(2026, 12, 29))) == [
        "NSE levels: 14 updates in a row missed on 28 Dec (09:15 to 15:45)"
    ]


def test_holidays_weekends_and_days_before_the_log_are_quiet(config, check):
    for day in (date(2026, 12, 25), date(2026, 12, 26), date(2026, 12, 27)):
        assert check(at("17:00", day)) == []
    assert check(at("09:16")) == []


class Reply:
    def __init__(self, data=None, status=200):
        self.data, self.status = data, status

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(f"HTTP {self.status}")


class FakeGitHub:
    def __init__(self, open_issues=(), status=200):
        self.issues, self.status, self.calls = list(open_issues), status, []

    def get(self, url, **kwargs):
        return Reply([{"number": number} for number in self.issues], self.status)

    def post(self, url, json, **kwargs):
        self.calls.append((url.split("/issues")[1], json))
        return Reply(status=self.status)

    def patch(self, url, json, **kwargs):
        return self.post(url, json)


@pytest.fixture
def github(monkeypatch):
    names = {"GITHUB_REPOSITORY": "someone/repo", "GITHUB_REPOSITORY_OWNER": "someone", "GITHUB_TOKEN": "t"}
    for name, value in names.items():
        monkeypatch.setenv(name, value)


def test_an_issue_is_opened_then_added_to_then_closed(github):
    new, busy = FakeGitHub(), FakeGitHub([7])
    assert alerts.open_issue("Title", "Text", new)
    assert new.calls[0][0] == "" and new.calls[0][1]["assignees"] == ["someone"]
    assert alerts.open_issue("Title", "Text", busy) and busy.calls[0][0] == "/7/comments"
    assert alerts.close_issues("Working again", busy) == 1
    assert busy.calls[-1] == ("/7", {"state": "closed"})
    assert alerts.close_issues("Working again", new) == 0


def test_github_refusing_does_not_stop_the_run(github, capsys):
    assert alerts.open_issue("Title", "Text", FakeGitHub(status=403)) is False
    assert alerts.close_issues("Text", FakeGitHub(status=403)) == 0
    assert "could not be sent" in capsys.readouterr().out
