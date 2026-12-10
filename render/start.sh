#!/bin/sh
# Runs the API, the worker, the dashboard and Caddy side by side. If any stops, the container
# exits and Render starts it again. While Render keeps the service asleep, nothing is checked.
set -eu

# DATABASE_URL is a libpq address, postgresql://user:password@host[:port]/database?options,
# as Neon shows it. Pulso connects with asyncpg, which takes SSL as its own option.
: "${DATABASE_URL:?set DATABASE_URL to the PostgreSQL connection string}"
url=$(printf '%s' "$DATABASE_URL" | sed 's/-pooler\././')
rest=${url#*://}
case "$url" in
*sslmode=disable*) ssl=disable ;;
*) ssl=require ;;
esac
export PULSO_DATABASE_URL="postgresql+asyncpg://${rest%%\?*}?ssl=$ssl"
# Badge snippets point at this service's own address.
export PULSO_PUBLIC_API_URL="${PULSO_PUBLIC_API_URL:-${RENDER_EXTERNAL_URL:-http://localhost:$PORT}}"

# Caddy first, so the port opens at once; it holds requests until the others answer.
caddy run --config /etc/caddy/Caddyfile --adapter caddyfile &
caddy=$!
alembic upgrade head
uvicorn pulso.api.app:app --host 127.0.0.1 --port 8000 \
	--proxy-headers --forwarded-allow-ips 127.0.0.1 &
api=$!
python -m pulso.worker &
worker=$!
(cd web && HOSTNAME=127.0.0.1 PORT=3000 PULSO_API_URL=http://127.0.0.1:8000 exec node server.js) &
web=$!

trap 'kill "$api" "$worker" "$web" "$caddy" 2>/dev/null; exit 0' TERM INT
while kill -0 "$api" 2>/dev/null && kill -0 "$worker" 2>/dev/null \
	&& kill -0 "$web" 2>/dev/null && kill -0 "$caddy" 2>/dev/null; do
	sleep 2
done
echo "start.sh: a process stopped, exiting" >&2
kill "$api" "$worker" "$web" "$caddy" 2>/dev/null || true
exit 1
