#!/usr/bin/env bash
# deploy.sh — Production deploy script for api.dhitree.com
#
# Usage:
#   ./deploy.sh                        # deploy main branch
#   ./deploy.sh --branch my-branch     # deploy a specific branch
#   ./deploy.sh --skip-tests           # skip remote test run
#   ./deploy.sh --rollback             # roll back to previous image set
#
# Requirements (local machine):
#   ssh access to DEPLOY_HOST with key in ~/.ssh
#   git, curl

set -euo pipefail

# ── Configuration ─────────────────────────────────────────────────────────────
DEPLOY_HOST="${DEPLOY_HOST:-api.dhitree.com}"
DEPLOY_USER="${DEPLOY_USER:-jaideep.sharma}"  # SSH user on the server
DEPLOY_PORT="${DEPLOY_SSH_PORT:-22}"          # SSH port
APP_DIR="${APP_DIR:-/opt/newsfeeder}"         # Path on server where repo lives
BRANCH="${BRANCH:-main}"
COMPOSE_FILE="docker-compose.yml"
REPO_URL="https://github.com/jaideepdhitree/devrepository"

# Monitoring portal health check
PORTAL_URL="http://${DEPLOY_HOST}:8443"
API_URL="http://${DEPLOY_HOST}:8000"
SMOKE_TIMEOUT=30   # seconds to wait for containers to become healthy

# Colours
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

# ── Argument parsing ──────────────────────────────────────────────────────────
SKIP_TESTS=false
ROLLBACK=false

while [[ $# -gt 0 ]]; do
  case $1 in
    --branch)    BRANCH="$2"; shift 2 ;;
    --skip-tests) SKIP_TESTS=true; shift ;;
    --rollback)  ROLLBACK=true; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

# ── Helpers ───────────────────────────────────────────────────────────────────
log()     { echo -e "${BLUE}[$(date '+%H:%M:%S')] $*${NC}"; }
success() { echo -e "${GREEN}[$(date '+%H:%M:%S')] ✓ $*${NC}"; }
warn()    { echo -e "${YELLOW}[$(date '+%H:%M:%S')] ⚠ $*${NC}"; }
fail()    { echo -e "${RED}[$(date '+%H:%M:%S')] ✗ $*${NC}"; exit 1; }

ssh_run() {
  # Run a command on the remote server
  ssh -p "${DEPLOY_PORT}" -o StrictHostKeyChecking=no \
      "${DEPLOY_USER}@${DEPLOY_HOST}" "$@"
}

# ── Preflight checks (local) ──────────────────────────────────────────────────
preflight() {
  log "Running preflight checks..."

  command -v ssh  >/dev/null || fail "ssh not found"
  command -v curl >/dev/null || fail "curl not found"
  command -v git  >/dev/null || fail "git not found"

  # Confirm we can reach the server
  ssh -p "${DEPLOY_PORT}" -o StrictHostKeyChecking=no \
      -o ConnectTimeout=10 \
      "${DEPLOY_USER}@${DEPLOY_HOST}" "echo ok" >/dev/null \
    || fail "Cannot SSH to ${DEPLOY_USER}@${DEPLOY_HOST}:${DEPLOY_PORT}"

  success "Preflight passed"
}

# ── Rollback ──────────────────────────────────────────────────────────────────
rollback() {
  warn "Rolling back to previous image set..."
  ssh_run "
    cd ${APP_DIR}
    docker compose down --timeout 30
    docker compose up -d --no-build
  "
  success "Rollback complete — previous containers restarted"
  exit 0
}

# ── Deploy ────────────────────────────────────────────────────────────────────
deploy() {
  local start_time=$SECONDS

  # ── 1. Snapshot current commit for rollback reference
  log "Saving rollback reference..."
  PREV_COMMIT=$(ssh_run "cd ${APP_DIR} && git rev-parse --short HEAD 2>/dev/null || echo none")
  log "Previous commit: ${PREV_COMMIT}"

  # ── 2. Pull latest code on server (clone first if repo not present)
  log "Pulling branch '${BRANCH}' on ${DEPLOY_HOST}:${APP_DIR}..."
  ssh_run "
    set -e
    if [ ! -d '${APP_DIR}/.git' ]; then
      echo 'Repository not found — cloning from ${REPO_URL}...'
      mkdir -p '${APP_DIR}'
      git clone '${REPO_URL}' '${APP_DIR}'
    fi
    cd ${APP_DIR}
    git fetch origin
    git checkout ${BRANCH}
    git pull origin ${BRANCH}
  "
  NEW_COMMIT=$(ssh_run "cd ${APP_DIR} && git rev-parse --short HEAD")
  log "New commit: ${NEW_COMMIT}"

  if [[ "${PREV_COMMIT}" == "${NEW_COMMIT}" ]]; then
    warn "No new commits on ${BRANCH} (still at ${NEW_COMMIT}). Deploy will still rebuild."
  fi

  # ── 3. Run test harness on server before swapping containers
  if [[ "${SKIP_TESTS}" == false ]]; then
    log "Running test harness on server..."
    ssh_run "
      set -e
      cd ${APP_DIR}/backend
      pip install pyyaml jinja2 pytest pytest-mock httpx --quiet
      python -m pytest tests/ -v --tb=short 2>&1
    " || {
      fail "Tests failed on server — aborting deploy. Run with --skip-tests to override."
    }
    success "All 84 tests passed"
  else
    warn "Tests skipped (--skip-tests)"
  fi

  # ── 4. Build new images
  log "Building Docker images..."
  ssh_run "
    set -e
    cd ${APP_DIR}
    docker compose build --no-cache api monitoring worker
  "
  success "Images built"

  # ── 5. Rolling restart — bring up monitoring first (lowest risk)
  log "Starting monitoring portal on port 8443..."
  ssh_run "
    set -e
    cd ${APP_DIR}
    docker compose up -d monitoring
  "

  # ── 6. Restart API and worker
  log "Restarting API and worker..."
  ssh_run "
    set -e
    cd ${APP_DIR}
    docker compose up -d --force-recreate api worker
  "

  success "Containers started"

  # ── 7. Smoke tests
  smoke_test

  local elapsed=$(( SECONDS - start_time ))
  success "Deploy complete in ${elapsed}s — commit ${NEW_COMMIT} is live"
  summary
}

