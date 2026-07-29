"""Tests for T11.P2 — web_fetch_url tool.

SSRF controls live at the sidecar egress proxy per D2. App-side
tests exercise:
  * Scheme allowlist (http/https only)
  * URL shape validation
  * Citation-marker emission via [WEB:...] grammar
  * Tool schema / registration / description
  * Redact behaviour on exceptions (inherited from web_search)

Full-fetch happy-path + proxy-blocked paths require a live HTTP
fixture, so we mock the httpx client with respx-style stubs where
needed.
"""

from __future__ import annotations

import inspect
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from cyrenza.tools.web_fetch import (
    WebFetchTool,
    _build_fetch_marker,
    _cache_key,
    _extract_title_and_text,
    _validate_url,
)


class TestURLValidation:
    @pytest.mark.parametrize(
        "url,expected_ok",
        [
            ("https://reuters.com/article", True),
            ("http://example.com", True),
            ("HTTPS://reuters.com/a", True),  # case-insensitive scheme
            ("file:///etc/passwd", False),
            ("ftp://host.example.com", False),
            ("javascript:alert(1)", False),
            ("gopher://old.net/1/", False),
            ("http://127.0.0.1/private", False),
            ("http://[::1]/private", False),
            ("https://user:pass@example.com", False),
            ("https://example.com:8443", False),
            ("", False),
            ("   ", False),
            ("not-a-url", False),
            ("://missing-scheme.com", False),
        ],
    )
    def test_scheme_and_shape(self, url, expected_ok):
        problem = _validate_url(url)
        if expected_ok:
            assert problem is None, f"expected OK, got: {problem!r}"
        else:
            assert problem is not None, (
                f"expected rejection for {url!r}"
            )

    def test_non_string_rejected(self):
        assert _validate_url(None) is not None  # type: ignore[arg-type]
        assert _validate_url(123) is not None  # type: ignore[arg-type]


class TestFetchMarker:
    def test_marker_grammar_valid(self):
        m = _build_fetch_marker(
            "https://www.reuters.com/article",
            "www.reuters.com",
            "2026-04-18",
        )
        assert m.startswith("[WEB:")
        assert m.endswith("]")
        assert ":reuters.com:2026-04-18]" in m
        # www prefix stripped.
        assert "www.reuters.com" not in m

    def test_marker_parses_back(self):
        """Round-trip: the marker the builder emits must be
        accepted by the MARKER_REGISTRY's WEB grammar."""
        from cyrenza.tools.artifact_synthesis.provenance import (
            parse_provenance,
        )
        m = _build_fetch_marker(
            "https://www.reuters.com/a",
            "www.reuters.com",
            "2026-04-18",
        )
        pmap = parse_provenance(f"Per Reuters {m}.")
        assert pmap.web_count == 1

    def test_empty_url_returns_empty(self):
        assert _build_fetch_marker("", "example.com", "2026-04-18") == ""


class TestExtractTitleAndText:
    @pytest.fixture
    def _extractor_available(self):
        """Skip extraction happy-path tests when neither trafilatura
        nor html2text is installed. pyproject.toml declares them as
        required deps in prod; this guard keeps the dev test run
        green when a contributor's venv is stale."""
        try:
            import trafilatura  # noqa: F401
            return True
        except ImportError:
            pass
        try:
            import html2text  # noqa: F401
            return True
        except ImportError:
            pass
        pytest.skip("no HTML extraction library installed")

    def test_happy_path(self, _extractor_available):
        html = b"""
        <html><head><title>Test Article</title></head>
        <body><article>
          <h1>Fed Holds Rates Steady</h1>
          <p>The Federal Reserve today held rates steady at 5.25%.</p>
          <p>Chair Powell said further data dependency remains.</p>
        </article></body></html>
        """
        title, text, _date, parse_failed = _extract_title_and_text(
            html, "text/html",
        )
        assert parse_failed is False
        assert "Federal Reserve" in text or "Fed Holds" in text

    def test_empty_html_fails_gracefully(self):
        """Works regardless of which extractor is installed —
        an empty document must return parse_failed=True without
        raising."""
        title, text, _, parse_failed = _extract_title_and_text(
            b"", "text/html",
        )
        assert parse_failed is True
        assert text == ""


class TestCacheKey:
    def test_different_urls_different_keys(self):
        a = _cache_key("https://reuters.com/a")
        b = _cache_key("https://reuters.com/b")
        assert a != b

    def test_namespace_present(self):
        assert _cache_key("https://reuters.com/a").startswith(
            "cache:web_fetch:"
        )


