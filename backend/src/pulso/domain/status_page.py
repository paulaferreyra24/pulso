"""The headline of a public status page (US-06 AC1)."""

from collections.abc import Iterable
from enum import StrEnum

from pulso.domain.incident import Status


class Overall(StrEnum):
    OPERATIONAL = "operational"
    PARTIAL_OUTAGE = "partial_outage"
    MAJOR_OUTAGE = "major_outage"


def overall_status(statuses: Iterable[Status]) -> Overall:
    """All down → major; some down → partial; otherwise operational.

    Callers pass only active (unpaused) monitors. A monitor not checked yet (UNKNOWN) is not
    an outage: there is no evidence of one.
    """
    statuses = list(statuses)
    down = sum(s is Status.DOWN for s in statuses)
    if down == 0:
        return Overall.OPERATIONAL
    if down == len(statuses):
        return Overall.MAJOR_OUTAGE
    return Overall.PARTIAL_OUTAGE
