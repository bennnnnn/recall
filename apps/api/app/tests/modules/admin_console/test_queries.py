"""The admin's queries, on the test database."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import engine
from app.models.orm import Message, UsageDaily, User
from app.modules.admin_console import queries
from app.modules.admin_console.database import asyncpg_url, read_session_of

from .seed import TODAY, at, seed


async def test_days_count_sign_ups_senders_messages_and_cost_by_utc_day(
    db_session: AsyncSession,
) -> None:
    await seed(db_session)

    days = await queries.days(db_session, TODAY)

    assert len(days) == queries.WINDOW_DAYS
    assert days[0].day == TODAY and days[-1].day == TODAY - timedelta(days=13)
    today, yesterday = days[0], days[1]
    # Two messages sent today; the reply between them is not one.
    assert (today.signups, today.active_users, today.messages) == (1, 1, 2)
    assert today.cost_usd == Decimal("0.5")
    assert (yesterday.signups, yesterday.active_users, yesterday.messages) == (1, 2, 2)
    assert yesterday.cost_usd == Decimal("0.375")
    last_month = next(day for day in days if day.day == TODAY.replace(day=1) - timedelta(days=1))
    assert last_month.cost_usd == Decimal("2")
    assert sum(day.messages for day in days) == 4


async def test_days_are_utc_days_whatever_the_sessions_zone(db_session: AsyncSession) -> None:
    """Review of #3148: every seeded row sat far from midnight UTC in a UTC session, so
    dropping ``AT TIME ZONE 'UTC'`` passed. In Los Angeles' zone the Pro sign-up (01:00 UTC)
    and a message sent at 02:00 UTC are yesterday's there, and still today's here."""
    await db_session.execute(text("SET LOCAL TIME ZONE 'America/Los_Angeles'"))
    seeded = await seed(db_session)
    chat_id = (
        await db_session.execute(
            text("SELECT chat_id FROM messages WHERE user_id = :user LIMIT 1"),
            {"user": seeded.pro_id},
        )
    ).scalar_one()
    db_session.add(
        Message(
            chat_id=chat_id,
            user_id=seeded.pro_id,
            role="user",
            content="x",
            created_at=at(TODAY, 2),
        )
    )
    await db_session.flush()

    today, yesterday = (await queries.days(db_session, TODAY))[:2]

    assert (today.signups, today.messages) == (1, 3)
    assert (yesterday.signups, yesterday.messages) == (1, 2)


async def test_top_spenders_sum_their_days_most_first(db_session: AsyncSession) -> None:
    seeded = await seed(db_session)
    # A day the Free account chatted for nothing: no spender.
    db_session.add(UsageDaily(user_id=seeded.free_id, date=TODAY, est_cost_usd=Decimal(0)))
    # The window's first day counts, the day before it does not (review of #3148).
    first, before = queries.window_start(TODAY), queries.window_start(TODAY) - timedelta(days=1)
    db_session.add(UsageDaily(user_id=seeded.free_id, date=first, est_cost_usd=Decimal("0.5")))
    db_session.add(UsageDaily(user_id=seeded.free_id, date=before, est_cost_usd=Decimal("9")))
    await db_session.flush()

    today = await queries.top_spenders(db_session, TODAY, TODAY)
    window = await queries.top_spenders(db_session, queries.window_start(TODAY), TODAY)

    assert [(s.user_id, s.cost_usd, s.weighted_tokens) for s in today] == [
        (seeded.pro_id, Decimal("0.5"), 500)
    ]
    assert [(s.user_id, s.cost_usd, s.weighted_tokens) for s in window] == [
        (seeded.pro_id, Decimal("2.75"), 602),
        (seeded.free_id, Decimal("0.625"), 100),
    ]
    assert first == TODAY - timedelta(days=queries.WINDOW_DAYS - 1)
    assert window[0].email == seeded.pro_email
    assert await queries.top_spenders(db_session, TODAY, TODAY, limit=0) == []


async def test_plans_count_pro_trials_and_list_pro_accounts(db_session: AsyncSession) -> None:
    before = {(p.plan, p.trial): p.accounts for p in await queries.plan_counts(db_session)}
    seeded = await seed(db_session)

    after = {(p.plan, p.trial): p.accounts for p in await queries.plan_counts(db_session)}
    pros = await queries.pro_accounts(db_session)

    assert after[("pro", True)] == before.get(("pro", True), 0) + 1
    assert after[("free", False)] == before.get(("free", False), 0) + 1
    assert pros[0].user_id == seeded.pro_id and pros[0].trial
    assert seeded.free_id not in {pro.user_id for pro in pros}


async def test_an_account_is_found_by_id_or_by_email_in_any_case(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)

    by_id = await queries.find_account(db_session, f" {seeded.pro_id} ")
    by_email = await queries.find_account(db_session, seeded.pro_email.upper())

    assert by_id is not None and by_email is not None
    assert by_id == by_email
    assert (by_id.user_id, by_id.plan, by_id.trial) == (seeded.pro_id, "pro", True)
    assert by_id.created_at == at(TODAY, 1)
    assert await queries.find_account(db_session, "nobody-admin@example.com") is None


@pytest.mark.parametrize(
    "pasted",
    [
        "Bini <bini@x.com>",
        "<bini@x.com>",
        "mailto:bini@x.com",
        "MAILTO:bini@x.com?subject=Help",
        '"bini@x.com"',
        "“bini@x.com”",
        " bini@x.com\u00a0",
        '"Bini B" <mailto:bini@x.com>',
        "bini@x.com",
        # Copied with the end of a support email's sentence (review of #3157).
        "bini@x.com.",
        "bini@x.com,",
        "bini@x.com;",
        "(bini@x.com):",
        "<bini@x.com>.",
        # Review of #3159: wrappers and sentence ends outside ASCII.
        "«bini@x.com»",
        "« bini@x.com »",
        "‹bini@x.com›",
        "「bini@x.com」。",
        "bini@x.com…",
        "（bini@x.com）",
        "bini@x.com！",
        # Review of #3169: the Hindi and Ethiopic full stops, and a low opening quote.
        "bini@x.com।",
        "bini@x.com።",
        "„bini@x.com“",
        "‚bini@x.com‘",
        "„bini@x.com“.",
    ],
)
def test_a_pasted_address_is_read_as_a_mail_client_copies_it(pasted: str) -> None:
    """Review of #3148: a reporter's address pasted as a mail client copies it found no
    account, though it existed."""
    assert queries.lookup_address(pasted) == "bini@x.com"


def test_a_bare_address_keeps_a_question_mark_of_its_own() -> None:
    assert queries.lookup_address("what?@x.com") == "what?@x.com"


@pytest.mark.parametrize(
    ("pasted", "address"),
    [
        ("+tag@x.com", "+tag@x.com"),
        ("<+support@example.com>", "+support@example.com"),
        ("mailto:+support@example.com", "+support@example.com"),
        ("~x@x.com", "~x@x.com"),
        ("#x@x.com", "#x@x.com"),
        ("user@[1.2.3.4]", "user@[1.2.3.4]"),
        ("user@[1.2.3.4].", "user@[1.2.3.4]"),
        ("bini@x.com.", "bini@x.com"),
    ],
)
def test_a_pasted_address_keeps_the_marks_an_address_may_hold(pasted: str, address: str) -> None:
    """Review of #3159: the link page's trimming took a leading ``+``, ``~`` or ``#`` and a
    domain literal's ``]`` off an address, which then named no account or another one."""
    assert queries.lookup_address(pasted) == address


