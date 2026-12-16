FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
ARG DEV=0
RUN pip install --no-cache-dir -r $( [ "$DEV" = "1" ] && echo requirements-dev.txt || echo requirements.txt )
# Bake the open-source embedding model into the image so the API never downloads it at runtime.
ARG ML_EMBED_MODEL=BAAI/bge-small-en-v1.5
ENV ML_EMBED_MODEL=${ML_EMBED_MODEL} ML_EMBED_CACHE_DIR=/opt/models
RUN python -c "import os; from fastembed import TextEmbedding; TextEmbedding(os.environ['ML_EMBED_MODEL'], cache_dir='/opt/models')" \
    && chmod -R a+rX /opt/models
COPY . .
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
