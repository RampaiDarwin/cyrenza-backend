"""Deployment-mode split tests (T-AE Phase 0 P0.4).

Verifies:

  * ``Settings.entrypoint_mode`` defaults to ``"all"`` (backward
    compat — single-process dev).
  * ``Settings.entrypoint_mode`` accepts only ``api``/``worker``/``all``
    (Literal type enforcement via pydantic validation).
  * :func:`cyrenza.config.should_start_background_loops` returns True
    for ``all``/``worker`` and False for ``api``/empty/unknown.
  * :mod:`cyrenza.app_worker` defaults ``ENTRYPOINT_MODE`` to
    ``"worker"`` when unset.
  * :mod:`cyrenza.app_worker` refuses to start with
    ``ENTRYPOINT_MODE=api`` (exits 2) — that combination would
    leave the process doing nothing useful.
"""
from __future__ import annotations

import os
import sys
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from cyrenza.config import Settings, should_start_background_loops


# ---------------------------------------------------------------------------
# Pure helper.
# ---------------------------------------------------------------------------


class TestShouldStartBackgroundLoops:

    def test_all_starts_background_loops(self):
        assert should_start_background_loops("all") is True

    def test_worker_starts_background_loops(self):
        assert should_start_background_loops("worker") is True

    def test_api_does_not_start_background_loops(self):
        assert should_start_background_loops("api") is False

    def test_empty_string_does_not_start_background_loops(self):
        assert should_start_background_loops("") is False

    def test_unknown_mode_does_not_start_background_loops(self):
        """Safer default — unknown modes don't accidentally duplicate
        background work across multiple replicas."""
        assert should_start_background_loops("nonsense-mode") is False


# ---------------------------------------------------------------------------
# Settings field.
# ---------------------------------------------------------------------------


class TestSettingsEntrypointMode:

    def test_default_is_all_for_backward_compat(self, monkeypatch):
        # Ensure ENTRYPOINT_MODE env is not set so we see the actual
        # default rather than an overlay.
        monkeypatch.delenv("ENTRYPOINT_MODE", raising=False)
        s = Settings()
        assert s.entrypoint_mode == "all"

    @pytest.mark.parametrize("mode", ["api", "worker", "all"])
    def test_accepts_valid_modes(self, mode):
        s = Settings(entrypoint_mode=mode)
        assert s.entrypoint_mode == mode

    def test_rejects_invalid_mode(self):
        with pytest.raises(ValidationError):
            Settings(entrypoint_mode="nonsense")


# ---------------------------------------------------------------------------
# app_worker.main() behaviour.
# ---------------------------------------------------------------------------


class TestAppWorkerMain:

    def test_main_refuses_api_mode_exits_2(self, monkeypatch):
        """If ENTRYPOINT_MODE=api is explicitly set, the worker module
        refuses to start — the combination is meaningless (no HTTP
        routing AND no background loops)."""
        monkeypatch.setenv("ENTRYPOINT_MODE", "api")
        # Wipe any cached import so setdefault inside main() sees the
        # fresh env.
        sys.modules.pop("cyrenza.app_worker", None)
        from cyrenza.app_worker import main

        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 2

    def test_main_sets_entrypoint_mode_to_worker_when_unset(
        self, monkeypatch,
    ):
        """When the env var isn't set, main() should force it to
        ``worker`` before handing off to uvicorn."""
        monkeypatch.delenv("ENTRYPOINT_MODE", raising=False)
        sys.modules.pop("cyrenza.app_worker", None)
        from cyrenza.app_worker import main

        # Mock uvicorn.run so we don't actually spin a server up during
        # tests; just capture the fact that main() got past the guard.
        with patch("uvicorn.run") as mock_run:
            main()
            assert os.environ.get("ENTRYPOINT_MODE") == "worker"
            mock_run.assert_called_once()
            # Verify uvicorn is pointed at the main app, single-worker
            # (so scheduler isn't duplicated across uvicorn replicas
            # inside this container).
            kwargs = mock_run.call_args.kwargs
            assert kwargs["workers"] == 1

    def test_main_preserves_existing_worker_mode(self, monkeypatch):
        """If ENTRYPOINT_MODE=worker is already set, main() is a no-op
        on the env."""
        monkeypatch.setenv("ENTRYPOINT_MODE", "worker")
        sys.modules.pop("cyrenza.app_worker", None)
        from cyrenza.app_worker import main

        with patch("uvicorn.run") as mock_run:
            main()
            assert os.environ.get("ENTRYPOINT_MODE") == "worker"
            mock_run.assert_called_once()

    def test_main_preserves_existing_all_mode_override(self, monkeypatch):
        """An operator who explicitly sets ENTRYPOINT_MODE=all (e.g. for
        targeted testing of the legacy path) should not be overridden."""
        monkeypatch.setenv("ENTRYPOINT_MODE", "all")
        sys.modules.pop("cyrenza.app_worker", None)
        from cyrenza.app_worker import main

        with patch("uvicorn.run") as mock_run:
            main()
            # setdefault does not override an existing value.
            assert os.environ.get("ENTRYPOINT_MODE") == "all"
            mock_run.assert_called_once()
