# syntax=docker/dockerfile:1.7
# Production image for the ProjectPilot web app (Next.js standalone output) on Google Cloud Run (docs/DEPLOYMENT.md).
#
#   docker build -t projectpilot-web frontend
#   docker run --rm -p 8080:8080 -e EDGE_SECRET=... -e DEPLOY_ENV=production projectpilot-web
#
# NEXT_PUBLIC_* values are compiled into the browser bundle by `next build`, so they are build args. The default API
# base is same-origin (/api through the Cloudflare Worker); set NEXT_PUBLIC_API_URL only for a split-origin setup.
# Secrets are never build args: EDGE_SECRET, DEPLOY_ENV and PUBLIC_URL are read at runtime by src/middleware.ts.

ARG NODE_IMAGE=node:22-alpine

# ---- deps: every dependency, exactly as locked ------------------------------------------------------------------
FROM ${NODE_IMAGE} AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund

# ---- build -------------------------------------------------------------------------------------------------------
FROM ${NODE_IMAGE} AS build
WORKDIR /app
ARG NEXT_PUBLIC_API_URL=""
ARG NEXT_PUBLIC_MOCK=0
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL} \
    NEXT_PUBLIC_MOCK=${NEXT_PUBLIC_MOCK} \
    NEXT_TELEMETRY_DISABLED=1 \
    NODE_ENV=production
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npx next build

# ---- runtime: the standalone server only, as a non-root user -----------------------------------------------------
FROM ${NODE_IMAGE} AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=8080 \
    HOSTNAME=0.0.0.0
# server.js plus only the traced node_modules; static assets and public/ are copied beside it. Owned by root and
# read-only for the app user: the process cannot rewrite its own code.
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
# Next writes its fetch/image cache under .next/cache: the only writable path.
RUN mkdir -p .next/cache && chown node:node .next/cache
USER node
EXPOSE 8080
# Local/compose health signal (Cloud Run uses its own TCP startup probe). It sends the edge secret when one is set,
# because the middleware refuses every request without it.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||8080)+'/login',{headers:{'x-pp-edge-secret':process.env.EDGE_SECRET||''},redirect:'manual'}).then(r=>process.exit(r.status<400?0:1),()=>process.exit(1))"
CMD ["node", "server.js"]
