# Northstar - Security

What we protect, from whom, how, and how each control was tested. Hosting is described in
[DEPLOYMENT.md](DEPLOYMENT.md). (Code identifiers and folders keep the working name ProjectPilot.)

## 1. Threat model

**Assets:** student project data (ideas, plans, submitted reports, agent conversations); accounts and their
password hashes; the one Claude API key and its credit; the faculty role (it can read every project).

**Attackers we design for:** anonymous internet users and bots (the site is public); a signed-in student who
tries to read or change other teams' projects or become staff; prompt injection through text the agents read
(web pages, PDFs, GitHub READMEs); someone who finds the API's public `onrender.com` URL.

**Out of scope:** a compromised Cloudflare, Render, Neon or GitHub account (protected by the owner's 2FA), and
the Claude model's own behaviour beyond what the tools allow.

## 2. Controls

| # | Risk | Control | Where |
|---|---|---|---|
| 1 | Skipping Cloudflare by calling the Render URL | The edge Worker adds a 32+ character secret header; the API refuses every request without it (403) except the exact `GET /api/health`. Constant-time compare. The web Worker has no public URL at all (service binding only) and checks the same secret. | `backend/app/edge.py`, `edge/src/proxy.ts`, `frontend/src/middleware.ts` |
| 2 | Spoofed client IP (to dodge rate limits) | The API trusts `x-pp-client-ip` only when the edge secret matched; the edge overwrites it from `cf-connecting-ip`. | `backend/app/edge.py` |
| 3 | Unsafe production config | The API refuses to start with a default/short JWT secret, short edge secret, demo seed, fake model, SQLite, a database URL without `sslmode`, or on Render without `ENVIRONMENT=production`. | `backend/app/config.py` `production_problems` |
| 4 | Password guessing, account farming, draining the Claude key | Database-backed limits shared by every instance: login 30 per IP, 10 per account from one IP and 50 per account from all IPs per 10 min (checked before the password, so a correct password also waits; one IP cannot lock the owner out); an IPv6 /64 counts as one IP; 5 new accounts per IP per hour and 20 per day; 10 agent runs per IP per hour across accounts (production setting); per-user and per-project caps; 120 requests per user per 10 min to the endpoints that run the local models (classify, insights, similar projects). Plus the Anthropic Console monthly limit. | `backend/app/services/rate_limit.py`, `backend/app/api/auth.py`, `backend/app/api/deps.py` |
| 5 | Mass assignment | Every request body rejects unknown keys (422): `owner_id`, `role`, `id`, `password_hash`, `model` cannot be smuggled in. | `backend/app/schemas.py` `StrictModel` |
| 6 | IDOR across projects | Every project route loads the project through one access check; other teams' projects answer 404 (not 403, so their existence is not revealed). | `backend/app/auth.py` |
| 7 | Privilege escalation | Admins cannot self-register (CLI only); faculty registration needs the invite code, and production refuses the public demo code. Staff pages need faculty/admin; agent reset needs admin. | `backend/app/api/auth.py`, `backend/app/cli.py` |
| 8 | SSRF through agent tools | `verify_url` resolves and refuses private, loopback, link-local and metadata addresses (also in IPv6 and odd notations) before connecting and on every redirect hop. The GitHub tool only calls `api.github.com/repos/<owner>/<repo>/...`, and owner/repo cannot be `.` or `..`. | `backend/app/agents/tools/web.py`, `github.py` |
| 9 | XSS | Next renders with a per-request nonce CSP (`script-src 'nonce-...' 'strict-dynamic'`, no `unsafe-inline` scripts). Agent markdown renders no raw HTML, drops `javascript:`/`data:` links, and strips bidi/zero-width characters. Names and titles are cleaned the same way on the API. | `frontend/src/lib/csp.ts`, `frontend/src/components/markdown.tsx`, `backend/app/schemas.py` |
| 10 | CSRF | No cookies at all: the API uses a bearer token the page sends itself. A cross-site form or fetch carries no credentials, and the API allows no cross-origin reads (no CORS in production). | design; `backend/app/main.py` |
| 11 | Open redirect | `?next=` after login only accepts same-site paths (backslashes, control characters and dot-segment tricks refused). The edge rewrites `Location` headers that name an origin back to the public host. | `frontend/src/lib/auth.tsx`, `edge/src/proxy.ts` |
| 12 | Uploads | PDF only (type and magic bytes), 20 MB max, the client file name is only display text; on Render the file is not kept at all, only the extracted text. | `backend/app/api/submissions.py` |
| 13 | Crashes from odd input | NUL characters are dropped before they reach Postgres (they used to cause a 500). | `backend/app/db.py` |
| 14 | Information leaks | `/docs`, `/redoc` and `/openapi.json` are off in production; no server banner; errors never name an origin; JSON logs carry a request id but no IP, user agent, query string or body. | `backend/app/main.py`, `backend/app/logging_setup.py` |
| 15 | Security headers | HSTS (2 years, preload), CSP frame-ancestors (pages: only the app and the owner's portfolio site may frame them; API answers: nobody), nosniff, Referrer-Policy, Permissions-Policy, COOP, CORP on the API, strict CSP on non-HTML; set by the edge and again by Next. | `edge/src/proxy.ts`, `frontend/next.config.ts` |
| 16 | Container | Non-root (uid 10001 API, `node` web), no setuid/setgid binaries in the API image, code not writable by the app user, no secrets in layers, the model baked in (no downloads at run time). | `backend/Dockerfile`, `frontend/Dockerfile` |
| 17 | Your data | The Settings page (account menu > Settings) offers both: `GET /api/account/export` (everything about you, no password hash) and `DELETE /api/account` (password and a typed confirmation required; deletes your projects and memberships, keeps other teams' data intact, unlinks the spend ledger). Project owners can also delete a project there (typed project name). | `backend/app/api/account.py`, `frontend/src/app/(app)/settings/page.tsx` |
| 18a | The public read-only demo | Demo accounts have no usable password (only `POST /api/demo/session`, per-IP limits at the edge and in the API). One check in `get_current_user` refuses every write by a demo account (403) except the agent actions and the local classifiers; the agent actions replay recordings because a demo account never gets a model client. Demo accounts see only demo projects, also as faculty (lists, overview, similar projects, usage). Replays are limited per IP (60 an hour) and capped at 3 open streams per IP and 40 in all; the local-model budget of demo visitors is counted per IP. Real accounts cannot change the demo project (403), and it stays out of real similarity results and scheduled check-ins. | `backend/app/services/public_demo.py`, `backend/app/auth.py`, `backend/app/api/demo.py` |
| 18 | Startup races | Two API copies starting together (a zero-downtime deploy) create the schema and seed data one at a time (Postgres advisory lock), and a new copy never fails the old copy's live agent runs. | `backend/app/db.py`, `backend/app/agents/runtime.py` |

**Browser storage:** `localStorage` holds `pp_token` (the sign-in token) and `theme` (light/dark). The app sets
no cookies. The token in `localStorage` is readable by any script on the page, which is why the CSP and the inert
markdown matter (rows 9 and 11).

## 3. How each control was tested

Unit and API tests in the repository (they run in CI), plus one proof-of-concept script per row, run against a
local production-mode stack: two API containers (`ENVIRONMENT=production`, edge secret set) on one TLS Postgres.

| Row | Automated tests in the repo | PoC result |
|---|---|---|
| Edge bypass, boot guards | `backend/tests/test_edge_gate.py`, `test_production_guards.py`; `edge/test/*.test.ts` | 30/30 pass: no/wrong secret 403 on every method and path, only the exact `/api/health` open, spoofed IP/request id ignored, each unsafe setting refuses to boot |
| Mass assignment | `backend/tests/test_request_schemas.py` (walks every route) | 8/8 |
| IDOR | `backend/tests/test_projects.py` and others | 24/24: 14 reads and 7 writes on another team's project all 404 |
| SSRF | `backend/tests/agents/test_web_tool.py`, `test_github_paths.py` | 29/29 after the fix (metadata, loopback, private ranges, decimal/hex/octal IPs, IPv6-mapped, `user@host`, `file:`/`gopher:`; GitHub `..` paths) |
| Upload paths | `backend/tests/test_submissions.py` | 11/11: traversal names, NUL name, wrong type, 21 MB, nothing kept on disk |
| Shared rate limit | `backend/tests/test_rate_limit.py` (two engines, one database) | 8/8 while alternating between two API instances: per account and address, per account over 40+ addresses, the owner on another address still signs in, spraying, sign-ups, agent runs |
| Account export/delete | `backend/tests/test_account.py` | 11/11 |
| CSRF/CORS/cookies | - | 5/5: cross-site posts 401, no CORS allow headers, no cookies |
| Admin authz | `backend/tests/test_faculty.py` and others | 14/14 against the documented role matrix |
| NUL bytes | `backend/tests/test_nul_bytes.py` | 6/6 after the fix (5/6 were 500 before) |
| XSS and bidi in markdown | `frontend/src/lib/__tests__/markdown.test.tsx` | raw HTML inert, script links dropped, invisible characters removed |
| Open redirect | `frontend/src/lib/__tests__/safe-next.test.ts`, edge Location tests | 10 bypass payloads stay on the site |
| Dependencies | - | `pip-audit`: no known vulnerabilities. `npm audit --omit=dev`: edge 0; frontend 1 high + 1 moderate, both PostCSS inside Next 15 (accepted, section 5) |
| Secrets in git | - | gitleaks over the full history and over every tracked file: no leaks |
| Container | - | users, writable paths, setuid files and layer history reviewed |

## 4. Bugs found and fixed during this review

| Bug | Effect | Fix |
|---|---|---|
| GitHub URL `https://github.com/../user` parsed as owner `..`; the HTTP client normalised `/repos/../user` to `/user` | With a GitHub token configured, an agent could be steered to read the token owner's own profile | owner/repo must follow GitHub's rules and cannot be `.` or `..` |
| A NUL character in any text field | 500 Internal Server Error | NULs dropped before the database |
| Two API instances starting on an empty database | the second crashed (duplicate type, then duplicate seed row) | Postgres advisory lock around start-up |
| A starting instance marked every "running" agent run as failed | during a deploy overlap, the old instance's live runs were shown as failed | only runs older than the grace period are closed |
| Unknown keys in request bodies were ignored | mass-assignment risk if a field is added later | `extra="forbid"` everywhere |
| Bidi/zero-width characters in names, titles and agent text | spoofed file names and links | stripped on the API and in the markdown renderer |
| A request path starting with `//` | the edge sent the request (with the edge secret, in the local/fallback mode) to the host named in the path | the target is built on the fixed origin |
| A NUL inside a login email | each variant had its own per-account rate-limit key while Postgres still found the account | control characters refused in emails |
| One address guessing a password badly on purpose | locked the real owner out (429) | strict limit per account and address, looser per account |
| IPv6 clients | each of the 2^64 addresses in a /64 had its own limits | an IPv6 /64 counts as one client |
| Two admins deleting themselves at once | both could pass the last-admin check | the admin rows are locked during the check |

## 5. Accepted risks

- **PostCSS advisories inside Next 15** (`npm audit`): PostCSS only processes our own CSS at build time; no
  attacker input reaches it. The fix needs Next 16, a major upgrade, not worth the risk for now.
- **Faculty can read every project.** That is the product design (lecturers supervise all teams); faculty
  registration is protected by the invite code.
- **The sign-in token lives in `localStorage`.** An XSS would expose it; the nonce CSP and inert markdown are the
  defence. An `HttpOnly` cookie would remove this but needs CSRF protection and an API redesign.
- **`*.workers.dev` has no zone WAF.** Cloudflare's zone rules apply to a custom domain only. On `workers.dev`
  the protections are the app's own limits (row 4) and the edge. Move to a custom domain to add the WAF (below).
- **Per-account and per-IP limits multiply with more accounts and addresses.** The global daily cap
  (`MAX_DAILY_COST_USD_GLOBAL`, read from the spend ledger before every model call) bounds the total anyway;
  production refuses to start with it off. The Anthropic Console monthly limit is the backstop.
- **Agent tool calls follow model decisions.** Prompt injection in fetched text can make an agent call its tools,
  but the tools themselves are limited (no private network, GitHub read-only, proposals need a human to accept).

## 6. Cloudflare settings (custom domain only)

On a custom domain on Cloudflare's free plan (DEPLOYMENT.md, section 9), in the dashboard for the zone:

1. **Security > WAF > Rate limiting rules > Create rule** (the free plan allows one rule, a 10-second period,
   counted per IP):
   - If incoming requests match: URI Path starts with `/api/`
   - Requests: 50 per 10 seconds, counted by IP
   - Action: Managed Challenge if offered, otherwise Block; duration 10 seconds.
   - Deploy.
2. **Security > WAF > Managed rules:** turn on the **Cloudflare Free Managed Ruleset**.
3. **Security > Bots:** keep **Bot Fight Mode OFF**. It challenges non-browser clients, which would break the
   keep-warm cron, the deploy smoke test and API calls from scripts.
4. **SSL/TLS:** Full (strict); **Always Use HTTPS** on.

## 7. If the site is under attack

1. **Look:** Cloudflare dashboard > Workers & Pages > `northstar-edge` > Metrics/Logs (requests, errors, paths).
   Render > `northstar-api` > Logs (JSON lines with request ids). Anthropic Console > Usage.
2. **Protect the Claude credit first:** lower `AGENT_RUN_RATE_LIMIT_IP` and `MAX_RUNS_PER_HOUR_PER_USER` in the
   Render dashboard (Environment; it redeploys). Agent runs spend each user's own key, never the owner's; to stop
   all live runs, remove `KEY_ENCRYPTION_SECRET` there (saved keys become unreadable and everyone gets demo mode).
3. **Slow everyone down:** with a custom domain, turn on Security > Settings > **I'm Under Attack** mode for the
   zone. On `workers.dev` use step 4.
4. **Take the site offline:** Workers & Pages > `northstar-edge` > Settings > Domains & Routes > disable the
   `workers.dev` route. The API stays unreachable without the edge secret.
5. **Suspected leak of a secret:** rotate it everywhere it lives (DEPLOYMENT.md, section 5). A new `JWT_SECRET`
   signs everyone out; a new `EDGE_SECRET` must be set on Render and both Workers before the next request works.
6. **Afterwards:** note what happened and which limit or rule would have stopped it, and add a test.