class TestToolShape:
    def test_name(self):
        assert WebFetchTool().name == "web_fetch_url"

    def test_parameters_declare_url_required(self):
        params = WebFetchTool().parameters
        assert "url" in params["required"]
        assert "url" in params["properties"]
        assert "max_chars" in params["properties"]

    def test_description_mentions_citations(self):
        """The agent has to know the marker shape to cite results
        from this tool; the tool description is the only surface
        that teaches the 80 YAMLs."""
        desc = WebFetchTool().description
        assert "citation_marker" in desc
        assert "[WEB:" in desc

    def test_registered_in_registry(self):
        """Regression guard against forgetting the registry edit
        when adding new tools."""
        from cyrenza.tools.registry import init_tool_registry
        init_tool_registry()
        from cyrenza.tools.registry import get_tool_registry
        reg = get_tool_registry()
        tool = reg.get("web_fetch_url")
        assert tool is not None
        assert isinstance(tool, WebFetchTool)


class TestAsyncExecuteShape:
    def test_execute_is_async(self):
        assert inspect.iscoroutinefunction(WebFetchTool().execute)


class TestValidationInExecute:
    """``execute`` must reject invalid URLs before any network
    activity. Verifies the scheme allowlist is enforced without
    needing a live proxy or httpx client."""

    @pytest.mark.asyncio
    async def test_file_scheme_rejected(self):
        from cyrenza.tools.base import ToolContext
        ctx = ToolContext(
            tenant_id="", user_id="", workspace_id="",
            db=None, redis=None,  # type: ignore[arg-type]
        )
        tool = WebFetchTool()
        result = await tool.execute(
            {"url": "file:///etc/passwd"}, ctx,
        )
        assert result.is_error
        # Validation codes map to the canonical ErrorCode taxonomy.
        assert result.error_code == "validation_error"

    @pytest.mark.asyncio
    async def test_empty_url_rejected(self):
        from cyrenza.tools.base import ToolContext
        ctx = ToolContext(
            tenant_id="", user_id="", workspace_id="",
            db=None, redis=None,  # type: ignore[arg-type]
        )
        result = await WebFetchTool().execute({"url": ""}, ctx)
        assert result.is_error


class _ResponseContext:
    def __init__(self, *, status_code=200, headers=None, chunks=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._chunks = chunks or []

    @property
    def is_redirect(self):
        return 300 <= self.status_code < 400

    async def aiter_bytes(self):
        for chunk in self._chunks:
            yield chunk

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None


class _ClientContext:
    def __init__(self, responses):
        self.responses = responses
        self.streamed_urls = []

    def stream(self, _method, url):
        self.streamed_urls.append(url)
        return self.responses[url]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None


class TestFetchNetworkBoundaries:
    @pytest.mark.asyncio
    async def test_redirect_destination_is_validated_before_request(self):
        from cyrenza.tools.base import ToolContext

        public = "https://example.com/article"
        private = "http://169.254.169.254/latest/meta-data"
        client = _ClientContext({
            public: _ResponseContext(
                status_code=302,
                headers={"location": private},
            ),
        })

        def _validate(url):
            if url == private:
                raise HTTPException(400, "URL cannot target private networks")

        ctx = ToolContext(
            tenant_id="tenant", user_id="user", workspace_id="workspace",
            db=None, redis=None,  # type: ignore[arg-type]
        )
        with (
            patch("cyrenza.tools.web_fetch.validate_external_url", side_effect=_validate),
            patch("cyrenza.tools.web_fetch.httpx.AsyncClient", return_value=client),
            patch("cyrenza.tools.web_fetch._cache_get", new=AsyncMock(return_value=None)),
            patch("cyrenza.tools.web_fetch._check_web_search_rate_limit", new=AsyncMock()),
        ):
            result = await WebFetchTool().execute({"url": public}, ctx)

        assert result.is_error
        assert result.error_code == "permission_denied"
        assert client.streamed_urls == [public]

    @pytest.mark.asyncio
    async def test_response_limit_is_enforced_while_streaming(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.web_fetch import _MAX_RESPONSE_BYTES

        url = "https://example.com/large"
        client = _ClientContext({
            url: _ResponseContext(
                chunks=[b"x" * (_MAX_RESPONSE_BYTES // 2 + 1)] * 2,
            ),
        })
        ctx = ToolContext(
            tenant_id="tenant", user_id="user", workspace_id="workspace",
            db=None, redis=None,  # type: ignore[arg-type]
        )
        with (
            patch("cyrenza.tools.web_fetch.validate_external_url"),
            patch("cyrenza.tools.web_fetch.httpx.AsyncClient", return_value=client),
            patch("cyrenza.tools.web_fetch._cache_get", new=AsyncMock(return_value=None)),
            patch("cyrenza.tools.web_fetch._check_web_search_rate_limit", new=AsyncMock()),
        ):
            result = await WebFetchTool().execute({"url": url}, ctx)

        assert result.is_error
        assert "exceeds" in result.error_message.lower()
