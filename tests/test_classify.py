import unittest

from cybernews.classify import Classifier, EntityMatcher, canonical_url, story_key, web_url
from cybernews.config import load


class ClassifierTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = load()
        cls.clf = Classifier(cfg.keywords, {c.id: c.weight for c in cfg.categories})

    def test_traditional_chinese(self):
        m = self.clf.classify("中醫大附醫疑遭勒索軟體攻擊 個資外洩")
        self.assertIn("ransomware", m.categories)
        self.assertIn("breach", m.categories)
        self.assertTrue(m.relevant)

    def test_japanese_korean_german_hebrew(self):
        self.assertIn("vulnerability", self.clf.classify("Fortinet製品に脆弱性").categories)
        self.assertIn("ransomware", self.clf.classify("병원 랜섬웨어 피해").categories)
        self.assertIn("breach", self.clf.classify("Datenleck bei Krankenkasse").categories)
        self.assertIn("ransomware", self.clf.classify("מתקפת כופרה על בית חולים").categories)

    def test_acronyms_are_case_sensitive_whole_words(self):
        self.assertNotIn("ot", self.clf.classify("This is not about anything").categories)
        self.assertNotIn("identity", self.clf.classify("New spam filter launched").categories)
        self.assertIn("ot", self.clf.classify("SCADA systems at water utility hit").categories)

    def test_plc_company_suffix_is_not_a_controller(self):
        for title in ("Barclays PLC reports a data breach", "Fidelity Bank Ghana PLC lists on GSE",
                      "Inception ransomware group claims AstraZeneca PLC on its leak site",
                      "Jet2 PLC (JET2.L) | Stock Price & Latest News"):
            self.assertNotIn("ot", self.clf.classify(title).categories, title)
        for title in ("Hackers hit Rockwell PLC at a plant", "AI-Assisted Intrusions and PLC Vulnerabilities",
                      "Critical PLC flaws found", "逾2,000臺PLC遭鎖定", "ソフトウェアPLCへの攻撃", "소프트웨어 PLC 공격",
                      "Barclays PLC invests in SCADA security"):
            self.assertIn("ot", self.clf.classify(title).categories, title)

    def test_cve_extraction(self):
        m = self.clf.classify("Patch now: cve-2026-12345 exploited")
        self.assertEqual(m.cves, ["CVE-2026-12345"])
        self.assertIn("vulnerability", m.categories)

    def test_generic_business_news_is_not_relevant(self):
        self.assertFalse(self.clf.classify("Quarterly revenue rises on cloud demand").relevant)

    def test_ambiguous_words_alone_are_not_enough(self):
        self.assertFalse(self.clf.classify("統一發票冒領案 利用財政部平台漏洞").relevant)
        self.assertFalse(self.clf.classify("Troubles dépressifs : la vulnérabilité des femmes").relevant)
        self.assertTrue(self.clf.classify("駭客利用漏洞入侵醫院").relevant)

    def test_url_and_story_helpers(self):
        self.assertEqual(canonical_url("https://x.tw/a?utm_source=fb&id=3#top"), "https://x.tw/a?id=3")
        self.assertEqual(story_key("駭客攻擊！醫院 當機"), story_key("駭客攻擊 醫院當機"))


class WebUrlTest(unittest.TestCase):
    """#42: only absolute http(s) links with a host are stored and become an href."""

    def test_keeps_http_and_https(self):
        self.assertEqual(web_url("https://x.tw/a?id=3"), "https://x.tw/a?id=3")
        self.assertEqual(web_url("http://x.tw/"), "http://x.tw/")
        self.assertEqual(web_url("  HTTPS://X.tw/A  "), "https://X.tw/A")  # scheme lower-cased, the rest kept
        self.assertEqual(web_url("https://[2001:db8::1]:8443/a"), "https://[2001:db8::1]:8443/a")

    def test_rejects_other_schemes_and_tricks(self):
        for bad in ["javascript:alert(1)", "JaVaScRiPt:alert(1)", " javascript:alert(1)", "\x01javascript:alert(1)",
                    "java\tscript:alert(1)", "java\nscript:alert(1)", "jav&#x09;ascript:alert(1)",
                    "data:text/html;base64,PHNjcmlwdD4=", "vbscript:msgbox(1)", "file:///etc/passwd",
                    "ftp://x.tw/a", "mailto:a@x.tw", "//x.tw/a", "/news/1", "news/1", "", "   ",
                    "https:", "https://", "https:///a", "http:\\\\x.tw", "https://[::1/a", "https://x.tw/a\x00b",
                    "https://x.tw/\x7f", "\u00a0javascript:alert(1)"]:
            with self.subTest(url=bad):
                self.assertIsNone(web_url(bad))


