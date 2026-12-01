"""Small adapters: the real clock and a notifier that logs (email and Telegram come in M4)."""

import logging
from datetime import UTC, datetime

from pulso.application.models import Monitor
from pulso.domain.incident import Event, IncidentOpened, IncidentResolved

log = logging.getLogger("pulso.alerts")


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class LogNotifier:
    async def notify(self, monitor: Monitor, event: Event) -> None:
        name = monitor.settings.name
        if isinstance(event, IncidentOpened):
            log.warning("DOWN  %s (%s): %s", name, monitor.settings.url, event.cause.value)
        elif isinstance(event, IncidentResolved):
            log.warning("UP    %s after %s", name, event.duration)
