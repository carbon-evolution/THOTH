import unittest

from cybernews import insights
from cybernews.classify import norm
from cybernews.vendors import resolve, vendors


class VendorTest(unittest.TestCase):
    def test_cpe_slug_resolves_country_and_watchlist_company(self):
        v = resolve(None, ["zyxel"])
        self.assertEqual((v["name"], v["country"], v["entity"], v["via"]), ("Zyxel", "TW", "zyxel", "NVD CPE"))
        self.assertEqual(resolve(None, ["dlink"])["entity"], "dlink")
        self.assertEqual(resolve(None, ["nuuo"])["country"], "TW")
        self.assertEqual(resolve(None, ["ahsay"])["country"], "HK")
        self.assertEqual(resolve(None, ["papercut"])["country"], "AU")

    def test_kev_vendor_names(self):
        self.assertEqual(resolve("Soliton Systems K.K")["country"], "JP")
        self.assertEqual(resolve("SolarView")["name"], "Contec")
        self.assertEqual(resolve("Dasan")["country"], "KR")
        self.assertEqual(resolve("Kingsoft")["country"], "CN")
        self.assertEqual(resolve("Samsung Mobile")["entity"], "samsung-electronics")

    def test_description_aliases(self):
        self.assertEqual(resolve(description="A flaw in Kingsoft WPS Office for Windows")["country"], "CN")
        # the more specific vendor wins when two names start at the same place
        self.assertEqual(resolve(description="Hitachi Energy RTU500 series")["entity"], "hitachi-energy")
        self.assertEqual(resolve(description="Hitachi Ops Center")["entity"], "hitachi")
        # short or common words are deliberately not aliases
        self.assertEqual(resolve(description="The TVT channel reported an issue")["country"], "")
        self.assertEqual(resolve(titles=["舊金山發生資安事件"])["country"], "")

    def test_entities_exist_and_keys_are_unique(self):
        ids = {e["id"] for e in insights.watchlist()}
        owner: dict[str, str] = {}
        for v in vendors():
            if v["entity"]:
                self.assertIn(v["entity"], ids, v["name"])
            self.assertTrue(v["country"], v["name"])
            for k in [v["name"], *v["cpe"], *v["aliases"]]:
                key = norm(k).replace(" ", "")
                self.assertEqual(owner.setdefault(key, v["name"]), v["name"], f"{k!r} is used by two vendors")


class CountryFilterTest(unittest.TestCase):
    def test_outlet_country_only_by_default(self):
        where, args = insights._filters({"country": "JP", "days": "90"})
        self.assertIn("a.country = ANY(%s)", where)
        self.assertNotIn("a.entities &&", where)
        self.assertIn(["JP"], args)

    def test_companies_based_there_are_included_on_request(self):
        where, args = insights._filters({"country": "JP", "days": "90", "kind": "news"}, companies=True)
        self.assertIn("(a.country = ANY(%s) OR a.entities && %s::text[])", where)
        self.assertIn("a.kind = ANY(%s)", where)
        ids = args[args.index(["JP"]) + 1]
        places = {e["id"]: {e["country"], *e["operating"]} for e in insights.watchlist()}
        self.assertIn("sony", ids)
        self.assertIn("tsmc", ids)  # based in TW, operating in JP
        self.assertTrue(all("JP" in places[i] for i in ids))
        self.assertEqual(where.count("%s"), len(args))

    def test_region_uses_companies_based_in_the_region(self):
        where, args = insights._filters({"region": "APAC"}, companies=True)
        self.assertIn("(a.region = ANY(%s) OR a.entities && %s::text[])", where)
        ids = args[args.index(["APAC"]) + 1]
        self.assertIn("foxconn", ids)
        self.assertNotIn("siemens", ids)

    def test_no_place_filter_no_company_clause(self):
        where, _ = insights._filters({"days": "7"}, companies=True)
        self.assertNotIn("entities", where)

    def test_via_company_label(self):
        via = insights._via_company({"country": "JP"})
        self.assertEqual(via({"country": "US", "region": "Americas", "entities": ["foxconn", "sony"]}), "Sony")
        self.assertEqual(via({"country": "JP", "region": "APAC", "entities": ["sony"]}), "")
        self.assertEqual(insights._via_company({})({"country": "US", "region": "Americas", "entities": ["sony"]}), "")


if __name__ == "__main__":
    unittest.main()


