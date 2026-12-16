# ProjectPilot edge proxy (Cloudflare Worker)

Every public request passes through this Worker before Google Cloud Run:

- `/api` and `/api/*` go to the API service, everything else to the web service (one origin, so no CORS).
- It adds the `x-pp-edge-secret` header both services require, so the raw `run.app` URLs refuse direct traffic.
- It passes the visitor IP as `x-pp-client-ip` and a fresh `x-request-id` (client values are overwritten).
- It sets the security headers (HSTS, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, COOP; a strict CSP
  on non-HTML; the page CSP with its nonce comes from the Next middleware and is kept as is) and strips origin banners.
- Scanner paths (`/.env`, `/wp-admin`, `*.php`, ...) get a 404 here and never reach Cloud Run. `http` gets a 301 to `https`.
- Pages and `/api` are passed through with `cache: "no-store"`. Only hashed build assets, fonts and images may be cached,
  and only as the origin's `Cache-Control` allows. Server-sent events (agent runs) stream through untouched.
- Missing or placeholder settings answer 503 (fail closed); an origin error answers 502 without naming the origin.

Build assets (`/_next/static/*`) and `public/` files are served by Workers Static Assets from `dist-assets/` (free,
not counted against the 100,000 requests/day Worker quota, and no Cloud Run egress).

Code: `src/proxy.ts` (all logic), `src/index.ts` (entry; workerd allows only handler exports there).

## Commands

```bash
npm ci
npm test            # vitest, fake origin
npm run typecheck
bash scripts/collect-assets.sh ../frontend   # after `npm run build` in frontend/
npm run dev         # local Worker; put API_ORIGIN, WEB_ORIGIN, EDGE_SECRET in .dev.vars (git-ignored)
npm run deploy      # wrangler deploy (CI does this; see docs/DEPLOYMENT.md)
```

For local testing use `npx wrangler dev --local-protocol https`, otherwise every request gets the http->https 301.

## Settings (names only)

| Name | Kind | Value |
|---|---|---|
| `API_ORIGIN` | var | `https://projectpilot-api-...run.app` (CI passes `--var API_ORIGIN:<url>`) |
| `WEB_ORIGIN` | var | `https://projectpilot-web-...run.app` |
| `EDGE_SECRET` | secret | `wrangler secret put EDGE_SECRET`; at least 32 characters, same value as the services' `EDGE_SECRET` |
| `RATE_LIMITER` | optional binding | commented out in `wrangler.toml`; limits login/register POSTs per IP at the edge |

Version skew: after a deploy, an old page may ask for a chunk the new build no longer has. It is not in
`dist-assets`, so the request falls through to the Worker and the web service. Deploy the Worker and the web
service from the same commit.
