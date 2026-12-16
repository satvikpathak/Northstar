#!/usr/bin/env bash
# Send 100% of traffic back to earlier Cloud Run revisions (takes seconds). The revisions keep the secret versions
# they were deployed with. The database needs nothing: the schema only ever gains tables and columns.
#   deploy/rollback.sh                          # lists the recent revisions of both services
#   deploy/rollback.sh <api-revision> <web-revision>
# The Worker: `cd edge && npx wrangler rollback` (pick the previous version), only if the Worker itself changed.
set -euo pipefail
cd "$(dirname "$0")/.."
source deploy/config.sh
need_project
if [ $# -eq 0 ]; then
  for s in "$API_SERVICE" "$WEB_SERVICE"; do
    log "$s"
    g run revisions list --service "$s" --region "$REGION" --limit 5 \
      --format='table(metadata.name, metadata.creationTimestamp, metadata.labels.commit, status.conditions[0].status)'
  done
  echo; echo "usage: deploy/rollback.sh <api-revision> <web-revision>"
  exit 0
fi
[ $# -eq 2 ] || die "usage: deploy/rollback.sh <api-revision> <web-revision>"
g run services update-traffic "$API_SERVICE" --region "$REGION" --to-revisions "$1=100"
g run services update-traffic "$WEB_SERVICE" --region "$REGION" --to-revisions "$2=100"
echo "Rolled back: $API_SERVICE -> $1, $WEB_SERVICE -> $2"
