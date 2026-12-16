#!/usr/bin/env bash
# Post-deploy smoke test (run by .github/workflows/deploy.yml; works locally against `wrangler dev` too).
# Proves the deploy works AND that the origin lock is enforcing: the raw Cloud Run URLs refuse requests without the
# edge secret, and accept them with it.
#
#   EDGE_SECRET=... deploy/smoke.sh <public-url> <api-origin-url> <web-origin-url>
#
# EDGE_SECRET comes from the environment, never from argv (argv is visible in `ps` and CI logs); curl reads the
# header from a file descriptor.
set -uo pipefail
PUBLIC="${1:?public url}"; API="${2:?api origin url}"; WEB="${3:?web origin url}"
PUBLIC="${PUBLIC%/}"; API="${API%/}"; WEB="${WEB%/}"
: "${EDGE_SECRET:?EDGE_SECRET must be set in the environment}"
fail=0
bad() { echo "FAIL: $*"; fail=1; }
ok() { echo "ok:   $*"; }
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$@"; }
with_secret() { curl -s --max-time 30 -H @<(printf 'x-pp-edge-secret: %s\n' "$EDGE_SECRET") "$@"; }

# The first request may meet a cold start (or Neon waking up): wait up to ~2 minutes.
for _ in $(seq 1 40); do
  health="$(curl -fsS --max-time 15 "$PUBLIC/api/health" 2>/dev/null)" && break
  sleep 3
done
echo "public health: ${health:-<none>}"
[ -n "${health:-}" ] || { echo "FAIL: $PUBLIC/api/health never answered"; exit 1; }
[ "$(jq -r .edge <<<"$health")" = "true" ] && ok "Worker sends the right edge secret (edge:true)" \
  || bad "public /api/health says edge:false: the Worker's EDGE_SECRET does not match the services'"

ready="$(curl -sS --max-time 30 "$PUBLIC/api/ready")"
[ "$(jq -r .db <<<"$ready" 2>/dev/null)" = "true" ] && ok "database reachable (/api/ready)" || bad "/api/ready: $ready"

# Origin lock: the gate must be ENFORCING on both raw origins.
c="$(code "$API/api/auth/me")";               [ "$c" = 403 ] && ok "API origin without secret -> 403" || bad "API origin without secret -> $c (gate not enforcing)"
c="$(code -H 'x-pp-edge-secret: wrong' "$API/api/auth/me")"; [ "$c" = 403 ] && ok "API origin wrong secret -> 403" || bad "API origin wrong secret -> $c"
c="$(code "$API/api/health/x")";              [ "$c" = 403 ] && ok "API origin /api/health/x -> 403 (only the exact path is exempt)" || bad "/api/health/x -> $c"
c="$(with_secret -o /dev/null -w '%{http_code}' "$API/api/auth/me")"; [ "$c" = 401 ] && ok "API origin with secret -> 401 (gate passes, login needed)" || bad "API origin with secret -> $c"
c="$(code "$WEB/")";                          case "$c" in 403|308) ok "web origin without secret -> $c";; *) bad "web origin without secret -> $c (gate not enforcing)";; esac
c="$(with_secret -o /dev/null -w '%{http_code}' "$WEB/")"; [ "$c" = 200 ] && ok "web origin with secret -> 200" || bad "web origin with secret -> $c"

# Through the edge: pages, headers, API, scanner paths, docs.
hdr="$(curl -sS -D - -o /tmp/smoke-home.html --max-time 30 "$PUBLIC/")"
grep -qi '^HTTP/[0-9.]* 200' <<<"$hdr" && ok "/ -> 200" || bad "/ is not 200"
csp="$(grep -i '^content-security-policy:' <<<"$hdr")"
grep -q "nonce-" <<<"$csp" && ok "nonce CSP on /" || bad "no nonce CSP on /"
grep -Eq "script-src[^;]*'unsafe-inline'" <<<"$csp" && bad "script-src allows unsafe-inline" || ok "no unsafe-inline scripts"
for h in 'strict-transport-security: max-age=63072000' 'x-frame-options: DENY' 'x-content-type-options: nosniff' \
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
c="$(code "$PUBLIC/api/auth/me")";   [ "$c" = 401 ] && ok "/api/auth/me -> 401" || bad "/api/auth/me -> $c"
for p in /.env /.git/config /wp-login.php /docs /openapi.json /redoc; do
  c="$(code "$PUBLIC$p")"; [ "$c" = 404 ] && ok "$p -> 404" || bad "$p -> $c"
done
exit $fail
