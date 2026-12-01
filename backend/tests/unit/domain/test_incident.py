"""US-04: incidents open and close only when a service is really down / back."""

from datetime import UTC, datetime, timedelta

from pulso.domain.check import CheckResult, Outcome
from pulso.domain.incident import (
    Event,
    IncidentOpened,
    IncidentResolved,
    MonitorState,
    Status,
    transition,
)

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
UP, TIMEOUT, E500 = Outcome.UP, Outcome.TIMEOUT, Outcome.UNEXPECTED_STATUS


def run(
    outcomes: list[Outcome], failure: int = 2, recovery: int = 1, state: MonitorState | None = None
) -> tuple[MonitorState, list[Event]]:
    """Feeds one check per minute starting at T0."""
    s = state or MonitorState()
    events: list[Event] = []
    for i, o in enumerate(outcomes):
        result = CheckResult(T0 + timedelta(minutes=i), o, latency_ms=100)
        s, new = transition(s, result, failure, recovery)
        events += new
    return s, events


def test_new_monitor_becomes_up_on_first_success() -> None:
    assert MonitorState().status is Status.UNKNOWN
    state, events = run([UP])
    assert state.status is Status.UP
    assert events == []


def test_opens_after_n_consecutive_failures_ac1() -> None:
    state, events = run([UP, TIMEOUT])
    assert state.status is Status.UP
    assert events == []
    state, events = run([UP, TIMEOUT, TIMEOUT])
    assert state.status is Status.DOWN
    assert events == [IncidentOpened(started_at=T0 + timedelta(minutes=1), cause=TIMEOUT)]


def test_incident_starts_at_the_first_failure_and_keeps_its_cause_ac4() -> None:
    _, events = run([UP, E500, TIMEOUT, TIMEOUT], failure=3)
    assert events == [IncidentOpened(started_at=T0 + timedelta(minutes=1), cause=E500)]


def test_one_failure_between_successes_never_opens_an_incident_ac3() -> None:
    state, events = run([UP, TIMEOUT, UP, TIMEOUT, UP, TIMEOUT, UP])
    assert events == []
    assert state.status is Status.UP
    assert state.failing_since is None


def test_resolves_after_m_consecutive_successes_ac2() -> None:
    _, events = run([UP, TIMEOUT, TIMEOUT, UP], recovery=1)
    assert events[-1] == IncidentResolved(
        started_at=T0 + timedelta(minutes=1), resolved_at=T0 + timedelta(minutes=3)
    )
    state, events = run([UP, TIMEOUT, TIMEOUT, UP], recovery=2)
    assert state.status is Status.DOWN
    assert len(events) == 1
    state, events = run([UP, TIMEOUT, TIMEOUT, UP, UP], recovery=2)
    assert state.status is Status.UP
    assert isinstance(events[-1], IncidentResolved)


def test_a_flapping_recovery_does_not_resolve_ac2() -> None:
    state, events = run([TIMEOUT, TIMEOUT, UP, TIMEOUT, UP], recovery=2)
    assert state.status is Status.DOWN
    assert [type(e) for e in events] == [IncidentOpened]


def test_resolved_incident_reports_duration_ac4() -> None:
    _, events = run([TIMEOUT, TIMEOUT, TIMEOUT, UP])
    resolved = events[-1]
    assert isinstance(resolved, IncidentResolved)
    assert resolved.duration == timedelta(minutes=3)


def test_exactly_one_event_per_transition_us05_ac2() -> None:
    _, events = run([TIMEOUT] * 10 + [UP] * 5 + [TIMEOUT] * 3)
    assert [type(e) for e in events] == [IncidentOpened, IncidentResolved, IncidentOpened]


def test_threshold_of_one_opens_immediately() -> None:
    _, events = run([UP, TIMEOUT], failure=1)
    assert events == [IncidentOpened(started_at=T0 + timedelta(minutes=1), cause=TIMEOUT)]