def test_store_skips_overlong_urls():
    # a Google News redirect longer than the btree row limit must be skipped, not abort the whole run
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from cybernews import collector

    class C:
        calls = 0

    now = datetime.now(timezone.utc)
    src = SimpleNamespace(id="t", name="t", country="TW", region="APAC", language="en", kind="news",
                          priority=2, needs_filter=False)
    item = {"url": "https://news.google.com/rss/articles/" + "A" * 3000, "title": "Company hit by ransomware",
            "summary": "", "published": now}
    orig = collector.db.insert_article
    collector.db.insert_article = lambda c, row: (setattr(C, "calls", C.calls + 1) or True)
    try:
        clf = SimpleNamespace(classify=lambda t, s: SimpleNamespace(relevant=True, categories=[], keywords=[], cves=[]))
        ents = SimpleNamespace(find=lambda t, s: [])
        orig_score = collector._score_row
        collector._score_row = lambda *a: (1.0, "low")
        try:
            new, kept = collector._store(None, src, [item], clf, ents, set(), {}, now - timedelta(days=1), now)
        finally:
            collector._score_row = orig_score
    finally:
        collector.db.insert_article = orig
    assert (new, kept, C.calls) == (0, 0, 0)


def test_tls_context_adds_vetted_intermediates_and_keeps_verification():
    import ssl

    from cybernews import cache
    ctx = cache.tls_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    subjects = {dict(x[0] for x in c["subject"]).get("commonName") for c in ctx.get_ca_certs()}
    assert "SSL.com TLS Issuing RSA CA R1" in subjects  # config/ca/ (egcert.eg omits it)


def test_html_dates_in_french():
    from cybernews.fetchers.html import date_in_text
    assert date_in_text("Publié | 05 décembre 2026 | En savoir plus").strftime("%Y-%m-%d") == "2026-12-05"
    assert date_in_text("1er août 2025").strftime("%Y-%m-%d") == "2025-08-01"
    assert date_in_text("12 fevrier 2026").month == 2


def test_browser_user_agent_only_when_a_source_asks():
    from cybernews.cache import BROWSER_UA, source_headers
    from cybernews.config import Source
    base = dict(id="x", name="x", country="AE", language="en", priority=3, kind="news", type="rss")
    assert source_headers(Source(**base)) is None
    assert source_headers(Source(**base, browser_ua=True)) == {"User-Agent": BROWSER_UA}


def test_product_and_forecast_headlines_are_not_incidents():
    from cybernews.insights import NOT_INCIDENT
    assert NOT_INCIDENT.search("日立、サイバー攻撃の全体像とリスクを自動可視化する技術を開発")
    assert NOT_INCIDENT.search("入围名单揭晓｜腾讯视频火龙AIGC黑客松大赛即将开启")
    assert NOT_INCIDENT.search("AIでサイバー攻撃が「誰でもできる」時代に - NECが予測する2027年の4つの脅威")
    assert NOT_INCIDENT.search("[보안칼럼] 양자내성암호 시대, 대한민국 인증서 경쟁력 주목해야")
    assert not NOT_INCIDENT.search("Keio launches investigation after ransomware attack")
    assert not NOT_INCIDENT.search("京王電鉄にランサムウェア攻撃、個人情報が漏えいした可能性")


def test_watchlist_excludes_platform_and_place_lookalikes():
    from cybernews.classify import EntityMatcher
    from cybernews.insights import watchlist
    m = EntityMatcher(watchlist())
    assert "naver" not in m.find("삼성증권, 개인정보 유출 3927명 추가 확인 : 네이버 블로그")
    assert "ntt" not in m.find("Pemuda 19 Tahun Asal NTT Temukan Celah Keamanan Software NASA")
    assert "ntt" in m.find("NTTスマイルエナジーへのサイバー攻撃")
    assert "keio" in m.find("京王電鉄にランサムウェア攻撃")
    assert "ph-sss" not in m.find("独自ランク最上位SSSのKDDI")


def test_victim_wording():
    from cybernews.insights import VICTIM
    for t in ("京王電鉄にランサムウェア攻撃", "中華電信遭駭客利用AI攻擊", "NH투자증권도 해킹 피해…5102명 정보 유출",
              "Woolworths discloses data breach", "Toyota Indonesia Akui Kebocoran Data", "Cyberangriff auf Roche"):
        assert VICTIM.search(t), t
    for t in ('김진휘 네이버클라우드 전무 "AI 해킹은 사이버 팬데믹"', "PC 해킹돼도 못 들어간다…네이버 개발자가 서버에 보안키 꽂는 이유"):
        assert not VICTIM.search(t), t


def test_vendor_product_flaws_are_not_incidents_at_the_vendor():
    from cybernews.insights import PRODUCT_FLAW, _vendor_entities
    assert "check-point" in _vendor_entities()
    assert PRODUCT_FLAW.search("Hackers Exploit Rejetto HFS to Target Check Point Servers as CISA Flags Two Flaws")
    assert PRODUCT_FLAW.search("Хакеры захватили 24 сервера Check Point в 17 странах")
    assert not PRODUCT_FLAW.search("Check Point confirms breach of internal systems")


