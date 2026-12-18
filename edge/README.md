# Northstar edge proxy (Cloudflare Worker `northstar-edge`)

Every public request passes through this Worker:

- `/api` and `/api/*` go to the API on Render (`API_ORIGIN`, https://northstar-api-62wr.onrender.com). Everything else goes
  to the Next.js Worker `northstar-web` through the `WEB` service binding (it has no public URL). One origin for the
  browser, so no CORS.
- It adds the `x-pp-edge-secret` header the API and the web Worker require, so the public onrender.com URL refuses
  direct traffic (only the exact `/api/health` is open, for Render's health check and the keep-warm cron).
- It passes the visitor IP as `x-pp-client-ip` and a fresh `x-request-id` (client values are overwritten).
- It sets the security headers (HSTS, nosniff, Referrer-Policy, Permissions-Policy, COOP; a strict CSP
  on non-HTML, which nothing may frame; the page CSP with its nonce comes from the Next middleware and is kept as is) and strips origin banners.
- Scanner paths (`/.env`, `/wp-admin`, `*.php`, ...) get a 404 here and never reach an origin. `http` gets a 301.
- Pages and `/api` are passed through with `cache: "no-store"`. Only hashed build assets, fonts and images may be cached.
  An `/api` answer without its own `Cache-Control` leaves with `no-store`, so signed-in JSON is never kept on disk.
  Server-sent events (agent runs) stream through untouched.
- While the free Render service wakes up (about a minute after 15 idle minutes), an API connection error or Render's
  own non-JSON 502/503/504 becomes `503 {"code": "waking_up"}` with `Retry-After: 5`; the web app shows "waking up".
- Missing or placeholder settings answer 503 (fail closed).

Cron Triggers (`[triggers]` in `wrangler.toml`, handled by `handleScheduled` in `src/proxy.ts`):

| Schedule | What |
|---|---|
| `*/10 * * * *` | GET `/api/health` so Render never reaches its 15-minute idle sleep, with 5 minutes of margin (744 h/month, inside the 750 free hours) |
| `0 9 * * MON` | POST `/api/cron/checkin` with `CRON_SECRET`, only when `WEEKLY_CHECKIN = "on"` (it spends Claude credit) |

Build assets (`/_next/static/*`) and `public/` files are served by Workers Static Assets from `dist-assets/` (free,
not counted against the 100,000 requests/day Worker quota).

Code: `src/proxy.ts` (all logic), `src/index.ts` (entry; workerd allows only handler exports there).

## Commands

```bash
npm ci
npm test            # vitest, fake origins and a fake service binding
npm run typecheck
bash scripts/collect-assets.sh ../frontend   # after `npm run cf:build` in frontend/
npm run dev         # local Worker; put EDGE_SECRET (and WEB_ORIGIN if northstar-web is not running) in .dev.vars
npm run deploy      # wrangler deploy (CI does this; see docs/DEPLOYMENT.md)
```

For local testing use `npx wrangler dev --local-protocol https`, otherwise every request gets the http->https 301.

## Settings (names only)

| Name | Kind | Value |
|---|---|---|
| `API_ORIGIN` | var | `https://northstar-api-62wr.onrender.com` (in `wrangler.toml`) |
| `WEB` | service binding | the `northstar-web` Worker |
| `WEB_ORIGIN` | var, local only | a web app URL when there is no `WEB` binding (`wrangler dev`) |
| `WEEKLY_CHECKIN` | var | `off` (default) or `on` |
| `EDGE_SECRET` | secret | `wrangler secret put EDGE_SECRET`; 32+ characters, the same value on Render and `northstar-web` |
| `CRON_SECRET` | secret | `wrangler secret put CRON_SECRET`; the same value as the API's `CRON_SECRET` |
| `RATE_LIMITER` | optional binding | commented out in `wrangler.toml`; limits login/register POSTs per IP at the edge |
