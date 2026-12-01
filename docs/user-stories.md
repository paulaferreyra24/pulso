# User stories

Status: `todo` · `doing` · `done`. A story is `done` only when its acceptance criteria (AC)
were checked by running the system (CLAUDE.md §7); green tests alone mean `doing`.

## Epic 1 — Monitors

### US-01 Create a monitor — `done`
As an owner, I want to add a URL to watch, so that I know whether it works.

- AC1: I give a name and a URL; method (GET by default), interval (60 s default, 30 s minimum), timeout (10 s default) and expected status range (200–399 default) are optional.
- AC2: An invalid URL or an interval under the minimum is rejected with a clear message.
- AC3: The first check runs within one interval of creation.

### US-02 Manage monitors — `done`
As an owner, I want to edit, pause and delete monitors, so that my list stays useful.

- AC1: A paused monitor is not checked and does not count against uptime while paused.
- AC2: Deleting a monitor removes it from the status page; its history is kept for 30 days. The worker purges them hourly (verified by tests; 30 days cannot be watched live).

## Epic 2 — Checks and incidents

### US-03 Check a URL — `done`
As an owner, I want each check to record what happened, so that I can see why something failed.

- AC1: A check records time, latency, status code and an outcome: `up`, `timeout`, `connection_error`, `dns_error`, `tls_error`, `unexpected_status` or `keyword_missing`.
- AC2: A response outside the expected status range is a failure even if it is fast.
- AC3: If a keyword is configured, a body without it is a failure. Only the first 64 KB are read, so the keyword must appear there (large pages like GitHub's put content further down).

### US-04 Detect incidents — `done`
As an owner, I want an incident opened only when a service is really down, so that I trust the alerts.

- AC1: An incident opens after N consecutive failures (failure threshold, default 2).
- AC2: It resolves after M consecutive successes (recovery threshold, default 1).
- AC3: One failure between successes never opens an incident.
- AC4: The incident keeps its start, end, duration and the cause of the first failure.

## Epic 3 — Alerts

### US-05 Get alerted — `done`
As an owner, I want a message when an incident opens and when it resolves, so that I can act.

- AC1: Email and Telegram channels; each monitor can use any of them. Alerts go to the workspace's channels (ADR-0006). Email verified end to end with a real SMTP server; Telegram against a mocked Bot API until a bot token is configured.
- AC2: One message per transition: never a repeat for the same open incident.
- AC3: The resolved message includes how long the incident lasted.

## Epic 4 — Status page

### US-06 Public status page — `done`
As a visitor, I want to see if a service works right now and how it worked recently.

- AC1: Overall state at the top: all operational, partial outage or major outage.
- AC2: Per monitor: current state, uptime for 90 days as daily bars, and percentage.
- AC3: Recent incidents with start, duration and cause.
- AC4: Available at `/s/<workspace-slug>` without login.

### US-07 Response times — `done`
As an owner, I want response-time charts, so that I notice a service getting slower before it fails.

- AC1: Chart for 24 h and 7 d with median and p95.

### US-08 Uptime badge — `done`
As an owner, I want an SVG badge with my uptime, so that I can show it in a README.

- AC1: `/badge/<monitor-id>.svg` returns a badge with the 30-day uptime, cached for 5 minutes.

## Epic 5 — Accounts

### US-09 Sign up and sign in — `done`
- AC1: Email and password; passwords hashed with Argon2; sessions expire.

### US-10 Workspace — `done`
- AC1: Each account has a workspace with a unique, editable public slug.

## Backlog (1.1)

- US-11 SSL certificate expiry warnings
- US-12 Checks from a second region to confirm an outage
- US-13 Scheduled maintenance windows shown on the status page
