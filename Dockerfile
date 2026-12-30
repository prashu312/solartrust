# Standard profile (CPU). For neural networks, tuning and drift tests build with: --build-arg PROFILE=research
FROM node:24-slim AS ui
WORKDIR /ui
COPY docker/certs/ /certs/
RUN cat /certs/*.crt > /extra-ca.pem 2>/dev/null || true
ENV NODE_EXTRA_CA_CERTS=/extra-ca.pem
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ARG PROFILE=standard
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 SOLARTRUST_DATA_DIR=/data SOLARTRUST_HOST=0.0.0.0 \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt PIP_CERT=/etc/ssl/certs/ca-certificates.crt REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt
WORKDIR /srv
COPY docker/certs/ /usr/local/share/ca-certificates/
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libgomp1 && update-ca-certificates && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements-research.txt backend/
RUN if [ "$PROFILE" = research ]; then pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r backend/requirements-research.txt; else pip install --no-cache-dir --require-hashes -r backend/requirements.txt; fi
COPY backend/ backend/
COPY data/ data/
COPY scripts/ scripts/
COPY README.md ./
COPY docs/ docs/
COPY --from=ui /ui/dist frontend/dist
RUN useradd --uid 10001 app && mkdir /data && chown app /data
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=180s CMD ["python", "scripts/solartrust.py", "health"]
CMD ["python", "scripts/solartrust.py", "start"]
