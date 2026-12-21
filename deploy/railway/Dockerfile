# Use the isolated, public-only build context from scripts/build_railway.sh.
FROM rust:1.97.1-slim-bookworm@sha256:2775a09d208ff0d7c1f50490c45b62db929e87ba1dcbc3f2132ac71a704bcdd3 AS geometry
COPY region.rs /src/region.rs
RUN rustc --edition=2024 --test /src/region.rs -o /tests && /tests \
    && rustc --edition=2024 -O /src/region.rs -o /legs

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src:/app \
    HYDROSHIELD_AGENT_BIND=0.0.0.0:8790 \
    HYDROSHIELD_AGENT_STATE=/app/state \
    HYDROSHIELD_WORKER_TMP=/tmp

WORKDIR /app
RUN addgroup --system hydroshield \
    && adduser --system --ingroup hydroshield --home /app hydroshield \
    && mkdir /app/state && chown hydroshield:hydroshield /app/state

COPY backend/requirements-agents.lock.txt /app/backend/requirements-agents.lock.txt
RUN python -m pip --isolated install --no-cache-dir --disable-pip-version-check \
    --require-hashes --only-binary :all: -r /app/backend/requirements-agents.lock.txt \
    && python -m pip check
COPY server.lock.txt /app/server.lock.txt
RUN python -m pip --isolated install --no-cache-dir --disable-pip-version-check \
    --require-hashes --only-binary :all: -r /app/server.lock.txt && python -m pip check

COPY --from=geometry /legs /usr/local/bin/hs-distance
COPY public /app/public
COPY verify_geometry.py /app/
RUN python verify_geometry.py
COPY backend /app/backend
COPY src /app/src
COPY configs /app/configs
COPY frontend /app/frontend
COPY outputs /app/outputs
COPY satellite-model /app/satellite-model
COPY public_server.py /app/
USER hydroshield
EXPOSE 8080
CMD ["python", "public_server.py"]