if __name__ == "__main__":
    unittest.main()


class SoutheastAsiaIndiaTest(unittest.TestCase):
    """MY, ID, VN, TH, IN keyword files (Malay, Indonesian, Vietnamese, Thai, Hindi)."""

    @classmethod
    def setUpClass(cls):
        cfg = load()
        cls.clf = Classifier(cfg.keywords, {c.id: c.weight for c in cfg.categories})

    def test_new_languages_tag_cyber_headlines(self):
        cases = {
            "Hospital diserang perisian tebusan, data pesakit bocor": "ransomware",     # Malay
            "Data 6 juta NPWP diduga bocor, BSSN selidiki peretasan": "cyberattack",    # Indonesian
            "Phát hiện lỗ hổng bảo mật nghiêm trọng trên router Wi-Fi": "vulnerability", # Vietnamese
            "ตำรวจเตือนแอปดูดเงิน มัลแวร์ขโมยข้อมูลธนาคาร": "malware",                    # Thai
            "डिजिटल अरेस्ट के नाम पर साइबर ठगी, 50 लाख रुपये गंवाए": "fraud",            # Hindi
        }
        for title, cat in cases.items():
            m = self.clf.classify(title)
            self.assertIn(cat, m.categories, title)
            self.assertTrue(m.relevant, title)

    def test_new_languages_ignore_everyday_news(self):
        for title in ("Harga minyak sawit naik, petani gembira",                 # palm oil prices
                      "Giá vàng hôm nay tăng mạnh",                              # gold price
                      "ฝนตกหนักกรุงเทพฯ น้ำท่วมหลายพื้นที่",                         # Bangkok floods
                      "Polisi tangkap pelaku penipuan arisan",                   # offline fraud only
                      "बजट में किसानों के लिए नई योजना"):                            # farm budget
            self.assertFalse(self.clf.classify(title).relevant, title)

    def test_country_terms_in_english(self):
        self.assertIn("regulation", self.clf.classify("OAIC Notifiable Data Breaches report").categories)
        self.assertIn("fraud", self.clf.classify("Mumbai man loses Rs 2 crore in digital arrest scam").categories)


# ---------- watchlist entities and exchange filings ----------
def test_entity_matcher_finds_company_in_any_script():
    from cybernews.classify import EntityMatcher
    from cybernews.config import load_watchlist
    m = EntityMatcher(load_watchlist())
    assert m.find("鴻海發生資料外洩，駭客聲稱竊得55 GB敏感資料") == ["foxconn"]
    assert m.find("Foxconn confirms security breach after hackers demand $15 million") == ["foxconn"]
    assert m.find("富士康确认发生数据泄露") == ["foxconn"]
    assert "taipower" not in m.find("我買了一台電腦")          # 台電 inside 一台電腦 must not match
    assert m.find("A 1 gigabyte file was leaked") == []         # the unit is not the company


def test_watchlist_is_valid():
    from cybernews.config import load_watchlist
    errors: list[str] = []
    assert len(load_watchlist(errors)) >= 10 and errors == []


def test_mops_keeps_only_cyber_filings():
    from cybernews.fetchers.mops import parse, roc_datetime
    rows = [
        {"發言日期": "1151202", "發言時間": "181350", "公司代號": "2317", "公司名稱": "鴻海",
         "主旨 ": "有關集團部分資訊系統遭受攻擊之說明", "符合條款": "第26款", "說明": "1.事實發生日:115/12/02"},
        {"發言日期": "1151202", "發言時間": "70003", "SecuritiesCompanyCode": "6870", "CompanyName": "騰雲",
         "主旨": "公告本公司股票面額變更", "符合條款": "第53款", "說明": "面額"},
    ]
    items = parse(rows, "TWSE")
    assert len(items) == 1 and items[0]["title"].startswith("鴻海(2317)")
    assert items[0]["published"].isoformat() == "2026-12-02T18:13:50+08:00"
    assert roc_datetime("1151202", "70003").hour == 7


def test_mops_ignores_biotech_virus_and_fines():
    from cybernews.fetchers.mops import parse
    rows = [{"發言日期": "1151202", "發言時間": "70003", "公司代號": "3176", "公司名稱": "基亞", "符合條款": "第51款",
             "主旨": "新藥OBP-301試驗之安全性評估公告", "說明": "溶瘤病毒療法第1期試驗"},
            {"發言日期": "1151202", "發言時間": "90000", "公司代號": "2610", "公司名稱": "華航", "符合條款": "第26款",
             "主旨": "桃園市政府勞動局裁處罰鍰", "說明": "違反勞動基準法"}]
    assert parse(rows, "TWSE") == []


