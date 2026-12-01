"""The incident state machine (US-04, ADR-0003). Pure: no clock, no I/O."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

from pulso.domain.check import CheckResult, Outcome


class Status(StrEnum):
    UNKNOWN = "unknown"  # no successful check yet and not down
    UP = "up"
    DOWN = "down"


@dataclass(frozen=True, slots=True)
class MonitorState:
    status: Status = Status.UNKNOWN
    consecutive_failures: int = 0
    consecutive_successes: int = 0
    # First failure of the current failing run: an incident starts here (ADR-0003 §2).
    failing_since: datetime | None = None
    failing_cause: Outcome | None = None


@dataclass(frozen=True, slots=True)
class IncidentOpened:
    started_at: datetime
    cause: Outcome


@dataclass(frozen=True, slots=True)
class IncidentResolved:
    started_at: datetime
    resolved_at: datetime

    @property
    def duration(self) -> timedelta:
        return self.resolved_at - self.started_at


Event = IncidentOpened | IncidentResolved


def transition(
    state: MonitorState,
    result: CheckResult,
    failure_threshold: int,
    recovery_threshold: int,
) -> tuple[MonitorState, list[Event]]:
    """Applies one check result. Returns the new state and the events it caused."""
    if result.ok:
        return _on_success(state, result, recovery_threshold)
    return _on_failure(state, result, failure_threshold)


def _on_success(
    state: MonitorState, result: CheckResult, recovery_threshold: int
) -> tuple[MonitorState, list[Event]]:
    successes = state.consecutive_successes + 1
    if state.status is Status.DOWN:
        if successes < recovery_threshold:
            return replace(state, consecutive_successes=successes, consecutive_failures=0), []
        assert state.failing_since is not None  # DOWN always has a start (set on opening)
        resolved = IncidentResolved(started_at=state.failing_since, resolved_at=result.checked_at)
        return MonitorState(Status.UP, consecutive_successes=successes), [resolved]
    # UP or UNKNOWN: any success clears a failing run that never became an incident (AC3).
    return MonitorState(Status.UP, consecutive_successes=successes), []


def _on_failure(
    state: MonitorState, result: CheckResult, failure_threshold: int
) -> tuple[MonitorState, list[Event]]:
    failures = state.consecutive_failures + 1
    since = state.failing_since or result.checked_at
    cause = state.failing_cause or result.outcome
    if state.status is Status.DOWN:
        # Still down. A success run that did not reach the recovery threshold is forgotten.
        return replace(state, consecutive_failures=failures, consecutive_successes=0), []
    if failures >= failure_threshold:
        down = MonitorState(Status.DOWN, failures, 0, failing_since=since, failing_cause=cause)
        return down, [IncidentOpened(started_at=since, cause=cause)]
    return replace(
        state,
        consecutive_failures=failures,
        consecutive_successes=0,
        failing_since=since,
        failing_cause=cause,
    ), []
