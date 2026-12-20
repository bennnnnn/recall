"""Every query the local admin runs, the cost queries docs/PRODUCTION.md points to included,
but two of other modules': a link's own read and delete (``links``) and the account page's
shared links, sharing's ``repository.list_for_user`` (``test_grants.py`` holds its columns to
the grant).

Days are UTC, as ``usage_daily.date`` is. Each query reads only the columns the read-only
role is granted (docs/PRODUCTION.md, "Local admin"): of ``messages`` the author, role and
time, never the text. ``usage_daily.input_tokens``/``output_tokens`` are quota-weighted;
``est_cost_usd`` is the turn's dollars, independent of that weight.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# The overview's window, today included.
WINDOW_DAYS = 14
TOP_SPENDERS = 10
# Pro accounts listed on the overview; the counts above it cover every one.
PRO_LISTED = 200

SIGNUPS_BY_DAY = text(
    """
    SELECT (created_at AT TIME ZONE 'UTC')::date AS day, count(*) AS signups
    FROM users
    WHERE created_at >= :since
    GROUP BY day
    """
)

# Messages the users sent (not replies), and how many accounts sent one.
ACTIVITY_BY_DAY = text(
    """
    SELECT (created_at AT TIME ZONE 'UTC')::date AS day,
           count(*) AS messages,
           count(DISTINCT user_id) AS active_users
    FROM messages
    WHERE role = 'user' AND created_at >= :since
    GROUP BY day
    """
)

# Daily platform spend.
SPEND_BY_DAY = text(
    """
    SELECT date, SUM(est_cost_usd) AS est_cost_usd
    FROM usage_daily
    WHERE date >= :since
    GROUP BY date
    ORDER BY date
    """
)

# Top spenders over a span of days (one day: ``since`` = ``until``).
TOP_SPENDERS_BETWEEN = text(
    """
    SELECT usage_daily.user_id, users.email,
           SUM(usage_daily.est_cost_usd) AS est_cost_usd,
           SUM(usage_daily.input_tokens + usage_daily.output_tokens) AS weighted_tokens
    FROM usage_daily
    JOIN users ON users.id = usage_daily.user_id
    WHERE usage_daily.date BETWEEN :since AND :until
    GROUP BY usage_daily.user_id, users.email
    HAVING SUM(usage_daily.est_cost_usd) > 0
    ORDER BY est_cost_usd DESC, usage_daily.user_id
    LIMIT :limit
    """
)

# Spend for one user from a day on (the current UTC month: its first day).
USER_SPEND_SINCE = text(
    """
    SELECT SUM(est_cost_usd) AS est_cost_usd,
           SUM(input_tokens + output_tokens) AS weighted_tokens
    FROM usage_daily
    WHERE user_id = :user_id AND date >= :since
    """
)

PLAN_COUNTS = text(
    """
    SELECT plan, plan_trial, count(*) AS accounts
    FROM users
    GROUP BY plan, plan_trial
    ORDER BY plan, plan_trial
    """
)

PRO_ACCOUNTS = text(
    """
    SELECT id, email, plan_trial, plan_period_started_at
    FROM users
    WHERE plan = 'pro'
    ORDER BY plan_period_started_at DESC NULLS LAST, id
    LIMIT :limit
    """
)

ACCOUNT_BY_ID = text(
    """
    SELECT id, email, plan, plan_trial, plan_period_started_at, created_at
    FROM users WHERE id = :user_id
    """
)
# Emails are unique only as written: "Bini@x.com" from Google and "bini@x.com" from Apple
# are two accounts. The one written as asked comes first, then the oldest; two rows say the
# page is showing one of several.
ACCOUNT_BY_EMAIL = text(
    """
    SELECT id, email, plan, plan_trial, plan_period_started_at, created_at
    FROM users WHERE lower(email) = lower(:email)
    ORDER BY (email = :email) DESC, created_at, id
    LIMIT 6
    """
)

# One account's messages are read through ``ix_messages_user_id``. Its time is written as
# ``created_at + interval '0'``, which no index holds: on ``created_at`` alone the planner may
# walk ``ix_messages_sent_created`` back through everyone's messages until it reaches this
# account's last one, which for an account quiet for months reads most of the index (review
# of #3148).
USER_LAST_MESSAGE = text(
    """
    SELECT max(created_at + interval '0') FROM messages
    WHERE user_id = :user_id AND role = 'user'
    """
)
USER_MESSAGES_SINCE = text(
    """
    SELECT count(*) FROM messages
    WHERE user_id = :user_id AND role = 'user' AND created_at + interval '0' >= :since
    """
)


@dataclass(frozen=True)
class DayRow:
    day: date
    signups: int
    active_users: int
    messages: int
    cost_usd: Decimal


@dataclass(frozen=True)
class Spender:
    user_id: UUID
    email: str
    cost_usd: Decimal
    weighted_tokens: int


@dataclass(frozen=True)
class PlanCount:
    plan: str
    trial: bool
    accounts: int


@dataclass(frozen=True)
class ProAccount:
    user_id: UUID
    email: str
    trial: bool
    period_started_at: datetime | None


@dataclass(frozen=True)
class Account:
    user_id: UUID
    email: str
    plan: str
    trial: bool
    period_started_at: datetime | None
    created_at: datetime
    # The other accounts with this email in other capitals (id, email as written), up to
    # five: this one is the one written as asked, else the oldest.
    same_email: tuple[tuple[UUID, str], ...] = ()


@dataclass(frozen=True)
class AccountUsage:
    last_message_at: datetime | None
    messages_today: int
    cost_today_usd: Decimal
    weighted_tokens_today: int
    cost_this_month_usd: Decimal


def day_start(day: date) -> datetime:
    """The UTC instant ``day`` begins."""
    return datetime.combine(day, time.min, tzinfo=UTC)


def window_start(today: date) -> date:
    return today - timedelta(days=WINDOW_DAYS - 1)


async def days(session: AsyncSession, today: date) -> list[DayRow]:
    """The window's days, newest first, each with its sign-ups, activity and spend."""
    since = window_start(today)
    signups = {
        row.day: int(row.signups)
        for row in await session.execute(SIGNUPS_BY_DAY, {"since": day_start(since)})
    }
    activity = {
        row.day: (int(row.active_users), int(row.messages))
        for row in await session.execute(ACTIVITY_BY_DAY, {"since": day_start(since)})
    }
    spend = {
        row.date: Decimal(row.est_cost_usd or 0)
        for row in await session.execute(SPEND_BY_DAY, {"since": since})
    }
    out: list[DayRow] = []
    for offset in range(WINDOW_DAYS):
        day = today - timedelta(days=offset)
        active, messages = activity.get(day, (0, 0))
        out.append(DayRow(day, signups.get(day, 0), active, messages, spend.get(day, Decimal(0))))
    return out


