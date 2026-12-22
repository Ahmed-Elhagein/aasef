# AASEF: one image serving the API and the built React app (port 8000, or $PORT when the host sets it).
# If ./input holds the DkIT .xlsx/.csv at build time, data preparation and training run during the build,
# so the container starts serving immediately (used for the live demo on Hugging Face Spaces).

# ---- frontend build
FROM public.ecr.aws/docker/library/node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- runtime
# MALLOC_ARENA_MAX and ARROW_DEFAULT_MEMORY_POOL make the process return freed memory, so it fits in a 1 GB container.
FROM public.ecr.aws/docker/library/python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    AASEF_VAR_DIR=/app/var AASEF_FRONTEND_DIR=/app/frontend/dist AASEF_ENV=production \
    MALLOC_ARENA_MAX=2 ARROW_DEFAULT_MEMORY_POOL=system
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
RUN useradd --create-home --uid 1000 aasef && mkdir -p data var backend/ml/artifacts backend/rag/docs /input && chown -R aasef:aasef /app /input
COPY --chown=aasef:aasef backend/ backend/
COPY --chown=aasef:aasef data/metrics.json data/alerts.json data/
COPY --chown=aasef:aasef --from=web /web/dist frontend/dist
COPY --chown=aasef:aasef input/ /input/
COPY --chmod=755 deploy/entrypoint.sh /entrypoint.sh
USER aasef
# Build-time training when the SCADA file is in ./input, or downloadable from the AASEF_SCADA_URL build argument
# (AASEF_ENV is unset here: no secret is needed to train). Otherwise the models are trained on first start.
ARG AASEF_SCADA_URL=""
RUN if ls /input/*.xlsx /input/*.csv >/dev/null 2>&1 || [ -n "$AASEF_SCADA_URL" ]; then \
      AASEF_ENV= AASEF_SCADA_URL="$AASEF_SCADA_URL" /entrypoint.sh train; \
    else echo "No SCADA file: models will be trained on first start"; fi
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os,urllib.request,sys; sys.exit(urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\",\"8000\")}/api/health', timeout=4).status != 200)"
ENTRYPOINT ["/entrypoint.sh"]
CMD ["serve"]
