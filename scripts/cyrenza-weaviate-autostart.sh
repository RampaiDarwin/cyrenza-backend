#!/bin/bash
# cyrenza-weaviate-autostart.sh
#
# Run at login by ~/Library/LaunchAgents/com.cyrenza.weaviate-autostart.plist.
# Ensures Docker Desktop is up, then brings the Weaviate dev container online
# so the Cyrenza backend's vault RAG path works without manual intervention.
#
# Idempotent: safe to run repeatedly. Logs to /tmp for inspection.

set -u

PROJECT_DIR="/Users/tumelorampai/Cyrenza-Backend-v4"
LOG_FILE="/tmp/cyrenza-weaviate-autostart.log"

log() {
    printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$LOG_FILE"
}

log "starting"

# 1. Start Docker Desktop if not already running.
if ! pgrep -f "MacOS/Docker Desktop" >/dev/null 2>&1; then
    log "Docker Desktop not running — launching"
    /usr/bin/open -a Docker
else
    log "Docker Desktop already running"
fi

# 2. Wait up to 120 seconds for the daemon to become responsive.
DAEMON_READY=0
for _ in $(seq 1 60); do
    if /usr/local/bin/docker info >/dev/null 2>&1; then
        DAEMON_READY=1
        break
    fi
    sleep 2
done

if [ "$DAEMON_READY" -ne 1 ]; then
    log "ERROR: Docker daemon did not respond within 120s; aborting"
    exit 1
fi

log "Docker daemon ready"

# 3. Start Weaviate via the project's docker-compose.
cd "$PROJECT_DIR" || {
    log "ERROR: cannot cd to $PROJECT_DIR"
    exit 1
}

if /usr/local/bin/docker compose up -d weaviate >>"$LOG_FILE" 2>&1; then
    log "weaviate up"
else
    log "ERROR: docker compose up -d weaviate failed"
    exit 1
fi

log "done"
exit 0