async def top_spenders(
    session: AsyncSession, since: date, until: date, limit: int = TOP_SPENDERS
) -> list[Spender]:
    result = await session.execute(
        TOP_SPENDERS_BETWEEN, {"since": since, "until": until, "limit": limit}
    )
    return [
        Spender(row.user_id, row.email, Decimal(row.est_cost_usd), int(row.weighted_tokens or 0))
        for row in result
    ]


async def plan_counts(session: AsyncSession) -> list[PlanCount]:
    result = await session.execute(PLAN_COUNTS)
    return [PlanCount(row.plan, bool(row.plan_trial), int(row.accounts)) for row in result]


async def pro_accounts(session: AsyncSession, limit: int = PRO_LISTED) -> list[ProAccount]:
    result = await session.execute(PRO_ACCOUNTS, {"limit": limit})
    return [
        ProAccount(row.id, row.email, bool(row.plan_trial), row.plan_period_started_at)
        for row in result
    ]


# What a mail client wraps an address in when it is copied: quotes, brackets, a space.
_ADDRESS_WRAP = "\"'\u201c\u201d\u2018\u2019<>() \t\r\n\u00a0"


def lookup_address(query: str) -> str:
    """The address in what was pasted: as a mail client copies it (``Bini <bini@x.com>``,
    ``<bini@x.com>``, ``mailto:bini@x.com``, quoted) or bare."""
    text_ = query.strip()
    if "<" in text_ and ">" in text_.split("<", 1)[1]:
        text_ = text_.split("<", 1)[1].split(">", 1)[0]
    text_ = text_.strip(_ADDRESS_WRAP)
    if text_.lower().startswith("mailto:"):
        # A mailto link's ``?subject=…``; a bare address may hold a ``?`` of its own.
        text_ = text_[len("mailto:") :].split("?", 1)[0].strip(_ADDRESS_WRAP)
    return text_


async def find_account(session: AsyncSession, query: str) -> Account | None:
    """The account a lookup names: its id, or its email in any case (the one written as
    asked first, ``same_email`` the accounts another case names), however it was pasted
    (``lookup_address``)."""
    query = query.strip()
    try:
        user_id = UUID(query)
    except ValueError:
        result = await session.execute(ACCOUNT_BY_EMAIL, {"email": lookup_address(query)})
    else:
        result = await session.execute(ACCOUNT_BY_ID, {"user_id": user_id})
    rows = result.all()
    if not rows:
        return None
    row = rows[0]
    return Account(
        row.id,
        row.email,
        row.plan,
        bool(row.plan_trial),
        row.plan_period_started_at,
        row.created_at,
        same_email=tuple((other.id, other.email) for other in rows[1:]),
    )


async def account_usage(session: AsyncSession, user_id: UUID, today: date) -> AccountUsage:
    last = (await session.execute(USER_LAST_MESSAGE, {"user_id": user_id})).scalar_one()
    sent = (
        await session.execute(USER_MESSAGES_SINCE, {"user_id": user_id, "since": day_start(today)})
    ).scalar_one()
    spent_today = (
        await session.execute(USER_SPEND_SINCE, {"user_id": user_id, "since": today})
    ).one()
    # ``since`` = today holds today alone: no row is dated after it.
    spent_month = (
        await session.execute(USER_SPEND_SINCE, {"user_id": user_id, "since": today.replace(day=1)})
    ).one()
    return AccountUsage(
        last_message_at=last,
        messages_today=int(sent),
        cost_today_usd=Decimal(spent_today.est_cost_usd or 0),
        weighted_tokens_today=int(spent_today.weighted_tokens or 0),
        cost_this_month_usd=Decimal(spent_month.est_cost_usd or 0),
    )
