FROM python:3.12-slim

WORKDIR /app

# Install system deps for document processing
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY . .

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
ENV ENTRYPOINT_MODE=all

EXPOSE 8000

# The entrypoint script branches on ENTRYPOINT_MODE. Using sh -c so
# the env var is expanded at container start, not at image build.
CMD ["sh", "-c", "if [ \"$ENTRYPOINT_MODE\" = \"worker\" ]; then exec python -m cyrenza.app_worker; else exec uvicorn cyrenza.app:app --host 0.0.0.0 --port 8000 --workers 4 --timeout-keep-alive 65; fi"]
