"""CVEs in the news: a long range must not push the medium and high CVEs out of the list."""

from datetime import UTC, datetime, timedelta

from cybernews import insights

NOW = datetime(2026, 12, 20, tzinfo=UTC)


def row(i, score, mentions=1, kev=False, age_days=30, ransomware=None):
    return {"cve": f"CVE-2026-{i}", "cvss_score": score, "mentions": mentions, "in_kev": kev,
            "ransomware_use": ransomware, "first_seen": NOW - timedelta(days=age_days), "last_seen": NOW}


def test_every_severity_keeps_places_in_a_long_range():
    rows = [row(i, 9.8) for i in range(1000)] + [row(2000 + i, 7.5) for i in range(40)] \
        + [row(3000 + i, 5.0) for i in range(30)] + [row(4000, None)]
    sent = insights.shortlist(rows)
    by_lane = [insights.cve_lane(r) for r in sent]
    assert by_lane.count("high") == 40
    assert by_lane.count("rest") == 31  # medium, low and not scored yet
    assert len(sent) < 400


def test_the_most_reported_cves_are_kept():
    rows = [row(i, 5.0) for i in range(500)] + [row(9999, 4.1, mentions=12)]
    assert insights.shortlist(rows)[0]["cve"] == "CVE-2026-9999"


def test_lanes_follow_exploitation_then_score():
    assert [insights.cve_lane(r) for r in (row(1, 5.0, kev=True), row(2, 9.0), row(3, 8.9), row(4, 6.9), row(5, None))] \
        == ["kev", "crit", "high", "rest", "rest"]


def test_counts_cover_every_cve_not_only_those_sent():
    rows = [row(i, 9.8) for i in range(1000)] + [row(1001, 5.0, kev=True, ransomware="Known", age_days=1)]
    assert insights.cve_counts(rows, NOW) == {"kev": 1, "crit": 1000, "high": 0, "rest": 0, "ransomware": 1, "new": 1}


def test_a_restarted_api_does_not_serve_answers_from_before_an_upgrade(monkeypatch):
    from fastapi.testclient import TestClient

    from cybernews import api

    class Pool:
        def close(self):
            pass

    bumps = []
    monkeypatch.setattr(api.db, "pool", Pool)
    monkeypatch.setattr(api.cache, "bump_data_version", lambda: bumps.append(1))
    with TestClient(api.app):
        assert bumps == [1]


def test_the_api_starts_without_redis(monkeypatch):
    import redis
    from fastapi.testclient import TestClient

    from cybernews import api

    class Pool:
        def close(self):
            pass

    def down():
        raise redis.ConnectionError("down")

    monkeypatch.setattr(api.db, "pool", Pool)
    monkeypatch.setattr(api.cache, "bump_data_version", down)
    with TestClient(api.app) as client:
        assert client.get("/healthz").status_code == 200
