"""The dashboard's time range: every panel follows it, and changes are shown only against a period THOTH collected."""

from datetime import UTC, datetime, timedelta

import pytest

from cybernews import insights


class Rows(list):
    def fetchall(self):
        return self

    def fetchone(self):
        return self[0] if self else None


class Conn:
    """Answers each query by a word in it, and keeps the arguments."""

    def __init__(self, first_fetched_days_ago=400):
        self.first = datetime.now(UTC) - timedelta(days=first_fetched_days_ago)
        self.calls = []

    def execute(self, sql, args=()):
        self.calls.append((sql, args))
        if "min(fetched_at)" in sql:
            rows = [{"t": self.first}]
        elif "FROM sources" in sql:
            rows = [{"total": 1, "enabled": 1, "healthy": 1}]
        elif "FROM collection_runs" in sql:
            rows = [{"t": None}]
        elif "count(*) AS articles" in sql:
            rows = [{"articles": 900, "high_priority": 0, "critical": 0, "countries": 1}]
        elif "unnest(a.keywords)" in sql:
            rows = [{"kw": "ransomware", "n": 50}]
        elif "AS n" in sql:
            rows = [{"n": 100}]
        else:
            rows = []
        return Rows(rows)


@pytest.mark.parametrize(("days", "seconds"), [("1", 86400), ("7", 7 * 86400), ("30", 30 * 86400)])
def test_the_watchlist_follows_the_selected_range(days, seconds):
    c = Conn()
    assert insights.watch(c, {"days": days})["days"] == float(days)
    assert c.calls[0][1][-1] == seconds


def test_a_change_is_shown_when_the_previous_period_was_collected():
    c = Conn(first_fetched_days_ago=15)
    assert insights.overview(c, {"days": "7"})["previous"] == 100
    assert insights.keywords(c, {"days": "7"})["rows"][0]["prev"] == 50


def test_no_change_is_shown_against_a_time_before_thoth_collected():
    c = Conn(first_fetched_days_ago=13)
    assert insights.overview(c, {"days": "7"})["previous"] is None
    assert insights.keywords(c, {"days": "7"})["rows"][0]["prev"] is None


def test_an_empty_database_has_no_change():
    c = Conn()
    c.first = None
    assert insights.overview(c, {"days": "7"})["previous"] is None
