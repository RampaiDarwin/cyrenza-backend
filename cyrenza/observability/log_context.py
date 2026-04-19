"""Structured-log tenant context binding.

Every authenticated request should carry ``tenant_id``, ``user_id``,
and ``request_id`` on every structlog emission. The ASGI middleware at
:class:`cyrenza.app.RequestLoggingMiddleware` binds ``request_id`` at
the HTTP boundary; :func:`cyrenza.auth.middleware.get_current_user`
calls :func:`bind_tenant_context` as soon as auth resolves so every
downstream log line in the same request-scoped task picks up the
identity without the call site having to pass it in.

``structlog.contextvars`` is task-local by default — the binding
automatically clears when the task ends, so request-bound values never
leak into scheduler / background-task loops.
"""

from __future__ import annotations

import structlog


def bind_tenant_context(tenant_id: str, user_id: str) -> None:
    """Bind tenant_id and user_id into structlog contextvars.

    Idempotent — safe to call multiple times per request. Downstream
    code that binds additional keys (e.g. ``stream_id`` in the agentic
    loop) stacks on top without clobbering these.
    """
    structlog.contextvars.bind_contextvars(
        tenant_id=tenant_id,
        user_id=user_id,
    )


def clear_tenant_context() -> None:
    """Unbind tenant_id + user_id. Rarely needed — the ASGI middleware
    clears the entire context at the start of each HTTP request — but
    useful for tests and for background tasks that spawn their own task
    scope."""
    structlog.contextvars.unbind_contextvars("tenant_id", "user_id")
