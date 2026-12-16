# Training image for the ProjectPilot neural models (CPU only).
# Build:  docker build -t projectpilot-train:dev -f training/Dockerfile training
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    FASTEMBED_CACHE_PATH=/opt/models
COPY requirements.txt /tmp/requirements.txt
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/requirements.txt
# Bake the embedding model into the image so training and notebooks never download at run time.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding(\"BAAI/bge-small-en-v1.5\", cache_dir=\"/opt/models\")" \
    && chmod -R a+rX /opt/models
WORKDIR /work
