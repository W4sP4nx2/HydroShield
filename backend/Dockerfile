FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HYDROSHIELD_OLLAMA_ENABLED=false \
    HYDROSHIELD_DATA_ROOT=/app/state/data \
    HYDROSHIELD_QDRANT_PATH=/app/state/qdrant \
    HYDROSHIELD_AUDIT_LEDGER_PATH=/app/state/audit/hydroshield.sqlite3 \
    HYDROSHIELD_RELEASE_BUNDLE_PATH=/app/release/release_bundle.json

WORKDIR /app

RUN addgroup --system hydroshield \
    && adduser --system --ingroup hydroshield --home /app hydroshield

COPY backend/requirements-edge.lock.txt /app/backend/requirements-edge.lock.txt
RUN python -m pip --isolated install --no-cache-dir --require-hashes \
    -r /app/backend/requirements-edge.lock.txt \
    && python -m pip check

COPY src /app/src

COPY backend /app/backend
RUN mkdir -p /app/state/data /app/state/qdrant /app/state/audit /app/release \
    && chown -R hydroshield:hydroshield /app/state /app/release

ARG HYDROSHIELD_COMMIT=unknown
LABEL org.opencontainers.image.revision="${HYDROSHIELD_COMMIT}"
ENV HYDROSHIELD_COMMIT=${HYDROSHIELD_COMMIT}
USER hydroshield
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
