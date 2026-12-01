"""Telegram channel against a mocked Bot API: success, API errors, and no token in errors."""

import httpx
import pytest

from pulso.domain.alerts import AlertMessage
from pulso.infrastructure.channels import TelegramChannel, TelegramError

TOKEN = "123:secret-token"
MSG = AlertMessage("🔴 API is down", "details")


def channel(handler) -> TelegramChannel:  # type: ignore[no-untyped-def]
    return TelegramChannel(httpx.AsyncClient(transport=httpx.MockTransport(handler)), TOKEN)


async def test_sends_subject_and_text_to_the_chat() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json={"ok": True})

    await channel(handler).send("-100123", MSG)
    [req] = seen
    assert req.url.path == f"/bot{TOKEN}/sendMessage"
    body = req.read().decode()
    assert '"chat_id":"-100123"' in body.replace(" ", "")
    assert "API is down" in body


async def test_api_errors_raise_without_leaking_the_token() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"})

    with pytest.raises(TelegramError, match="chat not found") as err:
        await channel(handler).send("1", MSG)
    assert TOKEN not in str(err.value)
