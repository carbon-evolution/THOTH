"""One collection run end to end, with the network and the database replaced (#58, #59)."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from cybernews import cache, collector, db
from cybernews.config import load

NOW = datetime.now(timezone.utc)


class FakeConn:
    """Accepts every statement; a savepoint (`transaction`) lets exceptions through, like psycopg's."""

    def execute(self, *_args):
        return []

    def commit(self):
        pass

    @contextmanager
    def transaction(self):
        yield


def item(title: str, n: int = 0, published: datetime | None = NOW) -> dict:
    return {"url": f"https://news.example/{n}", "title": title, "summary": "ransomware data breach",
            "published": published, "publisher": ""}


@pytest.fixture
def run(monkeypatch):
    """run({source index: items}) collects from six RSS sources and returns (totals, rows stored, fetches logged)."""
    cfg = load()
    sources = [s for s in cfg.sources if s.enabled and s.type == "rss"][:6]
    ids = [s.id for s in sources]

    def go(feeds: dict[int, list[dict]], insert=lambda row: True):
        rows, fetches = [], []

        def insert_article(_c, row, upgrade_int=False):
            insert(row)
            rows.append(row)
            return True

        def record_fetch(_c, _run, source_id, _started, _ms, status, seen, new, error, *_rest):
            fetches.append(SimpleNamespace(source=source_id, status=status, seen=seen, new=new, error=error))

        @contextmanager
        def conn():
            yield FakeConn()

        monkeypatch.setattr(db, "conn", conn)
        monkeypatch.setattr(db, "sync_sources", lambda *_: None)
        monkeypatch.setattr(db, "insert_article", insert_article)
        monkeypatch.setattr(db, "record_fetch", record_fetch)
        monkeypatch.setattr(collector.nvd, "enrich", lambda *_: [])
        monkeypatch.setattr(collector, "make_http", lambda _cfg: SimpleNamespace(last_response=lambda: None))
        monkeypatch.setattr(cache, "bump_data_version", lambda: None)
        monkeypatch.setitem(collector.FETCHERS, "rss", lambda s, _http, _cfg: feeds.get(ids.index(s.id), []))
        return collector.run(cfg, only=ids), rows, fetches

    go.ids, go.cap = ids, cfg.settings["collector"]["max_items_per_source"]
    return go


# ---------- #58: one bad item or source never stops the run ----------
@pytest.mark.parametrize("bad", ["\x00", "\ud800"])
def test_text_postgres_cannot_store_is_cleaned(run, bad):
    dirty = item(f"Ransomware{bad} hits bank") | {"summary": f"data{bad} breach", "publisher": f"Daily{bad} News"}
    _, rows, _ = run({0: [dirty]})
    assert [(r["title"], r["summary"], r["publisher"]) for r in rows] == [
        ("Ransomware hits bank", "data breach", "Daily News")]


def test_a_link_with_a_lone_surrogate_is_skipped(run):
    _, rows, fetches = run({0: [item("Ransomware one") | {"url": "https://news.example/\ud800"}, item("Ransomware two", 2)]})
    assert [r["title"] for r in rows] == ["Ransomware two"]
    assert next(f for f in fetches if f.source == run.ids[0]).status == "ok"


def test_a_storage_error_fails_only_that_source(run):
    def insert(row):
        if "poison" in row["title"]:
            raise ValueError("cannot store \x00 this")

    feeds = {i: [item("Ransomware poison" if i == 1 else "Ransomware hits bank", i)] for i in range(6)}
    totals, rows, fetches = run(feeds, insert)
    assert len(rows) == 5 and len(fetches) == 6
    assert (totals["ok"], totals["failed"], totals["new"]) == (5, 1, 5)
    failed = [f for f in fetches if f.status == "error"]
    assert [f.source for f in failed] == [run.ids[1]]
    assert failed[0].error == "ValueError: cannot store  this"  # the log row itself must be storable too


# ---------- #59: the cap keeps the newest items and says what it cut ----------
def test_cap_holds_a_busy_patch_day(run):
    assert run.cap >= 1531  # items MSRC published on 2026-12-08


def test_cap_keeps_the_newest_items_and_logs_the_rest(run, caplog):
    old_first = [item(f"Ransomware {n}", n, NOW - timedelta(minutes=run.cap + 5 - n)) for n in range(run.cap + 5)]
    with caplog.at_level("WARNING", logger="cybernews.collector"):
        _, rows, _ = run({0: old_first})
    assert len(rows) == run.cap
    assert {r["title"] for r in rows}.isdisjoint({f"Ransomware {n}" for n in range(5)})
    cut = [r for r in caplog.records if r.getMessage() == "item cap reached, oldest items dropped"]
    assert [(r.source, r.dropped) for r in cut] == [(run.ids[0], 5)]


def test_undated_items_count_as_new():
    items = [item("old", 1, NOW - timedelta(days=2)), item("undated", 2, None), item("today", 3)]
    assert [i["title"] for i in collector.newest(items, 2)] == ["undated", "today"]
