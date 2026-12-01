"""Sign up, sign in, sessions and workspace settings (US-09, US-10, ADR-0005)."""

import hashlib
import secrets
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

from pulso.application.models import Principal, SessionToken, Workspace
from pulso.application.ports import AccountRepository, Clock, PasswordHasher
from pulso.domain.account import (
    RESERVED_SLUGS,
    InvalidAccount,
    normalize_email,
    slugify,
    validate_password,
    validate_slug,
)

SESSION_TTL = timedelta(days=14)


class InvalidCredentials(Exception):
    """Wrong email or password. Deliberately does not say which (no account enumeration)."""


class NotAuthenticated(Exception):
    pass


class EmailTaken(InvalidAccount):
    def __init__(self) -> None:
        super().__init__("An account with that email already exists. Sign in instead.")


class SlugTaken(InvalidAccount):
    def __init__(self) -> None:
        super().__init__("That address is taken. Choose another one.")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _new_session(accounts: AccountRepository, clock: Clock, account_id: UUID) -> SessionToken:
    token = secrets.token_urlsafe(32)
    now = clock.now()
    expires = now + SESSION_TTL
    await accounts.add_session(hash_token(token), account_id, now, expires)
    return SessionToken(token, expires)


async def _free_slug(accounts: AccountRepository, base: str) -> str:
    """'acme' → 'acme', or 'acme-2', 'acme-3'… if taken or reserved."""
    candidate = base
    for n in range(2, 100):
        if candidate not in RESERVED_SLUGS and await accounts.workspace_by_slug(candidate) is None:
            return candidate
        candidate = f"{base[: 40 - len(str(n)) - 1]}-{n}"
    return f"{base[:31]}-{secrets.token_hex(4)}"


async def sign_up(
    accounts: AccountRepository,
    hasher: PasswordHasher,
    clock: Clock,
    email: str,
    password: str,
    workspace_name: str,
) -> SessionToken:
    email = normalize_email(email)
    validate_password(password, email)
    name = workspace_name.strip()
    if not 1 <= len(name) <= 80:
        raise InvalidAccount("Give your workspace a name of up to 80 characters.")
    if await accounts.find_by_email(email) is not None:
        raise EmailTaken()
    slug = await _free_slug(accounts, slugify(name))
    workspace = Workspace(uuid4(), name, slug, alert_email=email, telegram_chat_id=None)
    account_id = uuid4()
    await accounts.create(account_id, email, hasher.hash(password), workspace, clock.now())
    return await _new_session(accounts, clock, account_id)


# A real Argon2 hash of a random string: verifying against it costs the same time as a real
# account, so response time does not reveal whether an email is registered.
_DUMMY_HASH: str | None = None


async def sign_in(
    accounts: AccountRepository, hasher: PasswordHasher, clock: Clock, email: str, password: str
) -> SessionToken:
    global _DUMMY_HASH
    try:
        email = normalize_email(email)
    except InvalidAccount as e:
        raise InvalidCredentials from e
    found = await accounts.find_by_email(email)
    if found is None:
        _DUMMY_HASH = _DUMMY_HASH or hasher.hash(secrets.token_hex(16))
        hasher.verify(_DUMMY_HASH, password)
        raise InvalidCredentials
    account_id, password_hash = found
    if not hasher.verify(password_hash, password):
        raise InvalidCredentials
    return await _new_session(accounts, clock, account_id)


async def authenticate(accounts: AccountRepository, clock: Clock, token: str | None) -> Principal:
    if not token:
        raise NotAuthenticated
    principal = await accounts.principal_for(hash_token(token), clock.now())
    if principal is None:
        raise NotAuthenticated
    return principal


async def sign_out(accounts: AccountRepository, token: str) -> None:
    await accounts.delete_session(hash_token(token))


async def update_workspace(
    accounts: AccountRepository,
    principal: Principal,
    name: str,
    slug: str,
    alert_email: str | None,
    telegram_chat_id: str | None,
) -> Workspace:
    current = principal.workspace
    name = name.strip()
    if not 1 <= len(name) <= 80:
        raise InvalidAccount("Give your workspace a name of up to 80 characters.")
    slug = validate_slug(slug.strip().lower())
    if slug != current.slug:
        other = await accounts.workspace_by_slug(slug)
        if other is not None and other.id != current.id:
            raise SlugTaken()
    email = normalize_email(alert_email) if alert_email and alert_email.strip() else None
    chat = telegram_chat_id.strip() if telegram_chat_id and telegram_chat_id.strip() else None
    if chat is not None and not chat.lstrip("-").isdigit():
        raise InvalidAccount("A Telegram chat id is a number, like 123456789 or -1001234567890.")
    updated = replace(current, name=name, slug=slug, alert_email=email, telegram_chat_id=chat)
    await accounts.update_workspace(updated)
    return updated
