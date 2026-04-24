"""Worker-process entrypoint (T-AE Phase 0 P0.4).

Runs the background loops — scheduler, connector sync engine, watcher
tick, eval runner, firm-knowledge ingest drain, event-loop lag sampler
— in a dedicated Cloud Run service separate from the request-path
service that fronts customer traffic.

Rationale: anchor-customer request load must not contend with Sunday
2am weekly eval runs, per-minute watcher firings, or the 60-second
scheduler tick. Splitting into two services from one image keeps the
deployment simple (one Dockerfile, one codebase) while giving each
workload its own autoscaling profile.

Usage:

    # Docker (Cloud Run / any container host)
    docker run -e ENTRYPOINT_MODE=worker cyrenza:latest

    # Local dev (rare — the "all" default is usually what you want)
    ENTRYPOINT_MODE=worker python -m cyrenza.app_worker

Health checks: the worker still binds HTTP on ``$PORT`` because Cloud
Run requires every revision to serve HTTP on the container port. The
standard ``/health`` and ``/metrics`` endpoints are available. Customer
traffic is NOT routed to this service — the sibling service in
``entrypoint_mode=api`` handles requests. FastAPI routes are mounted
here (same codebase) but unused in practice.

The one behavioural difference vs ``entrypoint_mode=all`` is that the
request-path service with ``entrypoint_mode=api`` does NOT start the
background loops, so there is exactly one place where the scheduler
runs (this process) rather than N where N = number of API replicas.
"""
from __future__ import annotations

import logging
import os
import sys


def main() -> None:
    """Entry-point for the worker container.

    Forces ``ENTRYPOINT_MODE=worker`` unless already set (an operator
    can override via env for targeted testing) and launches uvicorn
    against the main FastAPI app. All background loops start in the
    app's lifespan gated on the resolved ``entrypoint_mode``.
    """
    os.environ.setdefault("ENTRYPOINT_MODE", "worker")

    # Guard: refuse to start the worker if ENTRYPOINT_MODE is explicitly
    # set to "api". That would mean the scheduler + sync engine don't
    # run AND the HTTP path is unused — the process does nothing useful.
    mode = os.environ.get("ENTRYPOINT_MODE", "worker")
    if mode == "api":
        logging.basicConfig(level=logging.INFO)
        logging.error(
            "cyrenza.app_worker refuses to start with ENTRYPOINT_MODE=api. "
            "Either use entrypoint_mode=worker (background loops) or run "
            "uvicorn cyrenza.app:app directly for the api service."
        )
        sys.exit(2)

    # Deferred import — importing uvicorn unconditionally at module load
    # would pull the dep tree into any process that imports this file
    # for inspection (e.g. migrations, linters).
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(
        "cyrenza.app:app",
        host="0.0.0.0",
        port=port,
        log_level=os.environ.get("LOG_LEVEL", "info"),
        timeout_keep_alive=65,
        # Single worker — a worker-mode instance runs background loops
        # that should not be duplicated across uvicorn workers. The
        # sibling api-mode service can still scale multi-worker.
        workers=1,
    )


if __name__ == "__main__":
    main()
