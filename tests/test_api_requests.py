"""Request handling in the API: odd filter values, the response cache during a collection, the proxy's rate limit."""
import re
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cybernews import api, insights

NGINX = Path(__file__).resolve().parent.parent / "deploy/nginx/default.conf"


class FakeRedis:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k)

    def set(self, k, v, ex=None):
        self.d[k] = v if isinstance(v, bytes) else str(v).encode()

    def incr(self, k):
        self.d[k] = str(int(self.d.get(k, b"0")) + 1).encode()


@pytest.fixture
def client(monkeypatch):
    @contextmanager
    def no_db():
        yield None

    redis = FakeRedis()
    monkeypatch.setattr(api.db, "conn", no_db)
    monkeypatch.setattr(api.cache, "client", lambda: redis)
    return TestClient(api.app, raise_server_exceptions=False)


@pytest.mark.parametrize("path", ["/api/articles?q=a%00b", "/api/timeline?country=JP%00", "/api/cves?cve=%00"])
def test_null_character_in_a_filter_is_a_400(client, monkeypatch, path):
    def query(c, p):  # what PostgreSQL does with one
        raise RuntimeError("PostgreSQL text fields cannot contain NUL (0x00) bytes")

    monkeypatch.setattr(api, "ENDPOINTS", dict.fromkeys(api.ENDPOINTS, query))
    assert client.get(path).status_code == 400


@pytest.mark.parametrize("path, module_fn", [("/api/overview", None), ("/api/meta", "meta"), ("/api/article/1", "article")])
def test_answer_computed_before_a_collection_ends_is_not_cached_as_new(client, monkeypatch, path, module_fn):
    """The query reads old rows, the run finishes and bumps the version, then the answer is stored."""
    answers = iter([{"v": "old"}, {"v": "new"}])
    bump = iter([True, False])

    def query(*_):
        out = next(answers)
        if next(bump):
            api.cache.bump_data_version()
        return out

    if module_fn:
        monkeypatch.setattr(api.insights, module_fn, query)
    else:
        monkeypatch.setitem(api.ENDPOINTS, "overview", query)
    assert client.get(path).json() == {"v": "old"}
    assert client.get(path).json() == {"v": "new"}
    assert client.get(path).json() == {"v": "new"}  # and that one is served from the cache


@pytest.mark.parametrize("params", [{"cve": "cve-2026-1234"}, {"entity": "tsmc"}, {"company": "tsmc"}, {"q": "TSMC"},
                                    {"actor": insights.actor_list()[0]["id"]}])
def test_array_filters_use_an_operator_the_gin_indexes_serve(params):
    """`value = ANY(column)` can't use a GIN index; `column @> ARRAY[value]` can."""
    where, _ = insights._filters(params)
    assert "= ANY(a.cves)" not in where and "= ANY(a.entities)" not in where and "= ANY(a.actors)" not in where
    assert re.search(r"a\.(cves|entities|actors) @> ARRAY\[%s\]::text\[\]", where)


def test_nginx_limits_the_request_rate_per_client():
    conf = NGINX.read_text()
    zone = re.search(r"limit_req_zone \$binary_remote_addr zone=(\w+):", conf)
    assert zone, "no rate limit zone"
    api_block = conf[conf.index("location /api/"):]
    api_block = api_block[:api_block.index("\n    }")]
    assert f"limit_req zone={zone[1]}" in api_block
    assert "limit_req_status 429" in conf
