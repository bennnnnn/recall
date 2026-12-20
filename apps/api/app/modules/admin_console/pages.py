"""The admin's pages: plain HTML, every value escaped, no script."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from html import escape

from app.modules.admin_console.dead_letters import DeadLetter
from app.modules.admin_console.links import Link
from app.modules.admin_console.queries import (
    Account,
    AccountUsage,
    DayRow,
    PlanCount,
    ProAccount,
    Spender,
)
from app.modules.sharing.service import ShareRow

_STYLE = """
body{font:14px/1.45 -apple-system,system-ui,sans-serif;margin:24px auto;max-width:1040px;
color:#1d1d1f;padding:0 16px}
nav a{margin-right:16px}h1{font-size:20px}h2{font-size:16px;margin-top:28px}
table{border-collapse:collapse;margin:8px 0}td,th{padding:4px 10px;border-bottom:1px solid #e5e5ea;
text-align:left}th{font-weight:600}td.n{text-align:right;font-variant-numeric:tabular-nums}
.note{color:#6e6e73}.warn{color:#b3261e}form{margin:8px 0}input[type=text]{width:420px}
"""


def money(value: Decimal) -> str:
    return f"${value:,.4f}"


def when(value: datetime | None) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if value else "—"


def _cell(value: object, *, number: bool = False) -> str:
    css = ' class="n"' if number else ""
    return f"<td{css}>{escape(str(value))}</td>"


def _table(headers: Sequence[str], rows: Iterable[str], empty: str) -> str:
    body = "".join(rows)
    if not body:
        return f'<p class="note">{escape(empty)}</p>'
    head = "".join(f"<th>{escape(header)}</th>" for header in headers)
    return f"<table><tr>{head}</tr>{body}</table>"


def _account_link(user_id: object, label: str) -> str:
    return f'<a href="/account?q={escape(str(user_id))}">{escape(label)}</a>'


def layout(title: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(title)} · Raylem admin</title><style>{_STYLE}</style></head><body>"
        '<nav><a href="/">Overview</a><a href="/account">Accounts</a>'
        '<a href="/link">Shared links</a></nav>'
        f"<h1>{escape(title)}</h1>{body}</body></html>"
    )


def _days_table(days: Sequence[DayRow]) -> str:
    rows = (
        "<tr>"
        + _cell(day.day.isoformat())
        + _cell(day.signups, number=True)
        + _cell(day.active_users, number=True)
        + _cell(day.messages, number=True)
        + _cell(money(day.cost_usd), number=True)
        + "</tr>"
        for day in days
    )
    headers = ("Day (UTC)", "Sign-ups", "Active users", "Messages sent", "Chat cost")
    return _table(headers, rows, "No days.")


def _spenders_table(spenders: Sequence[Spender]) -> str:
    rows = (
        "<tr><td>"
        + _account_link(spender.user_id, spender.email)
        + "</td>"
        + _cell(money(spender.cost_usd), number=True)
        + _cell(f"{spender.weighted_tokens:,}", number=True)
        + "</tr>"
        for spender in spenders
    )
    return _table(("Account", "Chat cost", "Weighted tokens"), rows, "No spend.")


def _plans_section(plans: Sequence[PlanCount], pros: Sequence[ProAccount]) -> str:
    counts = _table(
        ("Plan", "Trial", "Accounts"),
        (
            "<tr>"
            + _cell(plan.plan)
            + _cell("yes" if plan.trial else "no")
            + _cell(plan.accounts, number=True)
            + "</tr>"
            for plan in plans
        ),
        "No accounts.",
    )
    listed = _table(
        ("Pro account", "Trial", "Period started"),
        (
            "<tr><td>"
            + _account_link(pro.user_id, pro.email)
            + "</td>"
            + _cell("yes" if pro.trial else "no")
            + _cell(when(pro.period_started_at))
            + "</tr>"
            for pro in pros
        ),
        "No Pro accounts.",
    )
    return counts + listed


def _replay_state(letter: DeadLetter) -> str:
    if letter.replays_by_itself:
        return "replays hourly"
    if letter.discarded:
        return "refused for good: replay by hand"
    return "replay by hand"


def _dead_letters_section(dead_letters: Sequence[DeadLetter] | str) -> str:
    if isinstance(dead_letters, str):
        return f'<p class="note">{escape(dead_letters)}</p>'
    rows = (
        "<tr>"
        + _cell(letter.failed_at)
        + _cell(letter.job_type)
        + _cell(letter.error)
        + _cell(_replay_state(letter))
        + _cell(letter.replays or "0", number=True)
        + "</tr>"
        for letter in dead_letters
    )
    headers = ("Failed at", "Job", "Error", "State", "Replays")
    return _table(headers, rows, "No failed jobs.")


def overview_page(
    days: Sequence[DayRow],
    today_spenders: Sequence[Spender],
    window_spenders: Sequence[Spender],
    plans: Sequence[PlanCount],
    pros: Sequence[ProAccount],
    dead_letters: Sequence[DeadLetter] | str,
) -> str:
    body = (
        '<p class="note">Chat cost is <code>usage_daily.est_cost_usd</code>: what each chat '
        "turn spent before its reply saved, at what the providers charged (the reply, the "
        "turn's read and side readers, and a search, photo lookup or scan read it waited "
        "for). Follow-up questions, answer photos, pictures beside a reply, voice and "
        "background jobs are on the Redis spend counter only. Days before the cost change "
        "deployed (#3146) hold only the replies, at catalog prices. Every figure counts the "
        "rows there are now: a deleted chat or account leaves its past days.</p>"
        f"<h2>Last {len(days)} days</h2>{_days_table(days)}"
        f"<h2>Top spenders today</h2>{_spenders_table(today_spenders)}"
        f"<h2>Top spenders, last {len(days)} days</h2>{_spenders_table(window_spenders)}"
        "<h2>Plans, as the database holds them</h2>"
        f"{_plans_section(plans, pros)}"
        f"<h2>Failed background jobs</h2>{_dead_letters_section(dead_letters)}"
    )
    return layout("Overview", body)


def _lookup_form(action: str, name: str, value: str, label: str) -> str:
    return (
        f'<form method="get" action="{action}"><label>{escape(label)} '
        f'<input type="text" name="{name}" value="{escape(value)}" autofocus></label> '
        '<button type="submit">Look up</button></form>'
    )


def _links_table(links: Sequence[ShareRow]) -> str:
    rows = (
        "<tr><td>"
        + f'<a href="/link?id={escape(link.id)}">{escape(link.id)}</a></td>'
        + _cell(link.title or "(untitled)")
        + _cell(when(link.created_at))
        + "</tr>"
        for link in links
    )
    return _table(("Shared link", "Title", "Made"), rows, "No shared links.")


def account_page(
    query: str,
    account: Account | None,
    usage: AccountUsage | None,
    links: Sequence[ShareRow],
) -> str:
    body = _lookup_form("/account", "q", query, "Email or account id")
    # Only spaces is no lookup, as an empty one: the plain page (``app.py`` reads none).
    if query.strip() and account is None:
        body += '<p class="warn">No account has that email or id.</p>'
    if account is not None and account.same_email:
        others = ", ".join(_account_link(user_id, email) for user_id, email in account.same_email)
        body += (
            '<p class="warn">Other accounts have this email in other capitals: '
            f"{others}. This is the one written as asked, else the oldest.</p>"
        )
    if account is not None and usage is not None:
        facts = (
            ("Account id", str(account.user_id)),
            ("Email", account.email),
            ("Plan", account.plan + (" (trial)" if account.trial else "")),
            ("Plan period started", when(account.period_started_at)),
            ("Created", when(account.created_at)),
            ("Last message sent", when(usage.last_message_at)),
            ("Messages sent today (UTC)", f"{usage.messages_today:,}"),
            ("Chat cost today", money(usage.cost_today_usd)),
            ("Weighted tokens today", f"{usage.weighted_tokens_today:,}"),
            ("Chat cost this month", money(usage.cost_this_month_usd)),
        )
        rows = "".join(f"<tr><th>{escape(k)}</th>{_cell(v)}</tr>" for k, v in facts)
        body += f"<table>{rows}</table><h2>Shared links</h2>{_links_table(links)}"
    return layout("Accounts", body)


def link_page(reported: str, share_id: str | None, link: Link | None, *, csrf: str | None) -> str:
    """A link someone reported; ``share_id`` the id read from it (None: it holds none).
    ``csrf`` None: no write URL, so no delete."""
    body = _lookup_form("/link", "id", reported, "Shared link or its id")
    if reported.strip() and share_id is None:
        body += '<p class="warn">That holds no shared link id: paste the link or its id.</p>'
    elif reported.strip() and link is None:
        body += '<p class="warn">No shared link has that id.</p>'
    if link is None:
        return layout("Shared links", body)
    facts = (
        ("Link id", link.share_id),
        ("Title", link.title or "(untitled)"),
        ("Made", when(link.created_at)),
    )
    rows = "".join(f"<tr><th>{escape(k)}</th>{_cell(v)}</tr>" for k, v in facts)
    owner = _account_link(link.user_id, link.email)
    body += f"<table>{rows}<tr><th>Shared by</th><td>{owner}</td></tr></table>"
    if csrf is None:
        body += '<p class="note">Set ADMIN_WRITE_DATABASE_URL to delete a link.</p>'
    else:
        body += (
            '<form method="post" action="/link/delete">'
            f'<input type="hidden" name="share_id" value="{escape(link.share_id)}">'
            f'<input type="hidden" name="csrf" value="{escape(csrf)}">'
            '<label><input type="checkbox" name="confirm" value="yes" required> '
            "Delete this link for everyone. Its page and copy go, as when its sharer deletes "
            'it, and it cannot be undone.</label><br><button type="submit">Delete link</button>'
            "</form>"
        )
    return layout("Shared links", body)


def deleted_page(share_id: str, deleted: bool) -> str:
    said = "Deleted." if deleted else "It was already gone."
    return layout("Shared links", f"<p>{escape(share_id)}: {escape(said)}</p>")


def refused_page(reason: str) -> str:
    return layout("Refused", f'<p class="warn">{escape(reason)}</p>')
