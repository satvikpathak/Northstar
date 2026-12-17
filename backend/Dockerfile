# syntax=docker/dockerfile:1.7
#
# ProjectPilot API image (FastAPI). Production runs it on Render (render.yaml, docs/DEPLOYMENT.md).
#
# The build context is the repository root (the image also needs training/artifacts); .dockerignore at the root
# lets only backend/ and the trained models' small weight files in.
#
#   docker build -f backend/Dockerfile -t projectpilot-api .                            # production image
#   docker build -f backend/Dockerfile --build-arg DEV=1 -t projectpilot-api:dev .      # + pytest/ruff
#
# Two stages: "build" installs the Python packages into a virtualenv and downloads the embedding model; "runtime"
# copies only those, so compilers, pip caches and build files never reach production. The runtime runs as an
# unprivileged user, holds no secrets (they arrive as environment variables from Render at start-up) and
# never downloads anything at run time.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

# ---- build -----------------------------------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 PATH=/opt/venv/bin:$PATH
RUN python -m venv /opt/venv
WORKDIR /src
COPY backend/requirements.txt backend/requirements-dev.txt ./
ARG DEV=0
RUN pip install -r "$( [ "$DEV" = "1" ] && echo requirements-dev.txt || echo requirements.txt )"
# Bake the open-source embedding model (backend/app/ml, BAAI/bge-small-en-v1.5, MIT) into the image, so a cold
# start never downloads ~190 MB from Hugging Face. A failed download fails the build (no silent fallback).
ARG ML_EMBED_MODEL=BAAI/bge-small-en-v1.5
RUN mkdir -p /opt/models \
 && python -c "import sys; from fastembed import TextEmbedding; TextEmbedding(sys.argv[1], cache_dir='/opt/models')" "$ML_EMBED_MODEL" \
 && chmod -R a+rX /opt/models

# ---- runtime ---------------------------------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime
ARG ML_EMBED_MODEL=BAAI/bge-small-en-v1.5
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    ML_EMBED_MODEL=${ML_EMBED_MODEL} \
    ML_EMBED_CACHE_DIR=/opt/models \
    HF_HUB_OFFLINE=1 \
    TRAINED_MODELS_DIR=/opt/trained \
    TRAINED_MODELS_EMBED_CACHE_DIR=/opt/models \
    PORT=8080
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 # No setuid/setgid programs (su, mount, passwd, ...): nothing in the image can gain privileges.
 && find / -xdev -perm /6000 -type f -exec chmod a-s {} +
COPY --from=build /opt/venv /opt/venv
COPY --from=build /opt/models /opt/models
WORKDIR /app
# Code is owned by root and read-only for the app user; only ./data (local uploads, SQLite in development) is writable.
COPY backend/app ./app
# ProjectPilot's own trained models (research-area classifier, dataset task-type predictor): head.json,
# model.safetensors and summary.json per model, plus the wide & deep word files (int8 weights, idf, settings, hashed
# vocabulary), about 52 MB together (.dockerignore leaves out the rest).
COPY training/artifacts/ /opt/trained/
# readable by the unprivileged runtime user whatever the file modes in the build checkout
RUN chmod -R a+rX /opt/trained
RUN mkdir -p /app/data && chown app:app /app/data
USER app
EXPOSE 8080
# Docker/compose use this; Render ignores HEALTHCHECK and calls healthCheckPath (render.yaml) itself.
HEALTHCHECK --interval=30s --timeout=3s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/api/health', timeout=2)"]
# One process: the embedding model is loaded once per process, and 512 MB has room for one copy.
# No "server: uvicorn" banner, no uvicorn access log (app/edge.py logs requests without IPs), no proxy headers trusted.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --no-server-header --no-access-log --timeout-graceful-shutdown 10"]