async def test_an_account_is_found_by_an_address_pasted_with_its_name(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)
    found = await queries.find_account(db_session, f"Pro Person <mailto:{seeded.pro_email}>")
    assert found is not None and found.user_id == seeded.pro_id


async def test_an_email_two_accounts_share_in_other_capitals_says_so(
    db_session: AsyncSession,
) -> None:
    """Review of #3148: emails are unique only as written, and the lookup took whichever row
    came first, silently. The one written as asked comes first, and the page is told."""
    seeded = await seed(db_session)
    other = User(email=seeded.pro_email.lower(), created_at=at(TODAY - timedelta(days=30)))
    db_session.add(other)
    await db_session.flush()

    as_written = await queries.find_account(db_session, seeded.pro_email)
    lower = await queries.find_account(db_session, seeded.pro_email.lower())
    upper = await queries.find_account(db_session, seeded.pro_email.upper())

    assert as_written is not None and as_written.user_id == seeded.pro_id
    assert lower is not None and lower.user_id == other.id
    # Neither written as asked: the oldest.
    assert upper is not None and upper.user_id == other.id
    assert as_written.same_email and lower.same_email
    alone = await queries.find_account(db_session, str(seeded.pro_id))
    assert alone is not None and not alone.same_email


async def test_account_usage_reads_today_and_this_month(db_session: AsyncSession) -> None:
    seeded = await seed(db_session)

    usage = await queries.account_usage(db_session, seeded.pro_id, TODAY)

    assert usage.last_message_at == at(TODAY, 10)
    assert usage.messages_today == 2
    assert (usage.cost_today_usd, usage.weighted_tokens_today) == (Decimal("0.5"), 500)
    # March's two days, not February's last.
    assert usage.cost_this_month_usd == Decimal("0.75")


async def test_an_account_with_no_activity_reads_as_none_and_zero(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)

    usage = await queries.account_usage(db_session, seeded.free_id, TODAY + timedelta(days=40))

    assert usage.messages_today == 0
    assert usage.cost_today_usd == usage.cost_this_month_usd == Decimal(0)


def test_a_console_url_gets_the_asyncpg_driver() -> None:
    assert asyncpg_url("postgresql://u:p@h/db?sslmode=require") == (
        "postgresql+asyncpg://u:p@h/db?sslmode=require"
    )
    assert asyncpg_url("postgres://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"
    assert asyncpg_url("postgresql+asyncpg://u@h/db") == "postgresql+asyncpg://u@h/db"


async def test_a_read_session_refuses_to_write() -> None:
    await engine.dispose(close=False)
    try:
        async with read_session_of(engine)() as session:
            with pytest.raises(DBAPIError, match="read-only transaction"):
                await session.execute(text("UPDATE users SET plan = plan WHERE false"))
    finally:
        await engine.dispose(close=False)
