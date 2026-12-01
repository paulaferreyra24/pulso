# ADR-0005: Opaque session tokens stored as hashes, kept in an httpOnly cookie by the web server

- **Status:** accepted
- **Date:** 2026-12-01

## Context

Pulso needs accounts so monitors and status pages belong to someone (US-09, US-10). Until
then the API was open and could not be deployed. The web app already talks to the API only
from its server (ADR-0004).

## Decision

1. **Passwords** are hashed with **Argon2id** (`argon2-cffi` defaults). Minimum 10 characters.
2. **Sessions** are random 256-bit tokens (`secrets.token_urlsafe(32)`). The database stores
   only their **SHA-256**; a leaked `sessions` table does not contain usable sessions.
   They expire after 14 days and are deleted on logout.
3. The **API** accepts `Authorization: Bearer <token>`. The **web server** keeps the token in
   an `httpOnly`, `SameSite=Lax` (and `Secure` in production) cookie and forwards it. Browser
   JavaScript never sees the token, so an XSS bug cannot steal it.
4. **Login errors are generic** ("Wrong email or password") and an unknown email still runs
   an Argon2 verification against a dummy hash, so neither the message nor the response time
   reveals which emails are registered.
5. **Isolation:** every monitor use case receives the caller's workspace. A monitor from
   another workspace is reported as **404, not 403**, so ids cannot be probed for existence.
6. One workspace per account in 1.0. The public status page lives at `/s/<slug>`.

## Alternatives considered

| Option                          | Why not                                                                 |
| ------------------------------- | ----------------------------------------------------------------------- |
| JWT access tokens               | Cannot be revoked on logout without a denylist, which is a session table anyway |
| Auth library / external provider (Auth.js, Clerk) | Hides the part this project wants to show; adds a dependency for email+password only |
| Token in `localStorage`         | Readable by any script on the page                                      |
| bcrypt                          | Fine, but Argon2id is the current OWASP recommendation                  |

## Consequences

- Logout and session revocation are a single `DELETE`.
- Every authenticated request costs one indexed lookup; acceptable at this scale.
- Not yet done: rate limiting on `/auth/login` (planned before the public deploy), email
  verification and password reset.
