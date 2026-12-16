from datetime import datetime, timedelta, timezone

from cybernews.cache import backoff_delay
from cybernews.classify import severity
from cybernews.collector import backoff_until, is_due, next_boundary
from cybernews.nvd import parse

UTC = timezone.utc


def test_hourly_schedule_aligns_to_top_of_hour():
    assert next_boundary(datetime(2026, 12, 3, 9, 0, 1, tzinfo=UTC), 60) == datetime(2026, 12, 3, 10, tzinfo=UTC)
    assert next_boundary(datetime(2026, 12, 3, 9, 59, 59, tzinfo=UTC), 60) == datetime(2026, 12, 3, 10, tzinfo=UTC)
    # exactly on a boundary -> the following one (the current run already happened)
    assert next_boundary(datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC), 60) == datetime(2026, 12, 3, 11, tzinfo=UTC)
    assert next_boundary(datetime(2026, 12, 3, 23, 30, tzinfo=UTC), 60) == datetime(2026, 12, 4, 0, tzinfo=UTC)
    assert next_boundary(datetime(2026, 12, 3, 9, 10, tzinfo=UTC), 120) == datetime(2026, 12, 3, 10, tzinfo=UTC)


def test_source_backoff_is_exponential_and_capped():
    now = datetime(2026, 12, 3, tzinfo=UTC)
    assert backoff_until(now, 1, 60) is None          # transient: retry next cycle
    assert backoff_until(now, 2, 60) is None
    assert backoff_until(now, 3, 60) == now + timedelta(hours=2)
    assert backoff_until(now, 4, 60) == now + timedelta(hours=4)
    assert backoff_until(now, 20, 60) == now + timedelta(hours=24)  # cap
    assert backoff_until(now, 3, 1440) == now + timedelta(hours=23)  # daily: retried at the next day's run


def test_retry_delay_honours_retry_after_and_jitters():
    assert backoff_delay(1, "7") == 7
    assert backoff_delay(1, "9999") == 60              # capped
    for attempt in (1, 2, 3):
        assert 0 <= backoff_delay(attempt) <= 2 * 2 ** (attempt - 1)


def test_severity_rules():
    assert severity(4, kev_hits=1) == "critical"         # actively exploited
    assert severity(4, max_cvss=9.8) == "critical"
    assert severity(8.5) == "high"
    assert severity(4, max_cvss=7.5) == "high"
    assert severity(6) == "medium"
    assert severity(3) == "low"


def test_nvd_parse_prefers_primary_and_newest_cvss():
    payload = {"vulnerabilities": [{"cve": {
        "id": "CVE-2026-1", "vulnStatus": "Analyzed", "published": "2026-11-01T00:00:00.000",
        "lastModified": "2026-11-02T00:00:00.000",
        "descriptions": [{"lang": "es", "value": "x"}, {"lang": "en", "value": "Buffer overflow"}],
        "metrics": {
            "cvssMetricV31": [
                {"type": "Secondary", "cvssData": {"baseScore": 5.0, "baseSeverity": "MEDIUM", "version": "3.1"}},
                {"type": "Primary", "cvssData": {"baseScore": 9.8, "baseSeverity": "CRITICAL", "version": "3.1",
                                                 "vectorString": "CVSS:3.1/AV:N"}}],
            "cvssMetricV2": [{"type": "Primary", "cvssData": {"baseScore": 7.5, "version": "2.0"}, "baseSeverity": "HIGH"}],
        }}}]}
    row = parse("CVE-2026-1", payload)
    assert row["cvss_score"] == 9.8 and row["severity"] == "CRITICAL" and row["cvss_version"] == "3.1"
    assert row["description"] == "Buffer overflow"
    assert parse("CVE-2026-2", {"vulnerabilities": []})["nvd_status"] == "NOT_FOUND"


def test_dates_written_in_text():
    from cybernews.fetchers.html import date_in_text
    assert date_in_text("Published date: 22 November 2026, 7:24 am") == datetime(2026, 11, 22, tzinfo=UTC)
    assert date_in_text("TVN-202611-0001 2026/11/03") == datetime(2026, 11, 3, tzinfo=UTC)
    assert date_in_text("公告 2026年11月5日") == datetime(2026, 11, 5, tzinfo=UTC)
    assert date_in_text("no date here") is None


def test_feed_dates_in_us_format_with_narrow_nbsp():
    from cybernews.fetchers.feed import parse_date
    assert parse_date("12/1/2026 11:49:00 AM") == datetime(2026, 12, 1, 11, 49, tzinfo=UTC)
    assert parse_date("Thu, 03 Dec 2026 02:57:35 +0000") == datetime(2026, 12, 3, 2, 57, 35, tzinfo=UTC)
    assert parse_date("garbage") is None


def test_every_hours_runs_once_per_cycle():
    from types import SimpleNamespace
    hourly = SimpleNamespace(id="tw-ithome", every_hours=1)
    six = SimpleNamespace(id="ke-media", every_hours=6)
    day = [datetime(2026, 12, 3, h, 5, tzinfo=UTC) for h in range(24)]
    assert all(is_due(hourly, t) for t in day)
    assert sum(is_due(six, t) for t in day) == 4       # every 6 h, at a fixed slot
    midnight = datetime(2026, 12, 3, 0, 1, tzinfo=UTC)
    assert is_due(six, midnight, 1440) and is_due(hourly, midnight, 1440)  # daily runs fetch every source


def test_every_source_country_has_a_name_and_region():
    from cybernews import config
    from cybernews.countries import COUNTRY_NAMES, REGIONS
    for s in config.load_sources([]):
        assert s.country in REGIONS and s.country in COUNTRY_NAMES, s.id


def test_backfill_explicit_ranges_replace_days_back():
    from datetime import date

    import pytest

    from cybernews.collector import backfill_windows, parse_range
    assert parse_range("2026-12-03:2026-12-07") == (date(2026, 12, 3), date(2026, 12, 7))
    with pytest.raises(ValueError):
        parse_range("2026-12-07:2026-12-03")
    with pytest.raises(ValueError):
        parse_range("2026-12-03")
    today = date(2026, 12, 16)
    # Google's after:/before: are exclusive: widen each range by a day on both sides, oldest first
    got = backfill_windows(today, 90, 30, [parse_range("2026-12-11:2026-12-16"), parse_range("2026-12-03:2026-12-07")])
    assert got == [(date(2026, 12, 2), date(2026, 12, 8)), (date(2026, 12, 10), date(2026, 12, 17))]
    # without ranges: unchanged days-back windows ending tomorrow
    assert backfill_windows(today, 10, 30) == [(date(2026, 12, 7), date(2026, 12, 17))]
