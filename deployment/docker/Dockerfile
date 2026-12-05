# syntax=docker/dockerfile:1
# PRISM-LAB single application image: FastAPI backend serving the built React frontend.
# Build from the repository root:  docker build -f deployment/docker/Dockerfile -t prism-lab:1.1.0 .

# ---- stage 1: frontend build -------------------------------------------------------------
FROM node:22-bookworm-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
# Optional corporate CA for TLS-intercepting proxies: docker build --secret id=ca,src=/path/ca.crt ...
RUN --mount=type=secret,id=ca,required=false sh -c '[ -f /run/secrets/ca ] && export NODE_EXTRA_CA_CERTS=/run/secrets/ca; npm ci --no-audit --no-fund'
COPY frontend/ ./
RUN npm run build

# ---- stage 2: runtime --------------------------------------------------------------------
FROM python:3.13-slim-bookworm AS runtime
ARG PRISM_BUILD_ID=container-unversioned
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PRISM_BUILD_ID=${PRISM_BUILD_ID} PRISM_STORAGE_DIR=/var/lib/prism/storage \
    PRISM_FRONTEND_DIST=/opt/prism/frontend/dist
# No OS packages are installed: the image builds from the two base images plus pinned npm/PyPI packages.
# Database backups use pg_dump from the PostgreSQL container (see BACKUP_AND_RESTORE in ADMINISTRATOR_MANUAL.md).
RUN useradd --system --uid 10001 --home /opt/prism prism
WORKDIR /opt/prism/backend
COPY backend/requirements.txt ./
RUN --mount=type=secret,id=ca,required=false sh -c '[ -f /run/secrets/ca ] && export PIP_CERT=/run/secrets/ca; pip install -r requirements.txt'
COPY backend/ ./
COPY assets/ /opt/prism/assets/
COPY documentation/ /opt/prism/documentation/
COPY scripts/ /opt/prism/scripts/
COPY --from=frontend /src/frontend/dist /opt/prism/frontend/dist
COPY deployment/docker/entrypoint.sh /usr/local/bin/prism-entrypoint
RUN chmod 0755 /usr/local/bin/prism-entrypoint && rm -rf tests \
    && mkdir -p /var/lib/prism/storage && chown -R prism:prism /var/lib/prism
USER prism
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s CMD python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/system/health',timeout=2).status==200 else 1)"
ENTRYPOINT ["prism-entrypoint"]
CMD ["serve"]
