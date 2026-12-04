# ADR-0007: Limit sign-in and sign-up attempts per account and per address, counted in PostgreSQL

- **Status:** accepted
- **Date:** 2026-12-04

## Context

ADR-0005 left rate limiting on `/auth/login` for before the public deploy. Without it anyone
can guess a password as fast as the server hashes, try many accounts, or create accounts in
bulk, each costing an Argon2 hash. The browser never calls the API itself (ADR-0004): every
sign-in arrives from the web server, so the API sees one address for all visitors unless the
web server passes the visitor's on.

## Decision

1. **Two limits on sign-in, one on sign-up**, in `domain/throttle.py`:
   - 10 attempts per account (email) per 15 minutes — guessing one person's password;
   - 30 attempts per address per 15 minutes — trying many accounts from one place;
   - 10 sign-ups per address per hour.
2. **Counted in PostgreSQL** (`auth_attempts`), so every API process shares the count. Keys
   are `<kind>:<SHA-256 of the email or address>`: no email or address is stored. Rows older
   than a day are purged with the hourly purge.
3. **Record first, then decide.** An attempt is committed before the earlier ones are read,
   so a burst of concurrent attempts cannot all slip under the limit. A refused attempt is
   deleted again, so retrying while refused does not extend the wait.
4. **Refused means 429** with `Retry-After` and "Too many attempts. Try again in N minutes."
   — even with the right password, so a refusal never reveals whether a guess was right.
   The right password otherwise clears the account's earlier failures.
5. **The visitor's address**: the reverse proxy sets `X-Forwarded-For`, the web server
   forwards it on sign-in and sign-up, and uvicorn applies it only from the proxies listed in
   `--forwarded-allow-ips`. A visitor cannot pick their own address.

## Alternatives considered

| Option                                   | Why not                                                                                  |
| ---------------------------------------- | ---------------------------------------------------------------------------------------- |
| Counters in process memory (slowapi)     | Reset on restart and not shared between API processes                                    |
| Rate limiting only at the reverse proxy  | It cannot tell a failed sign-in from a good one, nor count per account                    |
| Lock the account after N failures        | Lets anyone lock a person out indefinitely; a 15-minute window bounds that to 15 minutes |
| CAPTCHA after a few failures             | A third-party service and friction for a demo app; can be added on top later             |

## Consequences

- Someone who knows an email can keep that person from signing in, at most 15 minutes at a
  time, by failing 10 times per window. Existing sessions are not affected.
- A whole office behind one address shares 30 attempts per 15 minutes.
- Every sign-in costs one insert and one indexed read before the password is checked.
- Deployment must run uvicorn with `--proxy-headers --forwarded-allow-ips <proxies>`; without
  it every visitor counts as the web server's address, and the per-address limits apply to
  everyone together.
