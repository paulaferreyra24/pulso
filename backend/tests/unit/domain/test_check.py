from datetime import UTC, datetime

import pytest

from pulso.domain.check import Outcome, Probe, ProbeError, evaluate
from pulso.domain.monitor import MonitorSettings, StatusRange

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
SETTINGS = MonitorSettings(name="API", url="https://example.com")


def test_a_2xx_response_is_up() -> None:
    r = evaluate(SETTINGS, Probe(latency_ms=120, status_code=200), NOW)
    assert r.outcome is Outcome.UP
    assert r.ok
    assert (r.latency_ms, r.status_code, r.checked_at) == (120, 200, NOW)


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (ProbeError.TIMEOUT, Outcome.TIMEOUT),
        (ProbeError.CONNECTION, Outcome.CONNECTION_ERROR),
        (ProbeError.DNS, Outcome.DNS_ERROR),
        (ProbeError.TLS, Outcome.TLS_ERROR),
    ],
)
def test_transport_errors_map_to_their_outcome_us03_ac1(
    error: ProbeError, outcome: Outcome
) -> None:
    assert evaluate(SETTINGS, Probe(latency_ms=10_000, error=error), NOW).outcome is outcome


def test_a_fast_500_is_still_a_failure_us03_ac2() -> None:
    r = evaluate(SETTINGS, Probe(latency_ms=5, status_code=500), NOW)
    assert r.outcome is Outcome.UNEXPECTED_STATUS
    assert not r.ok


def test_expected_status_range_is_configurable() -> None:
    only_204 = MonitorSettings(name="x", url="https://x.dev", expected_status=StatusRange(204, 204))
    assert evaluate(only_204, Probe(1, status_code=204), NOW).ok
    assert not evaluate(only_204, Probe(1, status_code=200), NOW).ok


def test_missing_keyword_is_a_failure_us03_ac3() -> None:
    s = MonitorSettings(name="x", url="https://x.dev", keyword="All systems go")
    assert evaluate(s, Probe(1, status_code=200, body="<h1>All systems go</h1>"), NOW).ok
    assert evaluate(s, Probe(1, status_code=200, body="Maintenance"), NOW).outcome is (
        Outcome.KEYWORD_MISSING
    )
    assert evaluate(s, Probe(1, status_code=200, body=None), NOW).outcome is Outcome.KEYWORD_MISSING


def test_naive_datetimes_are_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        evaluate(SETTINGS, Probe(1, status_code=200), datetime(2026, 12, 1))  # noqa: DTZ001