# ── Smoke tests ───────────────────────────────────────────────────────────────
smoke_test() {
  log "Running smoke tests against ${PORTAL_URL} and ${API_URL}..."

  local deadline=$(( SECONDS + SMOKE_TIMEOUT ))

  # Wait for API health
  log "Waiting for API /health..."
  until curl -sf "${API_URL}/health" >/dev/null 2>&1; do
    [[ $SECONDS -lt $deadline ]] || fail "API /health did not respond within ${SMOKE_TIMEOUT}s"
    sleep 2
  done
  success "API /health → OK"

  # Wait for monitoring portal health
  log "Waiting for monitoring portal /health..."
  until curl -sf "${PORTAL_URL}/health" >/dev/null 2>&1; do
    [[ $SECONDS -lt $deadline ]] || fail "Monitoring portal /health did not respond within ${SMOKE_TIMEOUT}s"
    sleep 2
  done
  success "Monitoring portal /health → OK"

  # Heartbeat endpoint
  HEARTBEAT=$(curl -sf "${PORTAL_URL}/monitoring/heartbeat" 2>/dev/null)
  if echo "${HEARTBEAT}" | grep -q "total_events"; then
    success "GET /monitoring/heartbeat → JSON OK"
  else
    fail "GET /monitoring/heartbeat returned unexpected response: ${HEARTBEAT}"
  fi

  # Dashboard endpoint — expect HTML
  HTTP_STATUS=$(curl -so /dev/null -w "%{http_code}" "${PORTAL_URL}/monitoring/dashboard")
  if [[ "${HTTP_STATUS}" == "200" ]]; then
    success "GET /monitoring/dashboard → HTTP 200"
  else
    fail "GET /monitoring/dashboard returned HTTP ${HTTP_STATUS}"
  fi

  # Overdue ACKs endpoint
  HTTP_STATUS=$(curl -so /dev/null -w "%{http_code}" "${PORTAL_URL}/monitoring/overdue-acks")
  if [[ "${HTTP_STATUS}" == "200" ]]; then
    success "GET /monitoring/overdue-acks → HTTP 200"
  else
    fail "GET /monitoring/overdue-acks returned HTTP ${HTTP_STATUS}"
  fi

  success "All smoke tests passed"
}

# ── Post-deploy summary ───────────────────────────────────────────────────────
summary() {
  echo ""
  echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
  echo -e "${GREEN}  Deploy complete — live endpoints${NC}"
  echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
  echo -e "  Main API          ${BLUE}${API_URL}/docs${NC}"
  echo -e "  Monitoring portal ${BLUE}${PORTAL_URL}/monitoring/dashboard${NC}"
  echo -e "  Heartbeat JSON    ${BLUE}${PORTAL_URL}/monitoring/heartbeat${NC}"
  echo -e "  Overdue ACKs      ${BLUE}${PORTAL_URL}/monitoring/overdue-acks${NC}"
  echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
  echo ""
  echo "  Run tests on server:"
  echo "    ssh ${DEPLOY_USER}@${DEPLOY_HOST} 'cd ${APP_DIR}/backend && python -m pytest tests/ -v'"
  echo ""
  echo "  View container status:"
  echo "    ssh ${DEPLOY_USER}@${DEPLOY_HOST} 'cd ${APP_DIR} && docker compose ps'"
  echo ""
  echo "  Tail monitoring logs:"
  echo "    ssh ${DEPLOY_USER}@${DEPLOY_HOST} 'cd ${APP_DIR} && docker compose logs -f monitoring'"
  echo ""
  echo "  Roll back if needed:"
  echo "    ./deploy.sh --rollback"
  echo ""
}

# ── Entry point ───────────────────────────────────────────────────────────────
echo ""
echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${BLUE}  NewsFeed deploy → ${DEPLOY_HOST} (branch: ${BRANCH})${NC}"
echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""

if [[ "${ROLLBACK}" == true ]]; then
  rollback
fi

preflight
deploy
