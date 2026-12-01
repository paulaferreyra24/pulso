from datetime import timedelta

import pytest

from pulso.application.accounts import (
    SESSION_TTL,
    EmailTaken,
    InvalidCredentials,
    NotAuthenticated,
    SlugTaken,
    authenticate,
    hash_token,
    sign_in,
    sign_out,
    sign_up,
    update_workspace,
)
from pulso.domain.account import InvalidAccount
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
