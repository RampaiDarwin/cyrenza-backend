"""Unit tests for the chaos fault injectors themselves (Phase B5).

The chaos-weekly suite uses each injector to exercise Cyrenza's
graceful-degradation paths. These tests exercise the injectors
themselves — make sure they patch/unpatch correctly, fire at the
right call index, and restore prior state so one failing chaos test
doesn't contaminate the next.

Unmarked on purpose: these run in the default unit suite so a
regression in the injector harness fails fast, not weeks later
when chaos-weekly next runs.
"""

from __future__ import annotations

import asyncio

import pytest

import cyrenza.models  # noqa: F401

from .faults import (
    MalformedOutputError,
    ProviderKilledError,
    ToolTimeoutError,
    circuit_breaker_open,
    db_disconnect_on_write,
    kill_provider_midstream,
    malformed_model_output,
    tool_timeout,
)


class TestProviderKillInjector:
    """The injector uses ``patch(..., create=True)`` because
    ``stream_completion`` is not a module-level symbol in
    ``cyrenza.llm.providers`` in the test environment. Imports must
    therefore happen INSIDE the patched context."""

    @pytest.mark.asyncio
    async def test_yields_exact_chunk_count_then_raises(self):
        """after_chunks=N means N chunks get delivered, then the raise."""
        async with kill_provider_midstream(after_chunks=4):
            from cyrenza.llm.providers import stream_completion
            stream = await stream_completion(
                model="claude-haiku-4-5-20251001", messages=[],
            )
            collected = []
            with pytest.raises(ProviderKilledError):
                async for chunk in stream:
                    collected.append(chunk)
            assert len(collected) == 4

    @pytest.mark.asyncio
    async def test_after_chunks_zero_raises_immediately(self):
        """after_chunks=0 raises on the first __anext__."""
        async with kill_provider_midstream(after_chunks=0):
            from cyrenza.llm.providers import stream_completion
            stream = await stream_completion(model="x", messages=[])
            with pytest.raises(ProviderKilledError):
                await stream.__anext__()

    @pytest.mark.asyncio
    async def test_patch_is_scoped_to_context(self):
        """After the context exits, the patch is lifted — the
        ``create=True`` patch makes the symbol exist inside the
        context, and attempting to import outside must fail. That's
        the guarantee other tests rely on to not contaminate each
        other."""
        async with kill_provider_midstream(after_chunks=1):
            # Inside the context the symbol exists.
            from cyrenza.llm.providers import stream_completion
            assert stream_completion is not None

        # Outside, the symbol should not be on the module.
        import cyrenza.llm.providers as providers_mod
        assert not hasattr(providers_mod, "stream_completion"), (
            "kill_provider_midstream leaked stream_completion onto "
            "cyrenza.llm.providers — patch restoration is broken"
        )


class TestToolTimeoutInjector:
    @pytest.mark.asyncio
    async def test_hang_exceeds_wait_for_timeout(self):
        """The injected sleep is longer than the wait_for timeout, so
        wait_for must raise before the sleep completes."""
        async with tool_timeout(tool_name="vault_search", hang_seconds=0.1):
            from cyrenza.tools.vault_search import execute
            with pytest.raises((asyncio.TimeoutError, ToolTimeoutError)):
                await asyncio.wait_for(execute(), timeout=0.02)


class TestMalformedOutputInjector:
    @pytest.mark.asyncio
    async def test_only_nth_call_raises(self):
        """call_index=3 means calls 1 + 2 succeed, call 3 raises,
        call 4 succeeds again."""
        with malformed_model_output(call_index=3) as state:
            from cyrenza.llm.providers import complete_structured
            r1 = await complete_structured(model="x", messages=[])
            r2 = await complete_structured(model="x", messages=[])
            assert r1["ok"] is True
            assert r2["ok"] is True

            with pytest.raises(MalformedOutputError):
                await complete_structured(model="x", messages=[])

            r4 = await complete_structured(model="x", messages=[])
            assert r4["ok"] is True

            assert state["calls"] == 4

    @pytest.mark.asyncio
    async def test_call_counter_starts_at_zero(self):
        """Entering a new context must reset the call counter."""
        with malformed_model_output(call_index=1) as state_a:
            assert state_a["calls"] == 0

        with malformed_model_output(call_index=1) as state_b:
            assert state_b["calls"] == 0


class TestCircuitBreakerInjector:
    def test_enter_trips_to_open(self):
        from cyrenza.observability.circuit_breaker import CircuitState

        with circuit_breaker_open(provider="test-injector") as breaker:
            assert breaker.state == CircuitState.OPEN
            assert breaker.failure_threshold > 0

    def test_exit_restores_prior_state(self):
        """Restoration is exact: state, failure_count,
        last_failure_time all returned to what they were before."""
        from cyrenza.observability.circuit_breaker import (
            CircuitState,
            get_breaker,
        )

        breaker = get_breaker("test-injector-restore")
        # Seed a non-default state to prove the injector really
        # saves + restores rather than resetting to CLOSED-clean.
        breaker._state = CircuitState.HALF_OPEN
        breaker._failure_count = 3
        breaker._last_failure_time = 1234.5

        with circuit_breaker_open(provider="test-injector-restore"):
            pass

        assert breaker._state == CircuitState.HALF_OPEN
        assert breaker._failure_count == 3
        assert breaker._last_failure_time == 1234.5

        # Cleanup so this test doesn't leak into the next.
        breaker.reset()

    @pytest.mark.asyncio
    async def test_call_rejected_while_open(self):
        """An open breaker must raise on the next call(), not execute
        the wrapped coroutine."""
        from cyrenza.observability.circuit_breaker import CircuitOpenError

        ran = {"flag": False}

        async def _payload():
            ran["flag"] = True

        with circuit_breaker_open(provider="test-injector-reject") as breaker:
            with pytest.raises(CircuitOpenError):
                await breaker.call(_payload)
            assert ran["flag"] is False


class TestDbDisconnectInjector:
    @pytest.mark.asyncio
    async def test_first_commit_raises_second_succeeds(self, db_session):
        """Single-shot: the first commit after entering the context
        raises, subsequent commits work normally."""
        from sqlalchemy.exc import OperationalError

        async with db_disconnect_on_write(db_session) as state:
            assert state["flag"] is False
            with pytest.raises(OperationalError):
                await db_session.commit()
            assert state["flag"] is True

            # Second commit works.
            await db_session.rollback()
            await db_session.commit()

    @pytest.mark.asyncio
    async def test_commit_restored_after_context(self, db_session):
        """Leaving the context must restore commit to a working
        state — otherwise the next test that uses this session would
        hit a stale monkey-patch."""
        from sqlalchemy.exc import OperationalError

        async with db_disconnect_on_write(db_session):
            # During the context, next commit raises.
            with pytest.raises(OperationalError):
                await db_session.commit()
            await db_session.rollback()

        # After the context, commit works again (and doesn't raise
        # the OperationalError the injector was injecting).
        await db_session.commit()
