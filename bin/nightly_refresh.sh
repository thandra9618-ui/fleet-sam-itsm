#!/usr/bin/env bash
# Nightly fleet refresh: usage rollup -> MySQL load + KPI snapshot -> models -> Tableau extracts -> static site.
# Scheduled by bin/crontab.txt. Safe to rerun: every step is idempotent. One run at a time (flock).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${LOG_DIR:-$ROOT/logs}"
LOCK="${LOCK:-/tmp/fleet_nightly.lock}"
PY="${PYTHON:-python3}"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/nightly_$(date +%Y%m%d).log"

exec 9>"$LOCK"
if ! flock -n 9; then
  echo "$(date -Is) another refresh is running, exiting" >>"$LOG"
  exit 0
fi

log()  { echo "$(date -Is) $*" | tee -a "$LOG"; }
step() { local name="$1"; shift; log "START $name"; local t0=$SECONDS
         if "$@" >>"$LOG" 2>&1; then log "OK    $name ($((SECONDS - t0))s)"; else log "FAIL  $name"; exit 1; fi; }
trap 'log "refresh aborted (exit $?)"' ERR

cd "$ROOT"
step "usage rollup (spark)"   "$PY" -m spark.usage_rollup
step "mysql load + kpis"      "$PY" -m fleet.pipeline --no-regenerate --no-spark
step "models"                 "$PY" -m fleet.analytics
step "tableau extracts"       "$PY" -m tableau.build_extracts
step "static site"            "$PY" bin/export_static.py
step "health check"           "$PY" -c "from webapp.app import app; r = app.test_client().get('/healthz'); assert r.status_code == 200, r.data; print(r.json)"

find "$LOG_DIR" -name 'nightly_*.log' -mtime +30 -delete
log "refresh complete"
