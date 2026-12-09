"""Ransomware groups (config/actors.toml) and the ransomware.live per-country leak-site fetcher."""
from datetime import datetime, timezone

from cybernews.classify import ActorMatcher
from cybernews.config import load_actors
from cybernews.fetchers import ransomwarelive as rl

ACTORS = load_actors()
M = ActorMatcher(ACTORS)


def test_actors_config_is_valid():
    errors: list[str] = []
    assert len(load_actors(errors)) >= 30 and errors == []


def test_leak_post_names_only_its_group():
    assert M.find("🏴‍☠️ Thegentlemen has just published a new victim : EiCOh") == ["thegentlemen"]
    assert M.find("🏴‍☠️ Lockbit5 has just published a new victim : cypress.com.tw") == ["lockbit"]
    # a victim whose name contains another group's name is still only the poster's claim
    assert M.find("Qilin ransomware group claims Eclipse Foundation on its leak site") == ["qilin"]
    assert M.find("🏴‍☠️ Somenewgang has just published a new victim : X") == []


def test_ambiguous_names_need_a_ransomware_story():
    assert M.find("Google Play adds new parental controls") == []
    assert M.find("Huawei 麒麟 9020 chip benchmark") == []
    assert M.find("Akira Toriyama exhibition opens in Tokyo") == []
    assert M.find("Play ransomware hits Swiss retailer") == ["play"]
    assert M.find("Akira gang leaks data of Japanese maker") == ["akira"]
    assert M.find("麒麟勒索軟體攻擊台灣企業") == ["qilin"]
    assert M.find("The Gentlemen claim attack", "", ("ransomware",)) == ["thegentlemen"]


def test_unambiguous_names_match_anywhere():
    assert M.find("Rhysida lists city of Clarkesville") == ["rhysida"]
    assert M.find("N0n posts TransUnion data") == ["n0n"]


def test_fetcher_keeps_dates_and_drops_ransom_notes():
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    data = [{"post_title": "Foxconn", "group_name": "Whitearmor", "country": "TW", "activity": "Manufacturing",
             "website": "foxconn.com", "discovered": "2026-11-30T00:39:28+00:00", "published": "2026-11-29T00:00:00+00:00",
             "description": "Our demand is $15,000,000 in BTC. Email: x@proton.me", "post_url": "http://abc.onion/post/1"},
            {"post_title": "Old Co", "group_name": "qilin", "country": "TW", "discovered": "2025-01-01T00:00:00+00:00"}]
    items = rl.items_from(data, "TW", ACTORS, now)
    assert len(items) == 1
    it = items[0]
    assert it["title"] == "WhiteArmor ransomware group claims Foxconn (foxconn.com) on its leak site"
    assert "posted 2026-11-29" in it["summary"] and "discovered 2026-11-30" in it["summary"]
    assert "Unverified claim" in it["summary"] and "Taiwan" in it["summary"]
    assert "proton" not in str(it) and ".onion" not in str(it) and "BTC" not in str(it)
    assert it["url"] == rl.victim_url("Foxconn", "Whitearmor") and it["url"].startswith("https://www.ransomware.live/id/")
    assert M.find(it["title"], it["summary"]) == ["whitearmor"]
    assert rl.items_from({"error": "No victims found"}, "BN", ACTORS) == []


def test_victim_url_matches_the_rss_id():
    assert rl.victim_url("Sfera Global", "qilin") == "https://www.ransomware.live/id/U2ZlcmEgR2xvYmFsQHFpbGlu"


def test_leak_post_snippet_does_not_tag_companies():
    from cybernews.classify import EntityMatcher
    em = EntityMatcher([{"id": "toyota", "aliases": ["Toyota"]}])
    assert em.find("🏴‍☠️ Thegentlemen has just published a new victim : JKS Architects Engineers",
                   "JKS designs plants for Toyota and others") == []
    assert em.find("Everest ransomware group claims Toyota on its leak site", "") == ["toyota"]
    assert em.find("Toyota supplier hit", "a Toyota plant stopped") == ["toyota"]


def test_worldwide_items_carry_the_victims_country():
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    data = [{"post_title": "Ipsos", "group_name": "qilin", "country": "FR", "discovered": "2026-11-25T00:00:00+00:00"},
            {"post_title": "Mystery", "group_name": "n0n", "country": "", "discovered": "2026-12-01T00:00:00+00:00"}]
    a, b = rl.items_from(data, "INT", ACTORS, now)
    assert a["country"] == "FR" and "France" in a["summary"]
    assert b["country"] == "INT" and "country not given" in b["summary"]


def test_recentvictims_layout():
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    data = [{"victim": "Radiologie de la Capitale", "group": "incransom", "country": "CA", "domain": "",
             "attackdate": "2026-12-08T22:14:00+00:00", "discovered": "2026-12-09T02:42:05+00:00",
             "url": "https://www.ransomware.live/id/abc", "description": "long text"}]
    (it,) = rl.items_from(data, "INT", ACTORS, now)
    assert it["title"] == "INC Ransom ransomware group claims Radiologie de la Capitale on its leak site"
    assert it["url"] == "https://www.ransomware.live/id/abc" and it["country"] == "CA"
    assert "posted 2026-12-08" in it["summary"] and "long text" not in it["summary"]
