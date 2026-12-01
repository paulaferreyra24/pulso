"""HTTP prober: one request per check, network failures turned into ProbeError (US-03 AC1)."""

import socket
import ssl
import time

import httpx

from pulso.domain.check import Probe, ProbeError
from pulso.domain.monitor import MonitorSettings


def _causes(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    seen: BaseException | None = exc
    while seen is not None and seen not in chain:
        chain.append(seen)
        seen = seen.__cause__ or seen.__context__
    return chain


def classify(exc: httpx.TransportError) -> ProbeError:
    """Maps an httpx failure to the domain's vocabulary. Unknown transport errors are CONNECTION."""
    if isinstance(exc, httpx.TimeoutException):
        return ProbeError.TIMEOUT
    chain = _causes(exc)
    if any(isinstance(e, ssl.SSLError) for e in chain):
        return ProbeError.TLS
    if any(isinstance(e, socket.gaierror) for e in chain):
        return ProbeError.DNS
    text = " ".join(str(e).lower() for e in chain)
    if "certificate" in text or "ssl" in text:
        return ProbeError.TLS
    if "getaddrinfo" in text or "name or service not known" in text or "nodename" in text:
        return ProbeError.DNS
    return ProbeError.CONNECTION


class HttpxProber:
    def __init__(self, client: httpx.AsyncClient, max_body_bytes: int = 64 * 1024) -> None:
        self.client = client
        self.max_body_bytes = max_body_bytes

    async def probe(self, settings: MonitorSettings) -> Probe:
        start = time.perf_counter()

        def elapsed_ms() -> float:
            return round((time.perf_counter() - start) * 1000, 1)

        try:
            async with self.client.stream(
                settings.method, settings.url, timeout=settings.timeout_s, follow_redirects=True
            ) as response:
                body: str | None = None
                if settings.keyword is not None:
                    # Read only what is needed to look for the keyword, never a whole download.
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in response.aiter_bytes():
                        chunks.append(chunk)
                        size += len(chunk)
                        if size >= self.max_body_bytes:
                            break
                    body = b"".join(chunks)[: self.max_body_bytes].decode(
                        response.encoding or "utf-8", errors="replace"
                    )
                return Probe(elapsed_ms(), status_code=response.status_code, body=body)
        except httpx.TransportError as exc:
            return Probe(elapsed_ms(), error=classify(exc))
