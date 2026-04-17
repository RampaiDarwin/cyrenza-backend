"""Tests for the web_search tool (Remediation Phase 1+5 scaffolding).

Phase 1 coverage: exception-message redaction (A7). The broader
failure matrix (rate limits, retry parity, injection filter) arrives
with Phase 5.
"""

from __future__ import annotations

import pytest

from cyrenza.tools.web_search import _redact


class TestRedact:
    """A7 — credential material never survives into log / error
    messages. :func:`_redact` is the single canonical hop for any
    provider-surfaced exception on its way to structured logging or
    to ``ToolResult.error``."""

    def test_strips_bearer_token(self):
        exc = RuntimeError(
            "Request failed: Authorization: Bearer sk-abc123XYZfake_key_value"
        )
        out = _redact(exc)
        assert "sk-abc123XYZfake_key_value" not in out
        assert "Bearer" not in out  # the Bearer prefix is also redacted
        assert "<redacted>" in out
        assert out.startswith("RuntimeError: ")

    def test_strips_api_key_query_param(self):
        exc = RuntimeError(
            "HTTP 401 on https://api.example.com/v1/search?api_key=pk-leakypk-12345 body"
        )
        out = _redact(exc)
        assert "pk-leakypk-12345" not in out
        assert "<redacted>" in out

    def test_strips_x_api_key_header(self):
        exc = RuntimeError('x-api-key: abcdef-XXXX-SECRET payload=...')
        out = _redact(exc)
        assert "abcdef-XXXX-SECRET" not in out

    def test_strips_openai_style_key_anywhere(self):
        exc = RuntimeError(
            "response body: garbage sk-1234567890ABCDEFGHIJKLMNOPQR garbage"
        )
        out = _redact(exc)
        assert "sk-1234567890ABCDEFGHIJKLMNOPQR" not in out

    def test_preserves_exception_class_prefix(self):
        class MyProviderError(Exception):
            pass
        exc = MyProviderError("plain message with nothing sensitive")
        out = _redact(exc)
        assert out.startswith("MyProviderError: ")

    def test_truncates_after_redaction(self):
        # A 10 KB payload with a key embedded — verify redaction runs
        # BEFORE the 200-char slice so no partial-key window survives.
        exc = RuntimeError(
            "padding " * 100 + "Bearer sk-TRULYSECRETKEY_XYZ123 more padding " * 100
        )
        out = _redact(exc, limit=200)
        # Total length stays bounded.
        assert len(out) <= 200 + len("RuntimeError: ")
        # Secret never appears.
        assert "sk-TRULYSECRETKEY_XYZ123" not in out

    def test_idempotent_on_clean_input(self):
        exc = RuntimeError("no credentials whatsoever — plain diagnostic")
        out = _redact(exc)
        assert "<redacted>" not in out
        assert "plain diagnostic" in out

    def test_safe_with_non_string_like_exception(self):
        # Some provider SDKs raise exceptions whose str() does exotic
        # things (multiline JSON dumps with embedded headers). The
        # redactor must not crash on any input.
        exc = RuntimeError(
            '{"error":{"message":"rejected","request":{"headers":'
            '{"authorization":"Bearer pk-OOPSLEAK__123"}}}}'
        )
        out = _redact(exc)
        assert "pk-OOPSLEAK__123" not in out


class TestRedactIntegration:
    """Sanity check that call sites in web_search.py wire _redact in
    on the surfaced ``ToolResult.error`` paths. Guards against a
    regression where an edit re-introduces a raw f-string with the
    exception."""

    def test_module_has_no_raw_exception_interpolation_in_errors(self):
        """Grep our own module source for the old pattern. If this
        test fails, someone re-introduced ``f"...{exc}"`` in a
        ``ToolResult.error`` call — route it through ``_redact`` first.
        """
        import inspect
        from cyrenza.tools import web_search as mod

        source = inspect.getsource(mod)
        # Explicit forbidden patterns. Not a universal rule — provider
        # libraries may legitimately embed an exception elsewhere — but
        # both of these used to exist and must not come back.
        assert "f\"Parallel AI search failed after retries: {last_exc}\"" not in source
        assert "f\"Serper search failed: {e}\"" not in source
