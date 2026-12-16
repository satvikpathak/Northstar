# shellcheck shell=bash disable=SC2034  # sourced by deploy/*.sh; the variables are used there
# Shared names for deploy/*.sh and the GitHub workflow (docs/DEPLOYMENT.md). Sourced, never run. Nothing here is
# secret. Override any value from the environment, e.g. `PROJECT_ID=my-proj deploy/gcp-setup.sh`.

PROJECT_ID="${PROJECT_ID:-}"
# Singapore: Neon has no India region (its nearest is AWS ap-southeast-1, Singapore), and every API request makes
# several database round trips, so the API must sit next to the database. Mumbai (asia-south1) would save ~25 ms
# to Indian users once per request but add ~35-60 ms to every query. See docs/DEPLOYMENT.md, "Why Singapore".
REGION="${REGION:-asia-southeast1}"
# The public URL users open (the Worker). Start with the free workers.dev URL; change to the custom domain later.
PUBLIC_URL="${PUBLIC_URL:-}"
GITHUB_REPO="${GITHUB_REPO:-satvikpathak/ProjectPilot}"
BILLING_ACCOUNT="${BILLING_ACCOUNT:-}" # only for the budget alert, e.g. 0X0X0X-0X0X0X-0X0X0X
BUDGET_EMAIL_NOTE="budget alerts go to the billing account's admins by email"

API_SERVICE="projectpilot-api"
WEB_SERVICE="projectpilot-web"
REPO="projectpilot"                                    # Artifact Registry repository
AR_HOST="${REGION}-docker.pkg.dev"

API_SA_NAME="pp-api-run"     # identity the API runs as: reads its secrets, nothing else
WEB_SA_NAME="pp-web-run"     # identity the web app runs as: reads the edge secret only
DEPLOY_SA_NAME="pp-deploy"   # identity GitHub Actions deploys as (keyless, Workload Identity Federation)
WIF_POOL="github"
WIF_PROVIDER="projectpilot-main"

# Secret Manager: one secret per value, created EMPTY by gcp-setup.sh and filled by the owner in the console.
# Six secrets with one version each = Secret Manager's free tier (6 active versions).
SECRET_DATABASE_URL="pp-database-url"     # Neon pooled URL with ?sslmode=require   -> API
SECRET_JWT="pp-jwt-secret"                # 64 random hex characters                -> API
SECRET_EDGE="pp-edge-secret"              # 64 random hex characters                -> API, web, deploy (smoke test)
SECRET_ANTHROPIC="pp-anthropic-api-key"   # the Claude API key                      -> API
SECRET_CRON="pp-cron-secret"              # 64 random hex characters                -> API, check-in job
SECRET_FACULTY="pp-faculty-invite-code"   # code faculty type to register            -> API
API_SECRETS="$SECRET_DATABASE_URL $SECRET_JWT $SECRET_EDGE $SECRET_ANTHROPIC $SECRET_CRON $SECRET_FACULTY"

g() { gcloud --project "$PROJECT_ID" "$@"; }
log() { printf '\n== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
need_project() { [ -n "$PROJECT_ID" ] || die "set PROJECT_ID (gcloud projects list)"; }
