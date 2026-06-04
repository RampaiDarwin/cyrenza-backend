"""Tests for T11.P1 — web_search cache + URL canonicalisation + dedup.

Covers:
  * URL canonicalisation strips tracking parameters + fragment and
    normalises query param order so trivially-different share URLs
    collapse to one cache slot.
  * Dedup collapses same-URL and same-domain near-duplicate titles
    while preserving cross-domain diversity.
  * Cache key stability: identical normalised queries produce
    identical keys regardless of whitespace / casing.
  * Cache TTL selection picks the stable bucket for regulatory /
    legal backends.
"""

from __future__ import annotations

import pytest

from cyrenza.tools._web_search_cache import (
    _TTL_BY_BACKEND,
    _cache_key,
    _normalize_query,
)
from cyrenza.tools.web_search import (
    _canonicalize_url,
    _dedup_results,
    _title_tokens,
)


class TestCanonicalizeURL:
    """A canonical URL is stable under:
      * tracking parameter noise (utm_*, fbclid, ref, ...)
      * query parameter reordering
      * fragment differences
      * host casing
    """

    def test_strips_tracking_params(self):
        a = _canonicalize_url(
            "https://reuters.com/a?id=123&utm_source=tw&utm_medium=social"
        )
        b = _canonicalize_url("https://reuters.com/a?id=123")
        assert a == b

    def test_strips_fragment(self):
        a = _canonicalize_url("https://reuters.com/a#section-2")
        b = _canonicalize_url("https://reuters.com/a")
        assert a == b

    def test_strips_fbclid_and_gclid(self):
        a = _canonicalize_url("https://reuters.com/a?id=1&fbclid=x&gclid=y")
        b = _canonicalize_url("https://reuters.com/a?id=1")
        assert a == b

    def test_query_param_order_normalised(self):
        a = _canonicalize_url("https://example.com/p?q=cats&lang=en")
        b = _canonicalize_url("https://example.com/p?lang=en&q=cats")
        assert a == b

    def test_host_casing_normalised(self):
        a = _canonicalize_url("https://REUTERS.COM/a")
        b = _canonicalize_url("https://reuters.com/a")
        assert a == b

    def test_different_path_not_collapsed(self):
        a = _canonicalize_url("https://reuters.com/article/a")
        b = _canonicalize_url("https://reuters.com/article/b")
        assert a != b

    def test_different_content_params_kept(self):
        # `id` is semantic, not tracking — must not be stripped.
        a = _canonicalize_url("https://reuters.com/story?id=1")
        b = _canonicalize_url("https://reuters.com/story?id=2")
        assert a != b

    def test_empty_safe(self):
        assert _canonicalize_url("") == ""
        assert _canonicalize_url(None) == ""  # type: ignore[arg-type]


class TestTitleTokens:
    def test_lowercase_and_split(self):
        assert "fed" in _title_tokens("Fed Holds Rates")
        assert "rates" in _title_tokens("Fed Holds Rates")

    def test_short_tokens_dropped(self):
        # Length-2 "of" and "a" are dropped; length-3 "the" is kept.
        tokens = _title_tokens("A report of the year")
        assert "of" not in tokens
        # "a" length 1 → dropped
        assert "a" not in tokens

    def test_punctuation_split(self):
        tokens = _title_tokens("Fed: rates, held steady!")
        assert tokens == {"fed", "rates", "held", "steady"}

    def test_empty_safe(self):
        assert _title_tokens("") == set()
        assert _title_tokens(None) == set()  # type: ignore[arg-type]


class TestDedup:
    """Dedup preserves order (first hit wins) and keeps cross-domain
    duplicates for reader diversity."""

    def test_same_canonical_url_collapsed(self):
        r1 = {"url": "https://ex.com/a?utm_source=x",
              "title": "Story", "domain": "ex.com"}
        r2 = {"url": "https://ex.com/a?utm_medium=y",
              "title": "Story", "domain": "ex.com"}
        r3 = {"url": "https://ex.com/b",
              "title": "Different", "domain": "ex.com"}
        out = _dedup_results([r1, r2, r3])
        assert len(out) == 2
        assert out[0]["url"] == r1["url"]
        assert out[1]["url"] == r3["url"]

    def test_same_domain_exact_title_collapsed(self):
        rA = {"url": "https://ex.com/one",
              "title": "Fed Holds Rates Steady Again",
              "domain": "ex.com"}
        rB = {"url": "https://ex.com/two",
              "title": "Fed Holds Rates Steady Again",
              "domain": "ex.com"}
        out = _dedup_results([rA, rB])
        assert len(out) == 1

    def test_cross_domain_exact_title_kept_for_diversity(self):
        rA = {"url": "https://reuters.com/r",
              "title": "Fed Holds Rates Steady Again",
              "domain": "reuters.com"}
        rB = {"url": "https://bloomberg.com/b",
              "title": "Fed Holds Rates Steady Again",
              "domain": "bloomberg.com"}
        out = _dedup_results([rA, rB])
        assert len(out) == 2

    def test_below_jaccard_floor_kept(self):
        # Intersection/union = 5/6 ≈ 0.833 — below the 0.9 floor.
        rA = {"url": "https://ex.com/a",
              "title": "Fed Holds Rates Steady Again",
              "domain": "ex.com"}
        rB = {"url": "https://ex.com/b",
              "title": "The Fed Holds Rates Steady Again",
              "domain": "ex.com"}
        out = _dedup_results([rA, rB])
        assert len(out) == 2, (
            "0.833 Jaccard is below the 0.9 floor; must not collapse"
        )

    def test_empty_input(self):
        assert _dedup_results([]) == []

    def test_preserves_order(self):
        r1 = {"url": "https://a.com/1", "title": "First",
              "domain": "a.com"}
        r2 = {"url": "https://b.com/2", "title": "Second",
              "domain": "b.com"}
        r3 = {"url": "https://c.com/3", "title": "Third",
              "domain": "c.com"}
        out = _dedup_results([r1, r2, r3])
        assert [r["title"] for r in out] == ["First", "Second", "Third"]


class TestCacheKey:
    def test_normalisation_collapses_trivial_variants(self):
        assert _normalize_query("Fed Rate Hike") == _normalize_query(
            "  fed   rate   hike  "
        )
        assert _normalize_query("FED RATE HIKE") == _normalize_query(
            "fed rate hike"
        )

    def test_key_stable_across_whitespace_and_casing(self):
        a = _cache_key("Fed Rate Hike", "general", 10)
        b = _cache_key("  FED  rate  hike  ", "general", 10)
        assert a == b

    def test_key_varies_by_backend(self):
        a = _cache_key("query", "general", 10)
        b = _cache_key("query", "regulatory", 10)
        assert a != b

    def test_key_varies_by_num_results(self):
        a = _cache_key("query", "general", 10)
        b = _cache_key("query", "general", 20)
        assert a != b

    def test_namespace_present(self):
        key = _cache_key("query", "general", 10)
        assert key.startswith("cache:web_search:general:")

    def test_ttl_stable_buckets_longer(self):
        """Regulatory / legal are slower-moving — TTL must be longer
        than general."""
        assert _TTL_BY_BACKEND["regulatory"] > _TTL_BY_BACKEND["general"]
        assert _TTL_BY_BACKEND["legal"] > _TTL_BY_BACKEND["general"]