def test_watchlist_subregion_and_sanctions_screening():
    from cybernews.config import load_watchlist
    from cybernews.countries import SUBREGIONS
    ents = {e["id"]: e for e in load_watchlist()}
    assert ents["bank-sepah"]["sanctions"] is True and ents["bank-sepah"]["subregion"] == "West Asia"
    assert ents["aramco"]["sanctions"] is False and ents["aramco"]["subregion"] == "Gulf (GCC)"
    assert ents["tsmc"]["subregion"] == "" and ents["tsmc"]["sanctions"] is False
    codes = [c for cs in SUBREGIONS.values() for c in cs]
    assert len(codes) == len(set(codes))  # a country belongs to one subregion


def test_sanctions_override_in_watchlist(tmp_path, monkeypatch):
    from cybernews import config
    (tmp_path / "watchlist.toml").write_text(
        '[[entity]]\nid = "x"\nname = "X"\naliases = ["X Corp"]\ncountry = "IR"\nsanctions = false\n'
        '[[entity]]\nid = "y"\nname = "Y"\naliases = ["Y Corp"]\ncountry = "JP"\nsanctions = true\n', encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG", tmp_path)
    errors: list[str] = []
    got = {e["id"]: e["sanctions"] for e in config.load_watchlist(errors)}
    assert got == {"x": False, "y": True} and errors == []


def test_political_regions_and_operating_countries():
    from cybernews import config
    from cybernews.insights import in_place, places_of
    ents = {e["id"]: e for e in config.load_watchlist([])}
    assert ents["aramco"]["political_regions"] == ["GCC", "Arab League"]
    assert ents["toyota"]["political_regions"] == ["Quad"] and ents["dbs"]["political_regions"] == ["ASEAN"]
    zain = ents["zain"]
    assert zain["country"] == "KW" and "SA" in zain["operating"] and "KW" not in zain["operating"]
    assert places_of(zain)[0] == "KW"
    assert in_place(zain, {"SA"}) and in_place(zain, {"KW"}) and not in_place(zain, {"TW"})
    assert not in_place(ents["zain-ksa"], {"KW"})  # subsidiaries stay separate: no operating list inherited


def test_operating_must_be_known_codes(tmp_path, monkeypatch):
    from cybernews import config
    (tmp_path / "watchlist.toml").write_text(
        '[[entity]]\nid = "x"\nname = "X"\naliases = ["X Corp"]\ncountry = "SA"\noperating = ["XX"]\n', encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG", tmp_path)
    errors: list[str] = []
    assert config.load_watchlist(errors)[0]["operating"] == []
    assert any("operating" in e for e in errors)


def test_leak_site_posts_and_listed_company_disclosures():
    from cybernews.classify import EntityMatcher
    from cybernews.collector import make_classifier
    from cybernews.config import load
    from cybernews.insights import DISCLOSED, VICTIM, watchlist
    clf = make_classifier(load())
    post = "🏴‍☠️ Soulgroup has just published a new victim : Turkish Airlines Business Class Services"
    assert "ransomware" in clf.classify(post).categories
    assert VICTIM.search(post)
    assert DISCLOSED.search("Fakeeh Care reports hospital cybersecurity breach")
    assert not DISCLOSED.search("Fakeeh Care opens new hospital wing")
    m = EntityMatcher(watchlist())
    assert "ae-landmark-group" in m.find("Shukran members’ personal data accessed in data breach, but card details safe")
    assert "ae-landmark-group" not in m.find("Shukran! Thank you for reading")


def test_store_skips_non_http_links():
    # #42: a feed's <link>javascript:alert(1)</link> must never be stored (and so never reach an href)
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from cybernews import collector

    stored = []
    now = datetime.now(timezone.utc)
    src = SimpleNamespace(id="t", name="t", country="TW", region="APAC", language="en", kind="news",
                          priority=2, needs_filter=False, type="rss")
    urls = ["javascript:alert(1)", " JaVaScRiPt:alert(1)", "data:text/html,<script>alert(1)</script>",
            "vbscript:msgbox(1)", "/relative/path", "HTTPS://x.test/ok?utm_source=a#top"]
    items = [{"url": u, "title": "Company hit by ransomware", "summary": "", "published": now} for u in urls]
    orig = collector.db.insert_article
    collector.db.insert_article = lambda c, row, upgrade_int=False: stored.append(row["url"]) or True
    orig_score = collector._score_row
    collector._score_row = lambda *a: (1.0, "low")
    try:
        clf = SimpleNamespace(classify=lambda t, s: SimpleNamespace(relevant=True, categories=[], keywords=[], cves=[]))
        ents = SimpleNamespace(find=lambda t, s: [], actors=SimpleNamespace(find=lambda t, s, c: []))
        new, kept = collector._store(None, src, items, clf, ents, set(), {}, now - timedelta(days=1), now)
    finally:
        collector._score_row = orig_score
        collector.db.insert_article = orig
    assert stored == ["https://x.test/ok"] and (new, kept) == (1, 1)


def test_rejected_link_log_shows_only_the_scheme():
    from cybernews.collector import _scheme

    assert _scheme("javascript:alert(document.cookie)") == "javascript:"
    assert _scheme("/news/1") == "(relative)"
