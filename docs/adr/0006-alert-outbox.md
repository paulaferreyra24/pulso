# ADR-0006: Deliver alerts through a transactional outbox with retries

- **Status:** accepted
- **Date:** 2026-12-01

## Context

An alert must be sent **exactly when** an incident opens or resolves (US-05): never lost,
never repeated. Sending it inline after saving the check has two failure modes: the process
can crash between the commit and the send (alert lost), and a slow or failing SMTP server
blocks the checks of every other monitor. With two channels, retrying "the alert" would
resend the email when only Telegram failed.

## Decision

1. `record_check` writes the check, the incident change **and one `alerts` row per configured
   channel of the workspace** in the same transaction. The destination is captured at that
   moment. An alert exists if and only if the incident transition was committed.
2. `deliver_alerts` (run by the worker after each check round) claims due rows with
   `FOR UPDATE SKIP LOCKED` and a **lease**: claimed rows are hidden for 5 minutes, so a
   sender that crashes mid-send releases them, and concurrent senders never take the same row.
3. Each row is sent once per channel. On failure it is retried with **exponential backoff**
   (30 s, 1 min, 2 min … capped at 1 h); after 8 attempts it is marked failed and keeps its
   last error for inspection. An unconfigured channel fails immediately with a clear message.
4. Channels: **email over SMTP** and **Telegram Bot API**. Locally, Mailpit catches emails.

## Alternatives considered

| Option                         | Why not                                                         |
| ------------------------------ | --------------------------------------------------------------- |
| Send inline after the commit   | Lost on crash between commit and send; slow channels delay checks |
| Message broker (Redis, RabbitMQ) | Two-phase problem again (DB commit + publish); more infrastructure (see ADR-0002) |
| One row per event for all channels | A retry for one failing channel would resend the others     |

## Consequences

- At-least-once delivery per channel: a crash after the provider accepted a message but before
  `mark_sent` can send it twice. Accepted: a rare duplicate beats a missed outage.
- Alert history is queryable (`alerts` table): sent time, attempts and last error per channel.
