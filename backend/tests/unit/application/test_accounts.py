from datetime import timedelta

import pytest

from pulso.application.accounts import (
    SESSION_TTL,
    EmailTaken,
    InvalidCredentials,
    NotAuthenticated,
    SlugTaken,
    TooManyAttempts,
    authenticate,
    hash_token,
    sign_in,
    sign_out,
    sign_up,
    update_workspace,
)
from pulso.domain.account import InvalidAccount
from pulso.domain.throttle import (
    ATTEMPTS_KEPT,
    LOGIN_PER_ADDRESS,
    LOGIN_PER_EMAIL,
    SIGNUP_PER_ADDRESS,
)
from tests.fakes import FakeClock, FakeHasher, InMemoryAccountRepository

PW = "correct horse battery"


@pytest.fixture
def ctx() -> tuple[InMemoryAccountRepository, FakeHasher, FakeClock]:
    return InMemoryAccountRepository(), FakeHasher(), FakeClock()


Ctx = tuple[InMemoryAccountRepository, FakeHasher, FakeClock]


async def test_sign_up_then_authenticate_us09(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    session = await sign_up(accounts, hasher, clock, " Paula@Example.com ", PW, "Paula Labs")
    me = await authenticate(accounts, clock, session.token)
    assert me.email == "paula@example.com"
    assert me.workspace.slug == "paula-labs"
    assert me.workspace.alert_email == "paula@example.com"


async def test_tokens_are_stored_only_as_hashes_adr_0005(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    session = await sign_up(accounts, hasher, clock, "p@x.dev", PW, "Acme")
    assert session.token not in accounts.sessions
    assert hash_token(session.token) in accounts.sessions


async def test_sessions_expire(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    session = await sign_up(accounts, hasher, clock, "p@x.dev", PW, "Acme")
    clock.advance(seconds=SESSION_TTL.total_seconds() + 1)
    with pytest.raises(NotAuthenticated):
        await authenticate(accounts, clock, session.token)


async def test_sign_out_ends_the_session(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    session = await sign_up(accounts, hasher, clock, "p@x.dev", PW, "Acme")
    await sign_out(accounts, session.token)
    with pytest.raises(NotAuthenticated):
        await authenticate(accounts, clock, session.token)
    with pytest.raises(NotAuthenticated):
        await authenticate(accounts, clock, None)


async def test_wrong_password_and_unknown_email_look_the_same(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    await sign_up(accounts, hasher, clock, "p@x.dev", PW, "Acme")
    with pytest.raises(InvalidCredentials):
        await sign_in(accounts, hasher, clock, "p@x.dev", "wrong password!")
    with pytest.raises(InvalidCredentials):
        await sign_in(accounts, hasher, clock, "nobody@x.dev", PW)
    with pytest.raises(InvalidCredentials):
        await sign_in(accounts, hasher, clock, "not an email", PW)
    assert (await sign_in(accounts, hasher, clock, "P@X.dev", PW)).token


async def test_duplicate_email_is_rejected(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    await sign_up(accounts, hasher, clock, "p@x.dev", PW, "Acme")
    with pytest.raises(EmailTaken):
        await sign_up(accounts, hasher, clock, "P@x.dev", PW, "Other")


async def test_taken_and_reserved_slugs_get_a_suffix_us10(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    a = await sign_up(accounts, hasher, clock, "a@x.dev", PW, "Acme")
    b = await sign_up(accounts, hasher, clock, "b@x.dev", PW, "ACME!")
    c = await sign_up(accounts, hasher, clock, "c@x.dev", PW, "Status")
    slugs = [(await authenticate(accounts, clock, s.token)).workspace.slug for s in (a, b, c)]
    assert slugs == ["acme", "acme-2", "status-2"]


async def test_update_workspace_validates_everything(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    await sign_up(accounts, hasher, clock, "a@x.dev", PW, "Acme")
    s = await sign_up(accounts, hasher, clock, "b@x.dev", PW, "Beta")
    me = await authenticate(accounts, clock, s.token)
    with pytest.raises(SlugTaken):
        await update_workspace(accounts, me, "Beta", "acme", None, None)
    with pytest.raises(InvalidAccount, match="Telegram"):
        await update_workspace(accounts, me, "Beta", "beta", None, "@mychannel")
    ws = await update_workspace(accounts, me, " Beta Co ", "Beta-Co", " ", "-1001234567890")
    assert (ws.name, ws.slug, ws.alert_email, ws.telegram_chat_id) == (
        "Beta Co",
        "beta-co",
        None,
        "-1001234567890",
    )
    assert accounts.workspaces[ws.id] == ws
    assert clock.now() - timedelta(seconds=1) < clock.now()


# ── Throttling sign-in and sign-up (ADR-0007) ────────────────────────────────


async def _fail(
    accounts: InMemoryAccountRepository,
    hasher: FakeHasher,
    clock: FakeClock,
    email: str = "p@x.dev",
    address: str | None = None,
) -> None:
    with pytest.raises(InvalidCredentials):
        await sign_in(accounts, hasher, clock, email, "wrong password!", address)


async def test_guessing_one_accounts_password_is_stopped_adr_0007(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    await sign_up(accounts, hasher, clock, "p@x.dev", PW, "Acme")
    for _ in range(LOGIN_PER_EMAIL.attempts):
        await _fail(accounts, hasher, clock)
    # Even the right password waits: the attacker must not learn it was right.
    with pytest.raises(TooManyAttempts) as refused:
        await sign_in(accounts, hasher, clock, "P@X.dev ", PW)
    assert refused.value.wait == LOGIN_PER_EMAIL.window


async def test_trying_while_refused_does_not_extend_the_wait(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    await sign_up(accounts, hasher, clock, "p@x.dev", PW, "Acme")
    for _ in range(LOGIN_PER_EMAIL.attempts):
        await _fail(accounts, hasher, clock)
    for _ in range(5):
        clock.advance(minutes=1)
        with pytest.raises(TooManyAttempts):
            await sign_in(accounts, hasher, clock, "p@x.dev", "wrong password!")
    clock.advance(seconds=LOGIN_PER_EMAIL.window.total_seconds() - 5 * 60)
    assert await sign_in(accounts, hasher, clock, "p@x.dev", PW)


async def test_the_right_password_forgives_earlier_typos(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    await sign_up(accounts, hasher, clock, "p@x.dev", PW, "Acme")
    for _ in range(LOGIN_PER_EMAIL.attempts - 1):
        await _fail(accounts, hasher, clock)
    await sign_in(accounts, hasher, clock, "p@x.dev", PW)
    for _ in range(LOGIN_PER_EMAIL.attempts - 1):
        await _fail(accounts, hasher, clock)
    assert await sign_in(accounts, hasher, clock, "p@x.dev", PW)


async def test_trying_many_accounts_from_one_address_is_stopped(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    for n in range(LOGIN_PER_ADDRESS.attempts):
        await _fail(accounts, hasher, clock, f"user{n}@x.dev", "10.0.0.1")
    with pytest.raises(TooManyAttempts):
        await sign_in(accounts, hasher, clock, "other@x.dev", PW, "10.0.0.1")
    # Someone else, elsewhere, is not affected.
    await _fail(accounts, hasher, clock, "other@x.dev", "10.0.0.2")


async def test_unknown_emails_and_malformed_ones_count_too(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    for n in range(LOGIN_PER_ADDRESS.attempts):
        await _fail(accounts, hasher, clock, f"not an email {n}", "10.0.0.1")
    with pytest.raises(TooManyAttempts):
        await sign_in(accounts, hasher, clock, "nobody@x.dev", PW, "10.0.0.1")


async def test_sign_ups_from_one_address_are_limited(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    for n in range(SIGNUP_PER_ADDRESS.attempts):
        await sign_up(accounts, hasher, clock, f"u{n}@x.dev", PW, f"Team {n}", "10.0.0.1")
    with pytest.raises(TooManyAttempts):
        await sign_up(accounts, hasher, clock, "late@x.dev", PW, "Late", "10.0.0.1")
    clock.advance(seconds=SIGNUP_PER_ADDRESS.window.total_seconds())
    assert await sign_up(accounts, hasher, clock, "late@x.dev", PW, "Late", "10.0.0.1")


async def test_attempts_are_stored_as_hashes_and_purged(ctx: Ctx) -> None:
    accounts, hasher, clock = ctx
    await _fail(accounts, hasher, clock, "p@x.dev", "10.0.0.1")
    keys = [key for key, _ in accounts.attempts.values()]
    assert keys
    assert all("p@x.dev" not in k and "10.0.0.1" not in k for k in keys)
    clock.advance(days=2)
    assert await accounts.purge_attempts(clock.now() - ATTEMPTS_KEPT) == 2