def test_outlet_key_merges_variants():
    from cybernews.insights import _outlet_key
    assert _outlet_key("iThome 資安") == _outlet_key("iThome") == _outlet_key("iThome 資安 (Google News)")
    assert _outlet_key("The Record (Recorded Future News)") == _outlet_key("The Record from Recorded Future News") == "the record"


def test_edgar_keeps_incident_filings_not_earnings_exhibits():
    from cybernews.fetchers.edgar import keep, parse
    assert keep(["1.05"], "asth-20260922x8k.htm")
    assert keep(["8.01"], "d46942d8k.htm") and keep(["8.01", "9.01"], "rvlv-20261029.htm")
    assert not keep(["2.02", "9.01"], "ex991armkq4fy2026.htm")
    assert not keep(["8.01", "9.01"], "pr_dsa-submissionx11x23x20.htm")
    hits = {"hits": {"hits": [{"_id": "0001104659-26-109813:asth-20260922x8k.htm", "_source": {
        "items": ["1.05"], "ciks": ["0001083446"], "display_names": ["Astrana Health, Inc.  (ASTH)  (CIK 0001083446)"],
        "file_date": "2026-09-23", "form": "8-K"}}]}}
    [it] = parse(hits)
    assert it["url"] == "https://www.sec.gov/Archives/edgar/data/1083446/000110465926109813/asth-20260922x8k.htm"
    assert it["title"].startswith("Astrana Health, Inc. (ASTH): SEC Form 8-K, Item 1.05")


def test_dart_cyber_terms_and_key_redaction(monkeypatch):
    from cybernews.fetchers import dart
    assert dart.CYBER.search("기타경영사항(자율공시)(고객 개인정보 유출 관련)")
    assert dart.CYBER.search("랜섬웨어 감염에 따른 전산 장애")
    assert not dart.CYBER.search("기타경영사항(자율공시)(소규모합병 승인 이사회 결의)")
    monkeypatch.setenv("DART_API_KEY", "secret123")

    class Boom:
        def get(self, url, **kw):
            raise RuntimeError(f"failed {url}")

    class Src:
        timeout = None
    try:
        dart.fetch(Src(), Boom(), None)
    except RuntimeError as e:
        assert "secret123" not in str(e) and "<DART_API_KEY>" in str(e)


def test_vendor_resolution_and_country():
    from cybernews.nvd import cpe_vendors
    from cybernews.vendors import resolve, vendors
    assert len(vendors()) > 100
    assert resolve("Fortinet")["country"] == "US"
    assert resolve("Hewlett Packard Enterprise (HPE)")["name"] == "HPE"
    assert resolve(None, ["zyxel"]) == {"name": "Zyxel", "country": "TW", "entity": "zyxel", "via": "NVD CPE"}
    assert resolve(None, [], "Cisco IOS XE Software allows ...")["name"] == "Cisco"        # not Apple
    assert resolve(None, [], "A flaw in the Zoom Video client for Windows")["name"] == "Zoom"
    assert resolve(None, [], None, ["華碩路由器爆重大漏洞"])["entity"] == "asus"
    assert resolve(None, ["someunknownvendor"])["name"] == "Someunknownvendor"
    cfg = [{"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": "cpe:2.3:o:fortinet:fortios:7.4.0:*:*:*:*:*:*:*"},
                                    {"vulnerable": False, "criteria": "cpe:2.3:h:intel:x:*:*:*:*:*:*:*:*"}]}]}]
    assert cpe_vendors(cfg) == (["fortinet"], ["fortios"])


def test_vendor_earliest_name_wins():
    from cybernews.vendors import resolve
    assert resolve(None, [], None, ["Unisoc 晶片 Android JPEG 解碼器堆積溢位"])["name"] == "Unisoc"


def test_gnews_backfill_window_query():
    from datetime import date
    from types import SimpleNamespace

    from cybernews.fetchers.gnews import build_query
    cfg = SimpleNamespace(keywords={"de": {"cyberattack": ["Cyberangriff"], "ransomware": ["Ransomware"]}})
    src = SimpleNamespace(query="*", site="spiegel.de", language="de")
    assert build_query(src, cfg) == "when:7d site:spiegel.de"
    q = build_query(src, cfg, window=(date(2026, 9, 5), date(2026, 10, 5)))
    # a bare site: search ignores dates, so the backfill searches the language's cyber terms instead;
    # the date operator leads, because Google drops a trailing one from long queries
    assert q == "after:2026-09-05 before:2026-10-05 site:spiegel.de (Cyberangriff OR Ransomware)"
    long_q = SimpleNamespace(query=" OR ".join(f"Company{i}" for i in range(40)), site="", language="en")
    assert build_query(long_q, cfg).startswith("when:7d ")


