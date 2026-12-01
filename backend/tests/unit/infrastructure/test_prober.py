"""The prober turns HTTP responses and network failures into domain Probes, without real I/O."""

import socket
import ssl
from collections.abc import Callable

import httpx
import pytest

from pulso.domain.check import ProbeError
from pulso.domain.monitor import MonitorSettings
from pulso.infrastructure.prober import HttpxProber, classify

URL = "https://site.example/health"


def prober(handler: Callable[[httpx.Request], httpx.Response], max_body: int = 1024) -> HttpxProber:
    return HttpxProber(httpx.AsyncClient(transport=httpx.MockTransport(handler)), max_body)


async def test_records_status_and_latency() -> None:
    p = await prober(lambda r: httpx.Response(503)).probe(MonitorSettings(name="x", url=URL))
    assert p.status_code == 503
    assert p.error is None
    assert p.latency_ms >= 0
    assert p.body is None  # body not read when no keyword is configured


async def test_reads_body_only_up_to_the_limit_for_keyword_checks() -> None:
    big = b"A" * 5000 + b"needle"
    p = await prober(lambda r: httpx.Response(200, content=big), max_body=1024).probe(
        MonitorSettings(name="x", url=URL, keyword="needle")
    )
    assert p.body is not None
    assert len(p.body) == 1024
    assert "needle" not in p.body


async def test_uses_the_configured_method() -> None:
    seen: list[str] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r.method)
        return httpx.Response(200)

    await prober(handler).probe(MonitorSettings(name="x", url=URL, method="HEAD"))
    assert seen == ["HEAD"]


def _raise(exc: Exception) -> Callable[[httpx.Request], httpx.Response]:
    def handler(r: httpx.Request) -> httpx.Response:
        raise exc

    return handler


def _with_cause(exc: Exception, cause: BaseException) -> Exception:
    exc.__cause__ = cause
    return exc


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (httpx.ConnectTimeout("slow"), ProbeError.TIMEOUT),
        (httpx.ReadTimeout("slow"), ProbeError.TIMEOUT),
        (
            _with_cause(httpx.ConnectError("x"), socket.gaierror(11001, "getaddrinfo failed")),
            ProbeError.DNS,
        ),
        (_with_cause(httpx.ConnectError("x"), ssl.SSLError("bad cert")), ProbeError.TLS),
        (httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]"), ProbeError.TLS),
        (httpx.ConnectError("Connection refused"), ProbeError.CONNECTION),
        (httpx.RemoteProtocolError("peer closed"), ProbeError.CONNECTION),
    ],
)
async def test_network_failures_become_probe_errors(exc: Exception, expected: ProbeError) -> None:
    p = await prober(_raise(exc)).probe(MonitorSettings(name="x", url=URL))
    assert p.error is expected
    assert p.status_code is None


def test_classify_is_total() -> None:
    assert classify(httpx.TransportError("anything else")) is ProbeError.CONNECTION
