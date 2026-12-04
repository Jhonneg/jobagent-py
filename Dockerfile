# The job-agent image: the API, the CLI and the built dashboard in one container.
# Build: docker compose build   (or: docker build -t jobagent .)

# ---- Stage 1: build the React dashboard into static files. Node is needed only here, not in the final image.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# ---- Stage 2: the Python app.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# The package itself (no dev extras: no pytest, mypy or jupyter in the image).
COPY pyproject.toml ./
COPY src ./src
RUN pip install .

# Migrations (the entrypoint applies them), default config files, and the demo data (fixture + example profile).
# master.json is NOT copied: the real one is mounted at run time and never baked into an image.
COPY alembic.ini ./
COPY migrations ./migrations
COPY config.json watchlist.json master.example.json ./
COPY tests/fixtures/issues.json ./demo/issues.json
COPY --from=web /web/dist ./web/dist
COPY docker/entrypoint.sh /usr/local/bin/entrypoint

# Run as an ordinary user, not root. uid 1000 usually matches the host user, so files written to the
# mounted data/ folder (drafted applications) belong to him.
RUN useradd --create-home --uid 1000 app && mkdir -p data && chown app data
USER app

ENV WEB_DIST=/app/web/dist
EXPOSE 8000
ENTRYPOINT ["entrypoint"]
# 0.0.0.0 is the container's own network. The port comes from $PORT (Render sets it) or is 8000.
# Without APP_PASSWORD this refuses to start: compose (local only) passes --insecure-no-password itself.
CMD ["jobagent", "serve", "--host", "0.0.0.0"]
