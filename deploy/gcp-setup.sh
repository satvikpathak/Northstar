#!/usr/bin/env bash
# ONE-TIME Google Cloud setup for ProjectPilot (docs/DEPLOYMENT.md, owner step 4). The owner runs it once from
# Cloud Shell or any machine with gcloud, logged in as the project owner. Safe to rerun: every step skips what
# already exists. It creates NO secret values: secrets are created empty and filled in the console (step 5).
#
#   PROJECT_ID=my-project GITHUB_REPO=owner/ProjectPilot BILLING_ACCOUNT=XXXXXX-XXXXXX-XXXXXX \
#     PUBLIC_URL=https://projectpilot-edge.<account>.workers.dev deploy/gcp-setup.sh
#
# What it does, in order:
#   1. turns on the APIs it needs
#   2. Artifact Registry repo + cleanup policy (keep the newest 3 images, delete older ones after 1 day)
#   3. service accounts: one for the API, one for the web app, one for GitHub Actions
#   4. empty Secret Manager secrets, and who may read which
#   5. Workload Identity Federation: GitHub Actions on main of this repo can deploy, with no JSON key anywhere
#   6. Cloud Scheduler: keep-warm ping every 5 minutes, weekly check-in (both need PUBLIC_URL; created paused)
#   7. a $1 monthly budget alert (needs BILLING_ACCOUNT)
set -euo pipefail
cd "$(dirname "$0")/.."
source deploy/config.sh
need_project
command -v gcloud >/dev/null || die "gcloud is not installed"

log "project $PROJECT_ID, region $REGION"
PROJECT_NUMBER="$(g projects describe "$PROJECT_ID" --format='value(projectNumber)')"
API_SA="${API_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
WEB_SA="${WEB_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOY_SA="${DEPLOY_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

log "1/7 APIs"
g services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
  cloudscheduler.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  billingbudgets.googleapis.com logging.googleapis.com

log "2/7 Artifact Registry repo $REPO with a cleanup policy"
# Free tier is 0.5 GB of storage. One API image is ~300 MB compressed (model included) and one web image ~60 MB,
# so keeping 3 versions of each could go just over: keep the newest 3 per image, delete anything older than a day.
if ! g artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1; then
  g artifacts repositories create "$REPO" --location "$REGION" --repository-format docker \
    --description "ProjectPilot images"
fi
policy="$(mktemp)"; trap 'rm -f "$policy"' EXIT
cat > "$policy" <<'JSON'
[
  {"name": "keep-newest-3", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 3}},
  {"name": "delete-older", "action": {"type": "Delete"}, "condition": {"tagState": "any", "olderThan": "1d"}}
]
JSON
g artifacts repositories set-cleanup-policies "$REPO" --location "$REGION" --policy "$policy" --no-dry-run >/dev/null

log "3/7 service accounts"
for sa in "$API_SA_NAME" "$WEB_SA_NAME" "$DEPLOY_SA_NAME"; do
  g iam service-accounts describe "${sa}@${PROJECT_ID}.iam.gserviceaccount.com" >/dev/null 2>&1 \
    || g iam service-accounts create "$sa" --display-name "ProjectPilot ${sa}"
done
# The deployer may: manage Cloud Run services, push images, run services as the two runtime accounts, and see
# secret metadata (to pin version numbers) and read the edge secret (smoke test). It cannot read any other value.
g projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$DEPLOY_SA" --role roles/run.admin \
  --condition None >/dev/null
g artifacts repositories add-iam-policy-binding "$REPO" --location "$REGION" \
  --member "serviceAccount:$DEPLOY_SA" --role roles/artifactregistry.writer >/dev/null
for runtime_sa in "$API_SA" "$WEB_SA"; do
  g iam service-accounts add-iam-policy-binding "$runtime_sa" \
    --member "serviceAccount:$DEPLOY_SA" --role roles/iam.serviceAccountUser >/dev/null
done

log "4/7 secrets (created EMPTY; fill them in the console: docs/DEPLOYMENT.md step 5)"
for s in $API_SECRETS; do
  g secrets describe "$s" >/dev/null 2>&1 || g secrets create "$s" --replication-policy user-managed --locations "$REGION"
  g secrets add-iam-policy-binding "$s" --member "serviceAccount:$API_SA" \
    --role roles/secretmanager.secretAccessor >/dev/null
  g secrets add-iam-policy-binding "$s" --member "serviceAccount:$DEPLOY_SA" \
    --role roles/secretmanager.viewer >/dev/null # metadata only: which versions exist
done
for sa in "$WEB_SA" "$DEPLOY_SA"; do
  g secrets add-iam-policy-binding "$SECRET_EDGE" --member "serviceAccount:$sa" \
    --role roles/secretmanager.secretAccessor >/dev/null
done