def _naive_find(entities, text):
    import re as _re

    from cybernews.classify import norm
    low, out = norm(text), []
    for e in entities:
        for a in e["aliases"]:
            if a.isascii():
                flags = 0 if (a.isupper() and 2 <= len(a) <= 5) else _re.I
                hit = _re.search(r"(?<![A-Za-z0-9])" + _re.escape(a) + r"(?![A-Za-z0-9])", text, flags)
            else:
                hit = norm(a) in low
            if hit:
                out.append(e["id"])
                break
    return out


def test_alias_index_matches_naive_matching():
    from cybernews.classify import EntityMatcher
    ents = [
        {"id": "siemens", "aliases": ["Siemens", "西門子"]},
        {"id": "healthineers", "aliases": ["Siemens Healthineers"]},
        {"id": "att", "aliases": ["AT&T"]},
        {"id": "kaspi", "aliases": ["Kaspi.kz"]},
        {"id": "nec", "aliases": ["NEC Corporation"]},
        {"id": "tsmc", "aliases": ["TSMC", "台積電"]},
        {"id": "tmobile", "aliases": ["T-Mobile"]},
        {"id": "eand", "aliases": ["e& UAE"]},
        {"id": "sap", "aliases": ["SAP", "SAP SE"]},
    ]
    texts = [
        "Siemens Healthineers hit by ransomware", "西門子遭駭", "AT&T and T-Mobile breach", "at&t outage",
        "Kaspi.kz leak", "kaspi kz", "NEC Corporation says", "Tsmc rumours", "TSMC 台積電", "e& UAE data",
        "SAP SE confirms", "sap patch", "SAPPHIRE conference", "T Mobile", "Healthineers alone", "",
    ]
    m = EntityMatcher(ents)
    for t in texts:
        assert m.find(t) == _naive_find(ents, t), t


def test_vendor_first_in_uses_earliest_alias():
    from cybernews.vendors import _first_in
    v = _first_in("Flaw in Fortinet FortiOS, also affects Cisco IOS XE")
    assert v and v["name"] == "Fortinet"


def test_every_watched_company_has_a_region():
    # the region filters (APAC, Europe, Americas, Middle East, Africa) place a company by its home country
    from cybernews.countries import REGIONS
    from cybernews.insights import watchlist
    missing = [(e["id"], e.get("country")) for e in watchlist() if e.get("country") not in REGIONS]
    assert not missing
    assert {REGIONS[e["country"]] for e in watchlist()} >= {"APAC", "Europe", "Americas", "Middle East", "Africa"}


def test_search_acronyms_are_whole_words():
    from cybernews.insights import _search_hit, _search_pattern
    assert _search_pattern("SAP") == ("~", r"\mSAP\M")
    assert _search_pattern("ransom")[0] == "ILIKE"
    hit = _search_hit("SAP")
    assert hit("SAP confirms cyberattack") and hit("SAPのGitHub環境")
    assert not hit("WhatsApp warns iPhone users") and not hit("Saime ciberataque")
    assert _search_hit("ransom")("Ransomware gang")


def test_source_intel_categories():
    # every source has a known intelligence category (or none = general news); filings and officials get defaults
    from cybernews.config import INTEL
    cfg = load()
    assert all(s.intel in INTEL or s.intel == "" for s in cfg.sources)
    by_id = {s.id: s for s in cfg.sources}
    assert all(s.intel == "company_filing" for s in cfg.sources if s.type in ("mops", "edgar", "dart"))
    assert by_id["us-cisa-adv"].intel == "government_advisory"
    assert by_id["int-cisco-psirt"].intel == "vendor_psirt" and by_id["int-unit42"].intel == "incident_response"


def test_archive_sources_are_paged_rss():
    # backfill pages through `archive` feeds: they must be rss sources with a {start} placeholder
    cfg = load()
    arch = [s for s in cfg.sources if s.archive]
    assert arch and all(s.type == "rss" and "{start}" in s.archive for s in arch)
    assert "int-thn" in {s.id for s in arch}


