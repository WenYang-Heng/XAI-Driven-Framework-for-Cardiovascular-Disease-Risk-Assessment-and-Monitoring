# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm AS python-base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
    HOME=/tmp MPLCONFIGDIR=/tmp/matplotlib NUMBA_CACHE_DIR=/tmp/numba

FROM python-base AS ml
WORKDIR /srv/server-ml
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY server-ml/requirements.txt server-ml/requirements-fasterrisk.txt ./
# The Linux x86-64 CPU wheel avoids downloading the GPU runtime on Lightsail.
# FasterRisk's own dependency pins conflict with the other models.
RUN if [ "$(dpkg --print-architecture)" = amd64 ]; then sed -i 's/^xgboost==/xgboost-cpu==/' requirements.txt; fi \
    && sed -i '/^pytest==/d' requirements.txt \
    && python -m pip install -r requirements.txt -r requirements-fasterrisk.txt \
    && python -m pip install --no-deps fasterrisk==0.1.10
COPY server-ml/app ./app
COPY server-ml/scripts/save_global_shap.py ./scripts/
# Build all five Framingham artifacts once. The Tehran model is already saved. The five clinical models also supply the demo charts.
RUN python -c "from app.services.risk_model import get_model; get_model('fasterrisk')" \
    && python scripts/save_global_shap.py --local
USER 10001:10001
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]

FROM python-base AS api
WORKDIR /srv/server-api
COPY server-api/requirements.txt ./
RUN python -m pip install -r requirements.txt
COPY server-api/app ./app
COPY --from=ml /srv/server-api/data/global-shap ./data/global-shap
USER 10001:10001
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM node:24-bookworm-slim AS frontend
WORKDIR /srv/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/vite.config.js frontend/tsconfig.json ./
COPY frontend/public ./public
COPY frontend/src ./src
# Only these public values belong in a browser build. Requests use the same origin.
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_PUBLISHABLE_KEY
RUN test -n "$VITE_SUPABASE_URL" && test -n "$VITE_SUPABASE_PUBLISHABLE_KEY" \
    && VITE_API_BASE_URL="" npm run build

FROM caddy:2.11.9-alpine AS web
COPY deploy/lightsail/Caddyfile /etc/caddy/Caddyfile
COPY --from=frontend /srv/frontend/dist /srv/site
