FROM python:3.12-slim AS builder

WORKDIR /app

# Compile dependencies only in the build stage.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENTRYPOINT_MODE=all

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv

# The Vault parser runs under bubblewrap with a libseccomp filter. Tesseract is
# the local OCR fallback used for scanned CRE documents.
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    bubblewrap \
    fonts-dejavu-core \
    libseccomp2 \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

# Copy only runtime-owned source. The build context excludes local secrets,
# tests, documentation, repository metadata, and development state.
COPY cyrenza ./cyrenza
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

# Deployment mode switch (T-AE Phase 0 P0.4).
#
#   ENTRYPOINT_MODE=api    → multi-worker uvicorn. Scheduler + sync
#                            engine + watcher tick DO NOT run (the
#                            sibling worker service owns those).
#   ENTRYPOINT_MODE=worker → single-worker uvicorn via app_worker.py.
#                            All background loops active; HTTP routes
#                            mounted for Cloud Run health checks only.
#   ENTRYPOINT_MODE=all    → legacy single-process behaviour (dev
#                            default). Everything runs in one
#                            multi-worker uvicorn.
#
# Production should deploy two Cloud Run services from this image,
# one in api mode and one in worker mode. Default stays "all" for
# back-compat with existing single-service deployments.
RUN groupadd --system --gid 10001 cyrenza \
    && useradd --system --uid 10001 --gid cyrenza --home-dir /nonexistent \
        --shell /usr/sbin/nologin cyrenza \
    && chown -R cyrenza:cyrenza /app

USER 10001:10001

EXPOSE 8000

# The entrypoint script branches on ENTRYPOINT_MODE. Using sh -c so
# the env var is expanded at container start, not at image build.
CMD ["sh", "-c", "if [ \"$ENTRYPOINT_MODE\" = \"worker\" ]; then exec python -m cyrenza.app_worker; else exec uvicorn cyrenza.app:app --host 0.0.0.0 --port 8000 --workers 4 --timeout-keep-alive 65; fi"]
