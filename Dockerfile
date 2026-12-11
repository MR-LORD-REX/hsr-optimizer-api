# syntax=docker/dockerfile:1
ARG NODE_IMAGE=node:26-bookworm-slim
ARG PYTHON_IMAGE=python:3.12-slim-bookworm

FROM ${NODE_IMAGE} AS node-builder
WORKDIR /build
# .dockerignore permits source and only the submodule's HEAD/ref metadata.
COPY . .
RUN npm --prefix hsr-optimizer ci --include=dev --no-audit --no-fund
RUN npm --prefix src ci --no-audit --no-fund
ARG HSR_ENGINE_REVISION
RUN set -eu; \
    engine_revision="$(node src/deploy/engine_revision.mjs)"; \
    HSR_ENGINE_REVISION="${engine_revision}" npm --prefix src run build

FROM ${PYTHON_IMAGE} AS python-builder
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY src/pyproject.toml src/pyproject.toml
COPY src/api src/api
COPY src/models src/models
COPY src/contracts src/contracts
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir ./src

FROM ${PYTHON_IMAGE} AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends tini libstdc++6 libatomic1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --create-home app
WORKDIR /app
ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8080 \
    WEB_CONCURRENCY=1 \
    HSR_NODE_WORKERS=1 \
    HSR_NODE_HEAP_MB=256 \
    HSR_CACHE_ENTRIES=64 \
    HSR_MAX_PENDING=2
COPY --from=python-builder /opt/venv /opt/venv
COPY --from=python-builder /build/src/api /app/src/api
COPY --from=python-builder /build/src/models /app/src/models
COPY --from=python-builder /build/src/contracts /app/src/contracts
COPY --from=node-builder /usr/local/bin/node /usr/local/bin/node
COPY --from=node-builder /build/src/worker/dist /app/src/worker/dist
COPY --from=node-builder /build/hsr-optimizer/LICENSE.md /app/licenses/hsr-optimizer-LICENSE.md
COPY --from=node-builder /usr/local/LICENSE /app/licenses/node-LICENSE
USER app
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/health/ready',timeout=4)"
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "api.serve"]
