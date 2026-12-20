"""The Company filter: a watchlist id, or a company typed in the search box."""
from cybernews import insights as I


def test_company_of_prefers_the_company_filter():
    assert I.company_of({"company": "tsmc"}) == "tsmc"
    assert I.company_of({"q": "台積電"}) == "tsmc"  # any alias, any script
    assert I.company_of({"company": "no-such-company", "q": "TSMC"}) == "tsmc"  # unknown id: falls back to search
    assert I.company_of({"company": "", "q": "ransomware"}) is None


def test_company_filter_keeps_the_company_reports():
    where, args = I._filters({"days": 30, "company": "tsmc"})
    assert "a.entities @> ARRAY[%s]::text[]" in where and "tsmc" in args
    where, args = I._filters({"days": 30, "company": "'; drop table articles; --"})
    assert "tsmc" not in args and "ANY(a.entities)" not in where  # unknown ids are ignored, never interpolated
