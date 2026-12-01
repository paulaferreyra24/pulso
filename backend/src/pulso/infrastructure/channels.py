"""Alert channels: email over SMTP and Telegram's Bot API. Both raise on failure (ADR-0006)."""

from email.message import EmailMessage

import aiosmtplib
import httpx

from pulso.domain.alerts import AlertMessage


class EmailChannel:
    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        username: str | None = None,
        password: str | None = None,
        starttls: bool = False,
    ) -> None:
        self.host, self.port, self.sender = host, port, sender
        self.username, self.password, self.starttls = username, password, starttls

    async def send(self, destination: str, message: AlertMessage) -> None:
        email = EmailMessage()
        email["From"] = self.sender
        email["To"] = destination
        email["Subject"] = message.subject
        email.set_content(message.text)
        await aiosmtplib.send(
            email,
            hostname=self.host,
            port=self.port,
            username=self.username,
            password=self.password,
            start_tls=self.starttls,
            timeout=15,
        )


class TelegramError(RuntimeError):
    pass


class TelegramChannel:
    API = "https://api.telegram.org"

    def __init__(self, client: httpx.AsyncClient, bot_token: str) -> None:
        self.client = client
        self.bot_token = bot_token

    async def send(self, destination: str, message: AlertMessage) -> None:
        r = await self.client.post(
            f"{self.API}/bot{self.bot_token}/sendMessage",
            json={"chat_id": destination, "text": f"{message.subject}\n\n{message.text}"},
            timeout=15,
        )
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or not body.get("ok"):
            # Never include the token in the error: it ends up in logs and in the outbox.
            raise TelegramError(f"Telegram answered {r.status_code}: {body.get('description', '')}")
