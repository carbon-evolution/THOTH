"""Incident cards: lead with the most significant incident, rank by it, and never cut a big one."""
from datetime import datetime, timedelta, timezone

from cybernews import insights

NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)


def inc(eid, level, outlets, days_ago, reports=None):
    t = NOW - timedelta(days=days_ago)
    return {"entity": {"id": eid}, "level": level, "outlets": outlets, "reports": reports or outlets,
            "first_seen": t - timedelta(days=1), "last_seen": t, "headline": f"{eid} {level} {outlets}",
            "headline_url": f"https://example.test/{eid}/{days_ago}"}


def test_card_leads_with_confirmed_breach_not_later_roundup():
    # TSMC, Nov 2026: a confirmed 37-outlet leak, then a 3-outlet roundup two weeks later naming it
    breach, roundup = inc("tsmc", "confirmed", 37, 27, reports=56), inc("tsmc", "corroborated", 3, 12)
    [card] = insights.one_card_per_company([roundup, breach])
    assert card["headline"] == breach["headline"]
    assert [o["headline"] for o in card["others"]] == [roundup["headline"]]


def test_cards_ranked_by_significance_not_recency():
    big_old = inc("tsmc", "confirmed", 37, 27)
    small_new = [inc(f"co{n}", "reported", 2, 0) for n in range(60)]
    cards = insights.one_card_per_company(small_new + [big_old])
    assert cards[0]["entity"]["id"] == "tsmc"
    assert len(cards) == 61  # one card per company, none dropped


def test_widely_confirmed_beats_single_source_filing_but_not_unverified():
    filing, confirmed = inc("f", "filing", 1, 1), inc("tsmc", "confirmed", 37, 27)
    claimed = inc("c", "claimed", 90, 1)  # many outlets repeating an attacker claim stays below verified incidents
    assert [x["entity"]["id"] for x in insights.one_card_per_company([filing, claimed, confirmed])] == ["tsmc", "f", "c"]


def test_ties_break_by_outlets_then_recency():
    a, b, c = inc("a", "confirmed", 5, 3), inc("b", "confirmed", 9, 10), inc("c", "confirmed", 5, 1)
    assert [x["entity"]["id"] for x in insights.one_card_per_company([a, b, c])] == ["b", "c", "a"]


def test_other_incidents_listed_newest_first():
    lead = inc("x", "official", 4, 20)
    older, newer = inc("x", "reported", 2, 15), inc("x", "reported", 2, 2)
    [card] = insights.one_card_per_company([older, lead, newer])
    assert [o["headline_url"] for o in card["others"]] == [newer["headline_url"], older["headline_url"]]


def test_cap_does_not_cut_a_normal_range():
    assert insights.MAX_INCIDENTS >= 500
