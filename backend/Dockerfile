FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
ARG DEV=0
RUN pip install --no-cache-dir -r $( [ "$DEV" = "1" ] && echo requirements-dev.txt || echo requirements.txt )
# ProjectPilot's own trained models (training/artifacts in the repository). Optional: pass a .tar.gz URL
# whose top level holds research_area/ and task_types/; it is unpacked into /opt/trained at build time.
# Without it the API starts normally and the trained-model features are hidden.
ARG TRAINED_MODELS_URL=""
RUN if [ -n "$TRAINED_MODELS_URL" ]; then mkdir -p /opt/trained && python -c "import io, sys, tarfile, \
urllib.request; tarfile.open(fileobj=io.BytesIO(urllib.request.urlopen(sys.argv[1]).read())).extractall(\
'/opt/trained', filter='data')" "$TRAINED_MODELS_URL" && chmod -R a+rX /opt/trained; fi
COPY . .
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
