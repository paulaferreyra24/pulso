# One container for Render's free plan: the API, the worker and the dashboard run side by side
# and Caddy routes between them. Build from the repository root:
#   docker build -f render/Dockerfile .
# The deploy repository's compose file runs them apart (backend/ and frontend/ images).

FROM python:3.12-slim AS api
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM node:24-slim AS web
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend .
RUN npm run build

FROM python:3.12-slim
COPY --from=node:24-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=caddy:2-alpine /usr/bin/caddy /usr/bin/caddy
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
RUN useradd --system --uid 10001 --home-dir /tmp pulso
COPY --from=api /install /usr/local
WORKDIR /app
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY --from=web /app/.next/standalone ./web
COPY --from=web /app/.next/static ./web/.next/static
COPY --from=web /app/public ./web/public
COPY render/Caddyfile /etc/caddy/Caddyfile
COPY render/start.sh /start.sh
RUN chown -R pulso /app/web
USER pulso
# Render sets PORT; Caddy listens on it.
ENV PORT=10000 HOME=/tmp
EXPOSE 10000
CMD ["sh", "/start.sh"]
