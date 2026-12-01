# Vision

## Problem

Small teams and solo developers find out their site is down when a user tells them.
Commercial monitors are priced for companies; the free ones hide the data behind their brand.

## Pitch

Pulso checks your URLs every minute, tells you the moment one goes down and when it comes
back, and gives you a public status page your users can trust — with real uptime numbers,
response times and an honest incident history.

## Goals

1. **Trustworthy signals.** No false alarms from one slow response; no missed outages.
   The rules for "down" and "recovered" are explicit, configurable and tested.
2. **Useful in one minute.** Paste a URL, get a check running and a status page link.
3. **Honest numbers.** Uptime is computed from incidents over a stated window, not rounded up.
4. **Cheap to run.** One API process, one worker, one PostgreSQL. No extra infrastructure.

## Users

- **Owner:** a developer or small team that runs a few services.
- **Visitor:** someone opening a public status page to see if a service is working.

## Scope — version 1.0

- Accounts and workspaces; a public status page per workspace
- HTTP(S) monitors: method, expected status range, optional keyword, interval, timeout
- Incident detection with failure/recovery thresholds
- Alerts by email and Telegram on incident opened and resolved
- Uptime (24 h, 7 d, 90 d) and response-time charts
- Public read API and an embeddable uptime badge (SVG)

## Non-goals (for now)

- Checks from several regions (single region in 1.0)
- TCP, ping, DNS or SSL-expiry checks (candidates for 1.1)
- Paid plans, billing, team roles beyond owner

## Success looks like

- Pulso monitors its own author's projects in production.
- An outage is detected within two check intervals and alerted within ten seconds after.
