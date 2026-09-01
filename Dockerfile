FROM python:3.12.11-slim-bookworm AS builder

WORKDIR /app

# Compile dependencies only in the build stage.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
RUN python -m pip install --no-cache-dir uv==0.8.19 \
    && uv export --frozen --no-dev --no-emit-project \
        --format requirements-txt --output-file /tmp/runtime-requirements.txt \
    && python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --require-hashes \
        -r /tmp/runtime-requirements.txt

FROM python:3.12.11-slim-bookworm AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv

# The Vault parser runs under bubblewrap with a libseccomp filter. Tesseract is
# the local OCR fallback used for scanned CRE documents. LibreOffice performs
# isolated conversion of legacy OLE DOC/XLS sources before interpretation.
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    bubblewrap \
        fonts-dejavu-core \
        libseccomp2 \
        libreoffice-calc \
        libreoffice-writer \
        tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

# Copy only runtime-owned source. The build context excludes local secrets,
# tests, documentation, repository metadata, and development state.
COPY cyrenza ./cyrenza
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

# Cyrenza runs one FastAPI service in one process. The supervised scheduler,
# source-sync loop, SSE request path, and CRE transaction APIs share that
# process; durable rows provide crash recovery.
RUN groupadd --system --gid 10001 cyrenza \
    && useradd --system --uid 10001 --gid cyrenza --home-dir /nonexistent \
        --shell /usr/sbin/nologin cyrenza \
    && chown -R cyrenza:cyrenza /app

USER 10001:10001

EXPOSE 8000

CMD ["uvicorn", "cyrenza.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--timeout-keep-alive", "65"]
