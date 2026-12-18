#!/usr/bin/env bash
# Post-deploy smoke test (run by .github/workflows/deploy.yml and smoke.yml; works locally against `wrangler dev`).
# Proves the site works AND that the origin lock is enforcing: the public Render URL refuses requests without the
# edge secret and accepts them with it, and the web Worker has no public URL.
#
#   EDGE_SECRET=... deploy/smoke.sh <public-url> <api-origin-url> [expected-api-commit]
#     public-url          https://northstar-edge.<account>.workers.dev (or the custom domain)
#     api-origin-url      https://northstar-api-62wr.onrender.com
#     expected-api-commit optional: the git commit Render should be serving (/api/health "revision", 12 chars)
#   WEB_WORKERS_DEV_URL=https://northstar-web.<account>.workers.dev (optional) checks that it serves nothing.
#   SMOKE_SCOPE=web skips every check that needs the API (deploy.yml gates on this part: Render deploys the API only
#   after that workflow passes, so a check of the OLD, broken API must not block the commit that fixes it).
#
# EDGE_SECRET comes from the environment, never from argv (argv is visible in `ps` and CI logs); curl reads the
# header from a file descriptor.
# ok and bad only echo, so "test && ok || bad" is a safe if-then-else here.
# shellcheck disable=SC2015
set -uo pipefail
PUBLIC="${1:?public url}"; API="${2:?api origin url}"; EXPECT_REV="${3:-}"
PUBLIC="${PUBLIC%/}"; API="${API%/}"
: "${EDGE_SECRET:?EDGE_SECRET must be set in the environment}"
fail=0
bad() { echo "FAIL: $*"; fail=1; }
ok() { echo "ok:   $*"; }
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 90 "$@"; }
with_secret() { curl -s --max-time 90 -H @<(printf 'x-pp-edge-secret: %s\n' "$EDGE_SECRET") "$@"; }

SCOPE="${SMOKE_SCOPE:-all}"
if [ "$SCOPE" != web ]; then
# The free Render service may be asleep (it wakes in about a minute) and Neon may be suspended: wait up to ~4 minutes.
for _ in $(seq 1 48); do
  health="$(curl -fsS --max-time 15 "$PUBLIC/api/health" 2>/dev/null)" && [ "$(jq -r .status <<<"$health" 2>/dev/null)" = ok ] && break
  health=""
  sleep 5
done
echo "public health: ${health:-<none>}"
[ -n "${health:-}" ] || { echo "FAIL: $PUBLIC/api/health never answered"; exit 1; }
[ "$(jq -r .edge <<<"$health")" = "true" ] && ok "Worker sends the right edge secret (edge:true)" \
  || bad "public /api/health says edge:false: the Worker's EDGE_SECRET does not match the API's"
if [ -n "$EXPECT_REV" ]; then
  rev="$(jq -r .revision <<<"$health")"
  [ "$rev" = "${EXPECT_REV:0:12}" ] && ok "API serves commit $rev" || bad "API serves commit $rev, expected ${EXPECT_REV:0:12}"
fi

ready="$(curl -sS --max-time 60 "$PUBLIC/api/ready")"
[ "$(jq -r .db <<<"$ready" 2>/dev/null)" = "true" ] && ok "database reachable, one query took $(jq -r .db_ms <<<"$ready") ms (/api/ready)" || bad "/api/ready: $ready"

# Origin lock: the gate must be ENFORCING on the public Render URL.
c="$(code "$API/api/auth/me")";               [ "$c" = 403 ] && ok "API origin without secret -> 403" || bad "API origin without secret -> $c (gate not enforcing)"
c="$(code -H 'x-pp-edge-secret: wrong' "$API/api/auth/me")"; [ "$c" = 403 ] && ok "API origin wrong secret -> 403" || bad "API origin wrong secret -> $c"
c="$(code "$API/api/health/x")";              [ "$c" = 403 ] && ok "API origin /api/health/x -> 403 (only the exact path is exempt)" || bad "/api/health/x -> $c"
c="$(code "$API/docs")";                      [ "$c" = 403 ] && ok "API origin /docs -> 403" || bad "API origin /docs -> $c"
c="$(with_secret -o /dev/null -w '%{http_code}' "$API/api/auth/me")"; [ "$c" = 401 ] && ok "API origin with secret -> 401 (gate passes, login needed)" || bad "API origin with secret -> $c"
c="$(with_secret -o /dev/null -w '%{http_code}' "$API/openapi.json")"; [ "$c" = 404 ] && ok "no OpenAPI schema in production" || bad "API origin /openapi.json with secret -> $c"
c="$(code "$PUBLIC/api/auth/me")";   [ "$c" = 401 ] && ok "/api/auth/me -> 401" || bad "/api/auth/me -> $c"
acsp="$(curl -sS -D - -o /dev/null --max-time 60 "$PUBLIC/api/health" | grep -i '^content-security-policy:' || true)"
grep -q "frame-ancestors 'none'" <<<"$acsp" && ok "API answers may not be framed" || bad "API frame-ancestors is not 'none'"
fi  # end of the API checks