def test_watchlist_excludes_cancel_lookalikes():
    # short company names that sit inside ordinary words or other organisations' names must not tag them
    m = EntityMatcher(load().watchlist)
    assert "tcs" not in m.find("Betrugsversuche nach Datenleck im Buchungssystem für TCS-Camping")
    assert "tcs" in m.find("TCS confirms employee data exposure")
    assert "formosa-plastics" not in m.find("數位平台化轉型")
    assert "first-financial" not in m.find("同一銀行帳戶遭盜用")
    assert "china-steel" in m.find("中鋼遭駭客攻擊")


def test_korean_watchlist_lookalikes():
    m = EntityMatcher(load().watchlist)
    assert "kt" in m.find("KT 해킹 피해 고객 보상")
    assert "kt" not in m.find("KT&G 실적 발표")
    assert "kepco" not in m.find("대한전기학회, 개인정보 유출 사고")


def test_mops_history_day_paging_and_request():
    from datetime import date

    from cybernews.fetchers.mops import day_request, history_days
    days = history_days(3, date(2026, 12, 5))
    assert days == [date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 5)]
    assert len(history_days(365, date(2026, 12, 5))) == 366
    req = day_request(date(2026, 1, 9))
    assert (req["year"], req["month"], req["day"]) == ("115", "01", "09")
    assert req["dataType"] == "2" and req["keyWord"] == ""


def test_mops_history_listing_keeps_cyber_and_builds_live_compatible_urls():
    from cybernews.fetchers.mops import apply_detail, parse, parse_listing
    ref = {"parameters": {"serialNumber": 2, "companyId": "2317", "marketKind": "sii", "enterDate": "1151202"},
           "apiName": "t05st02_detail"}
    other = {"parameters": {"serialNumber": 1, "companyId": "6887", "marketKind": "otc", "enterDate": "1151202"}}
    payload = {"result": {"data": [
        ["115/12/02", "18:13:50", "2317", "鴻海", "有關集團部分資訊系統遭受攻擊之說明", ref],
        ["115/12/02", "17:31:35", "6887", "寶綠特-KY", "公告本公司董事會通過研發主管任命案", other],
        ["bad"]]}}
    rows = parse_listing(payload)
    assert len(rows) == 1 and rows[0]["_board"] == "TWSE" and rows[0]["_ref"] == ref["parameters"]
    apply_detail(rows[0], {"result": {"data": [[2, "115/12/02", "18:13:50", "姓名", "發言人", "電話", "x", "26", "115/12/02",
                                                  "1.事實發生日:115/12/02"]]}})
    assert rows[0]["符合條款"] == "第26款" and "姓名" not in str(rows[0])
    row = {k: v for k, v in rows[0].items() if not k.startswith("_")}
    item = parse([row], "TWSE")[0]
    # same URL as the live OpenAPI fetch, so a re-run or the hourly collection dedupes on it
    assert item["url"].endswith("co_id=2317&spoke_date=1151202&spoke_time=181350")
    assert item["published"].isoformat() == "2026-12-02T18:13:50+08:00"


def test_mops_skips_security_officer_appointments():
    from cybernews.fetchers.mops import parse
    rows = [{"發言日期": "1151130", "發言時間": "172537", "公司代號": "6899", "公司名稱": "創為精密", "符合條款": "第8款",
             "主旨": "公告本公司資訊安全長異動", "說明": "1.人員變動別"}]
    assert parse(rows, "TPEx") == []


def test_sea_and_japan_watchlist_lookalikes():
    m = EntityMatcher(load().watchlist)
    assert "hitachi" not in m.find("日立市の市役所でシステム障害")
    assert "rakuten" not in m.find("楽天的な見通し")
    assert "evn" not in m.find("EVN Austria hacked")
    assert "dbs" not in m.find("日本版DBSのシステムに脆弱性")
    assert "ptt" not in m.find("ปตท.สผ. ถูกโจมตีทางไซเบอร์")
    assert "fpt" in m.find("FPT bị tấn công mạng")


def test_middle_east_lookalikes():
    from cybernews.insights import watchlist
    m = EntityMatcher(watchlist())
    assert "sabic" not in m.find("احذر سرقة حسابك البنكي عبر رسائل احتيالية")  # "your account" contains سابك
    assert "sabic" in m.find("شركة سابك تتعرض لهجوم سيبراني")
    assert "pegasus-airlines" in m.find("Pegasus Airlines confirms data breach affecting passengers") or \
        any("pegasus" in e for e in m.find("Pegasus Airlines confirms data breach affecting passengers"))
    assert not any("pegasus" in e for e in m.find("NSO's Pegasus spyware found on journalists' phones"))
    assert "ooredoo" not in m.find("Ooredoo Kuwait suffers outage after cyberattack")
