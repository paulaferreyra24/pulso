import pytest

from pulso.domain.monitor import InvalidMonitor, MonitorSettings, StatusRange


def make(**kw: object) -> MonitorSettings:
    base: dict[str, object] = {"name": "API", "url": "https://example.com/health"}
    return MonitorSettings(**(base | kw))  # type: ignore[arg-type]


def test_defaults_are_sensible_us01_ac1() -> None:
    m = make()
    assert (m.method, m.interval_s, m.timeout_s) == ("GET", 60, 10.0)
    assert 200 in m.expected_status
    assert 399 in m.expected_status
    assert 404 not in m.expected_status
    assert (m.failure_threshold, m.recovery_threshold) == (2, 1)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"url": "example.com"}, "http:// or https://"),
        ({"url": "ftp://example.com"}, "http:// or https://"),
        ({"url": "https://"}, "include a host"),
        ({"interval_s": 10}, "between 30 s"),
        ({"timeout_s": 0}, "timeout"),
        ({"interval_s": 30, "timeout_s": 30}, "shorter than the interval"),
        ({"method": "DELETE"}, "Method"),
        ({"name": "  "}, "name"),
        ({"keyword": " "}, "keyword"),
        ({"failure_threshold": 0}, "Thresholds"),
        ({"expected_status": StatusRange(300, 200)}, "Expected status"),
    ],
)
def test_rejects_invalid_settings_with_a_clear_message_us01_ac2(
    changes: dict[str, object], message: str
) -> None:
    with pytest.raises(InvalidMonitor, match=message):
        make(**changes)
