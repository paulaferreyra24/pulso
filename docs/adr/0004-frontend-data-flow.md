# ADR-0004: The browser never calls the API — server components read, Server Actions write

- **Status:** accepted
- **Date:** 2026-12-01

## Context

The Next.js frontend needs monitor data (dashboard, detail, status page) and must create,
pause and delete monitors. The data changes every minute, so it must not be cached.

## Decision

1. **Reads** happen in React Server Components through `src/lib/api.ts`, marked
   `server-only`. Every read is uncached (`cache: "no-store"`) and wrapped in `<Suspense>`
   with a skeleton, so the page shell is prerendered and the data streams in (Partial
   Prerendering with Next.js Cache Components).
2. **Writes** are Server Actions in `src/app/actions.ts`. They call the API from the server,
   then `refresh()` the router. Domain validation messages are returned to the form as is.
3. The API URL (`PULSO_API_URL`) is a server-side variable; the browser never sees it.

## Alternatives considered

| Option                                 | Why not                                                         |
| -------------------------------------- | --------------------------------------------------------------- |
| Client-side fetching (SWR, React Query) | Needs CORS and a public API URL; slower first paint            |
| `"use cache"` with revalidation        | Status data must be live; a stale "all good" is the worst failure of a status page |
| Next.js route handlers as a proxy      | A second API layer to maintain for no gain over Server Actions  |

## Consequences

- No CORS configuration; the API can stay on a private network.
- Pages work without JavaScript for reading; forms degrade to full posts.
- React resets forms after an action; on error the action returns the typed values so the
  form is refilled (found while testing in the browser).
