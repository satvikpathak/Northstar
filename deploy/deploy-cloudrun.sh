#!/usr/bin/env bash
# Deploy both Cloud Run services from images already in Artifact Registry. Used by .github/workflows/deploy.yml;
# the owner can run it by hand too (logged in with gcloud). Prints the previous serving revisions so a failed smoke
# test can roll back to them (deploy/rollback.sh).
#
# Needs: PROJECT_ID REGION API_IMAGE WEB_IMAGE SHORT_SHA API_SA WEB_SA PUBLIC_URL
# Optional: MAX_DAILY_COST_USD_GLOBAL (3.0) MAX_DAILY_COST_USD_PER_PROJECT (1.0) MAX_RUNS_PER_HOUR_PER_USER (10)
#           AGENT_RUN_RATE_LIMIT_IP (10)
set -euo pipefail
cd "$(dirname "$0")/.."
source deploy/config.sh
need_project
for v in API_IMAGE WEB_IMAGE SHORT_SHA API_SA WEB_SA PUBLIC_URL; do [ -n "${!v:-}" ] || die "$v is not set"; done
command -v envsubst >/dev/null || die "envsubst is missing (apt-get install gettext-base)"

# Spend guards for the one Claude API key (the site is public). MAX_DAILY_COST_USD_GLOBAL is read by the API once
# the global daily guard from branch fix/real-api is merged; until then the variable is simply ignored.
export MAX_DAILY_COST_USD_GLOBAL="${MAX_DAILY_COST_USD_GLOBAL:-3.0}"
export MAX_DAILY_COST_USD_PER_PROJECT="${MAX_DAILY_COST_USD_PER_PROJECT:-1.0}"
export MAX_RUNS_PER_HOUR_PER_USER="${MAX_RUNS_PER_HOUR_PER_USER:-10}"
export AGENT_RUN_RATE_LIMIT_IP="${AGENT_RUN_RATE_LIMIT_IP:-10}"
export REGION API_IMAGE WEB_IMAGE SHORT_SHA API_SA WEB_SA PUBLIC_URL

# Pin each secret to its newest ENABLED version number, never "latest": a revision then keeps the exact secrets it
# was tested with, a half-finished secret edit never reaches running instances, and a rollback brings back the old
# secret versions too.
pin() {
  local v
  v="$(g secrets versions list "$1" --filter='state=ENABLED' --sort-by='~createTime' --limit=1 \
        --format='value(name.basename())')"
  [ -n "$v" ] || die "secret $1 has no enabled version (docs/DEPLOYMENT.md step 5)"
  printf '%s' "$v"
}
V_DATABASE_URL="$(pin "$SECRET_DATABASE_URL")"; V_JWT="$(pin "$SECRET_JWT")"; V_EDGE="$(pin "$SECRET_EDGE")"
V_ANTHROPIC="$(pin "$SECRET_ANTHROPIC")"; V_CRON="$(pin "$SECRET_CRON")"; V_FACULTY="$(pin "$SECRET_FACULTY")"
export V_DATABASE_URL V_JWT V_EDGE V_ANTHROPIC V_CRON V_FACULTY
echo "secret versions: db=$V_DATABASE_URL jwt=$V_JWT edge=$V_EDGE anthropic=$V_ANTHROPIC cron=$V_CRON faculty=$V_FACULTY"

serving() { g run services describe "$1" --region "$REGION" --format=json 2>/dev/null \
  | jq -r '[.status.traffic[]? | select(.percent > 0)][0].revisionName // empty'; }
PREV_API="$(serving "$API_SERVICE")"; PREV_WEB="$(serving "$WEB_SERVICE")"
echo "previous revisions: api=${PREV_API:-none} web=${PREV_WEB:-none}"

VARS='${REGION} ${API_IMAGE} ${WEB_IMAGE} ${SHORT_SHA} ${API_SA} ${WEB_SA} ${PUBLIC_URL} ${MAX_DAILY_COST_USD_GLOBAL} ${MAX_DAILY_COST_USD_PER_PROJECT} ${MAX_RUNS_PER_HOUR_PER_USER} ${AGENT_RUN_RATE_LIMIT_IP} ${V_DATABASE_URL} ${V_JWT} ${V_EDGE} ${V_ANTHROPIC} ${V_CRON} ${V_FACULTY}'
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
for svc in api web; do
  envsubst "$VARS" < "deploy/cloudrun/${svc}.service.yaml" > "$work/${svc}.yaml"
  ! grep -q '\${' "$work/${svc}.yaml" || die "unfilled placeholder in ${svc}.service.yaml"
done

# API first: the web app only renders pages, and a new page may call a new API route.
log "deploy $API_SERVICE"
g run services replace "$work/api.yaml" --region "$REGION"
log "deploy $WEB_SERVICE"
g run services replace "$work/web.yaml" --region "$REGION"

API_URL="$(g run services describe "$API_SERVICE" --region "$REGION" --format='value(status.url)')"
WEB_URL="$(g run services describe "$WEB_SERVICE" --region "$REGION" --format='value(status.url)')"
echo "api=$API_URL web=$WEB_URL"
if [ -n "${GITHUB_OUTPUT:-}" ]; then
  { echo "api_url=$API_URL"; echo "web_url=$WEB_URL"; echo "prev_api=$PREV_API"; echo "prev_web=$PREV_WEB"; } >> "$GITHUB_OUTPUT"
fi