log "5/7 Workload Identity Federation for GitHub Actions ($GITHUB_REPO, main, deploy.yml only)"
g iam workload-identity-pools describe "$WIF_POOL" --location global >/dev/null 2>&1 \
  || g iam workload-identity-pools create "$WIF_POOL" --location global --display-name "GitHub Actions"
if ! g iam workload-identity-pools providers describe "$WIF_PROVIDER" --location global \
  --workload-identity-pool "$WIF_POOL" >/dev/null 2>&1; then
  g iam workload-identity-pools providers create-oidc "$WIF_PROVIDER" --location global \
    --workload-identity-pool "$WIF_POOL" --display-name "ProjectPilot main" \
    --issuer-uri "https://token.actions.githubusercontent.com" \
    --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition "assertion.repository == '${GITHUB_REPO}' && assertion.ref == 'refs/heads/main' && assertion.workflow_ref.startsWith('${GITHUB_REPO}/.github/workflows/deploy.yml@')"
fi
g iam service-accounts add-iam-policy-binding "$DEPLOY_SA" --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL}/attribute.repository/${GITHUB_REPO}" >/dev/null

log "6/7 Cloud Scheduler (created PAUSED; resume after the first deploy: docs/DEPLOYMENT.md step 9)"
if [ -z "$PUBLIC_URL" ]; then
  echo "PUBLIC_URL is not set: skipped. Rerun with PUBLIC_URL=https://projectpilot-edge.<account>.workers.dev"
else
  case "$PUBLIC_URL" in https://*/) die "PUBLIC_URL must not end with /" ;; https://*) ;; *) die "PUBLIC_URL must be https" ;; esac
  # Free: 3 jobs per BILLING ACCOUNT (shared by every project on it); $0.10 per extra job per month.
  # Keep-warm: /api/health never touches the database, so Neon still scales to zero when nobody uses the app.
  upsert_job() { # name schedule uri method [extra args...]
    local name="$1" schedule="$2" uri="$3" method="$4"; shift 4
    if g scheduler jobs describe "$name" --location "$REGION" >/dev/null 2>&1; then
      g scheduler jobs update http "$name" --location "$REGION" --schedule "$schedule" --uri "$uri" \
        --http-method "$method" "$@" >/dev/null
    else
      g scheduler jobs create http "$name" --location "$REGION" --schedule "$schedule" --time-zone Etc/UTC \
        --uri "$uri" --http-method "$method" --attempt-deadline 30m --max-retry-attempts 0 "$@" >/dev/null
      g scheduler jobs pause "$name" --location "$REGION" >/dev/null
    fi
  }
  upsert_job pp-keep-warm "*/5 * * * *" "${PUBLIC_URL}/api/health" GET
  # The weekly check-in goes through the Worker like any request (it adds the edge secret) and proves itself with
  # the cron secret. The header value is read from Secret Manager here, never typed or printed.
  if cron="$(g secrets versions access latest --secret "$SECRET_CRON" 2>/dev/null)" && [ -n "$cron" ]; then
    upsert_job pp-weekly-checkin "0 9 * * MON" "${PUBLIC_URL}/api/cron/checkin" POST \
      --update-headers "Authorization=Bearer ${cron}"
    unset cron
  else
    echo "secret $SECRET_CRON has no value yet: fill it (step 5) and rerun to create the check-in job"
  fi
fi

log "7/7 budget alert"
if [ -z "$BILLING_ACCOUNT" ]; then
  echo "BILLING_ACCOUNT is not set: skipped (gcloud billing accounts list)."
elif grep -qx "projectpilot-1usd" <<<"$(gcloud billing budgets list --billing-account "$BILLING_ACCOUNT" \
  --format='value(displayName)' 2>/dev/null)"; then
  echo "budget projectpilot-1usd exists"
else
  # $1 a month on this project only; ${BUDGET_EMAIL_NOTE}. Alerts do not stop spending: they tell you.
  gcloud billing budgets create --billing-account "$BILLING_ACCOUNT" --display-name projectpilot-1usd \
    --budget-amount 1USD --filter-projects "projects/${PROJECT_ID}" \
    --threshold-rule percent=0.5 --threshold-rule percent=0.9 --threshold-rule percent=1.0 \
    --threshold-rule percent=1.0,basis=forecasted-spend >/dev/null
fi

echo
echo "Done. Put these in GitHub -> Settings -> Secrets and variables -> Actions -> Variables (none is secret):"
echo "  GCP_PROJECT_ID=${PROJECT_ID}"
echo "  GCP_REGION=${REGION}"
echo "  GCP_WIF_PROVIDER=projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL}/providers/${WIF_PROVIDER}"
echo "  GCP_DEPLOY_SA=${DEPLOY_SA}"
echo "  GCP_API_SA=${API_SA}"
echo "  GCP_WEB_SA=${WEB_SA}"