if [ -n "${WEB_WORKERS_DEV_URL:-}" ]; then
  c="$(code "${WEB_WORKERS_DEV_URL%/}/")"; [ "$c" != 200 ] && ok "web Worker has no public URL ($c)" || bad "web Worker answers 200 on workers.dev"
fi

# Through the edge: pages, headers, API, scanner paths, docs.
hdr="$(curl -sS -D - -o /tmp/smoke-home.html --max-time 30 "$PUBLIC/")"
grep -qi '^HTTP/[0-9.]* 200' <<<"$hdr" && ok "/ -> 200" || bad "/ is not 200"
csp="$(grep -i '^content-security-policy:' <<<"$hdr")"
grep -q "nonce-" <<<"$csp" && ok "nonce CSP on /" || bad "no nonce CSP on /"
grep -Eq "script-src[^;]*'unsafe-inline'" <<<"$csp" && bad "script-src allows unsafe-inline" || ok "no unsafe-inline scripts"
# Framing: only the app and the owner's portfolio may frame pages; key, account and admin pages and API answers
# nobody else. X-Frame-Options is not sent (it cannot name an allowed site; frame-ancestors decides).
grep -q "frame-ancestors 'self' https://portfolio-n-lilac.vercel.app;" <<<"$csp" && ok "/ may be framed by the portfolio only" \
  || bad "/ frame-ancestors is not 'self' + the portfolio"
grep -qi '^x-frame-options:' <<<"$hdr" && bad "x-frame-options present (it would override the portfolio allowance)" \
  || ok "no x-frame-options"
scsp="$(curl -sS -D - -o /dev/null --max-time 30 "$PUBLIC/settings" | grep -i '^content-security-policy:')"
grep -q "frame-ancestors 'self';" <<<"$scsp" && ok "/settings may not be framed by other sites" || bad "/settings frame-ancestors is not 'self'"
for p in /admin/agents /welcome; do
  pcsp="$(curl -sS -D - -o /dev/null --max-time 30 "$PUBLIC$p" | grep -i '^content-security-policy:')"
  grep -q "frame-ancestors 'self';" <<<"$pcsp" && ok "$p may not be framed by other sites" || bad "$p frame-ancestors is not 'self'"
done
for h in 'strict-transport-security: max-age=63072000' 'x-content-type-options: nosniff' \
         'referrer-policy:' 'permissions-policy:' 'cross-origin-opener-policy:'; do
  grep -qi "^$h" <<<"$hdr" && ok "header $h" || bad "missing header $h"
done
grep -qi '^x-powered-by:' <<<"$hdr" && bad "x-powered-by present" || ok "no x-powered-by"
grep -Eqi '^cache-control:.*(no-store|private)' <<<"$hdr" && ok "HTML not cacheable by a CDN" || bad "HTML cache-control is public"
asset="$(grep -oE '/_next/static/[^"]+\.js' /tmp/smoke-home.html | head -1)"
if [ -n "$asset" ]; then
  ah="$(curl -sS -D - -o /dev/null --max-time 30 "$PUBLIC$asset")"
  grep -qi '^cache-control:.*immutable' <<<"$ah" && ok "$asset is immutable-cached" || bad "$asset is not immutable"
fi
for p in /.env /.git/config /wp-login.php /docs /openapi.json /redoc; do
  c="$(code "$PUBLIC$p")"; [ "$c" = 404 ] && ok "$p -> 404" || bad "$p -> $c"
done
exit $fail
