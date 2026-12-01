# Pulso web

Next.js dashboard and public status page. See the [root README](../README.md) and
[ADR-0004](../docs/adr/0004-frontend-data-flow.md) for how it talks to the API.

```bash
npm install
npm run dev -- --port 3001   # needs the API on PULSO_API_URL (default http://localhost:8000)
npm run check                # route types, typecheck, lint, unit tests
```
