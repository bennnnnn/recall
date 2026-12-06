"""A money turn from message to card: read, look up today's average, work, write.

``prepare_money_turn`` runs while the prompt is built. It reads the request (or the
change a follow-up makes to the chat's last one, ``follow_up``, or an amount and a rate
for what the user's line before says they are buying, ``purchase``) once, off the event
loop (``reading``), and starts the
average-rate lookup at once. The lookup is awaited before the prompt only when the
numbers need it (the user gave no rate, or asked what rates are); otherwise it runs while
the reply streams, and ``finish_money_reply`` collects it to write the note and the
card's marker. A lookup that is late or finds nothing leaves both out; the turn never
waits on it past a few seconds.

A kind of product priced apart (a used car) also starts the product's own lookup, which
stands in, said as such, when the kind's finds nothing in time: the first live used-car
ask (2026-10-25) found no used-car average and got no numbers, where main had worked it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from redis.asyncio import Redis

from app.core.background_tasks import create_background_task
from app.core.config import Settings
from app.core.readings import read_aside
from app.gateways.mcp.base import TavilyBudget
from app.models.orm import User
from app.modules.money.agreement import card_figures
from app.modules.money.block import money_block, standing_block
from app.modules.money.currencies import country_for, currency_for
from app.modules.money.fence import calculator_fence, card_values
from app.modules.money.follow_up import switches_product
from app.modules.money.model_read import read_money_chat
from app.modules.money.note import market_note, reading_note, said_before
from app.modules.money.rates import MarketRate, current_average
from app.modules.money.read import MoneyRequest
from app.modules.money.read_check import Chat, checked_request
from app.modules.money.reading import earlier_parts, request_of, standing_of
from app.modules.money.solve import Worked, missing, rate_name, work
from app.modules.money.standing import COMMON_TERMS, about_the_loan, figures
from app.modules.money.worked_problem import lays_out_working
from app.modules.web_search import side_search_budget

logger = logging.getLogger(__name__)

# Waited before the prompt only when the numbers need the average.
_PROMPT_WAIT_SECONDS = 5.0
# Waited after the reply streamed; the lookup started with the turn, so it is usually done.
_FINISH_WAIT_SECONDS = 3.0
# A stand-in that finished while the kind's lookup ran out its time is still taken.
_LAST_LOOK_SECONDS = 0.05


@dataclass
class MoneyTurn:
    """What a money turn carries from its prompt to its finalize."""

    request: MoneyRequest
    worked: Worked | None
    # Read before the last user message: numbers to copy, and what the app adds.
    block: str
    average: MarketRate | None
    lookup: asyncio.Task[MarketRate | None] | None
    # The product's own average, started beside a variant's (``Variant.stand_in``).
    stand_in: asyncio.Task[MarketRate | None] | None = None
    # A turn about the chat's earlier loan (``standing``): its figures for the model, never
    # a card, a note or a money turn's routing.
    standing: bool = False
    # One part of a multi-part reply: the reply's other answers are never replaced.
    multi: bool = False


async def prepare_money_turn(
    text: str,
    settings: Settings,
    redis: Redis | None,
    *,
    user: User | None,
    location: str | None,
    earlier: Sequence[str | Sequence[str]] = (),
    last_reply: str = "",
    search_budget: TavilyBudget | None = None,
) -> MoneyTurn | None:
    """The money turn ``text`` asks for, or None when it is not one.

    ``earlier`` is the user's lines before it, oldest first, each as its turn's parts:
    "what if 3 years instead" is the last request there with its term changed.
    ``last_reply`` is the reply before it, whose card shows the rate a follow-up is told
    about when its own rate differs.
    """
    if not settings.money_enabled:
        return None
    request = await _read(request_of, settings, text, earlier_parts(earlier))
    if request is None:
        return None
    return await _prepared(
        request,
        text,
        settings,
        redis,
        user=user,
        location=location,
        last_reply=last_reply,
        search_budget=search_budget,
    )


async def prepare_read_turn(
    text: str,
    settings: Settings,
    redis: Redis | None,
    *,
    user: User | None,
    location: str | None,
    conversation: Sequence[tuple[str, str]],
    search_budget: TavilyBudget | None = None,
) -> MoneyTurn | None:
    """The money turn the chat's request makes, read by a model (``model_read``) and held
    to the chat's words (``read_check``): for a turn the read calls money that no word rule
    read. ``conversation`` is the chat before ``text``, oldest first, as (role, text)."""
    if not (settings.money_enabled and settings.money_read_enabled):
        return None
    chat = list(conversation)
    reading = await read_money_chat(settings, chat, text)
    if reading is None:
        return None
    lines = Chat(
        user_lines=[line for role, line in chat if role == "user"] + [text],
        # A reply's proposal is the last reply's: an older one was another request's.
        replies=[line for role, line in chat if role == "assistant"][-1:],
    )
    request = checked_request(reading, lines)
    if request is None:
        return None
    last_reply = next((line for role, line in reversed(chat) if role == "assistant"), "")
    return await _prepared(
        request,
        text,
        settings,
        redis,
        user=user,
        location=location,
        last_reply=last_reply,
        search_budget=search_budget,
    )


async def _prepared(
    request: MoneyRequest,
    text: str,
    settings: Settings,
    redis: Redis | None,
    *,
    user: User | None,
    location: str | None,
    last_reply: str,
    search_budget: TavilyBudget | None = None,
) -> MoneyTurn:
    """The turn for ``request``: today's average started, the numbers worked, the block."""
    # The card and the prompt use one currency: the one named, else the user's place's.
    request = replace(request, currency=currency_for(request.currency, location))
    product = request.product
    # A follow-up's average is read again for its own kind and term.
    term = request.values.get("years", request.values.get("months"))
    if term is None:
        term = product.defaults.get("years", product.defaults.get("months"))
    lookup = stand_in = None
    country = country_for(request.currency, location)
    # A request missing more than its rate works nothing: no search is spent on it.
    workable = request.rates_only or set(missing(request)) <= {rate_name(product)}
    # The lookups search beside the turn's own search, never in its place: on a plan whose
    # message covers one search, the kind's lookup and its stand-in ran on that one search,
    # so one of them never searched and the reply's search was refused (audit, 2026-11-25).
    budget = side_search_budget(search_budget)
    if workable and product.rate_lookup(request.variant) is not None:
        lookup = create_background_task(
            current_average(
                product,
                term,
                country,
                settings,
                redis,
                user=user,
                variant=request.variant,
                budget=budget,
            ),
            name="money_average",
        )
    if workable and product.variant(request.variant) is not None and product.lookup is not None:
        stand_in = create_background_task(
            current_average(product, term, country, settings, redis, user=user, budget=budget),
            name="money_average_stand_in",
        )
    average = None
    needs_rate = request.rates_only or rate_name(product) not in request.values
    if lookup is not None and needs_rate:
        average = await _average(request, lookup, stand_in, _PROMPT_WAIT_SECONDS)
    worked = None if request.rates_only else work(request, average.value if average else None)
    # The other option of a comparison, worked at the same average.
    versus = None
    if worked is not None and request.versus is not None:
        versus = work(request.versus, average.value if average else None)
    shown = card_values(last_reply).get(rate_name(product)) if request.changed else None
    lesson = lays_out_working(text, request, worked)
    block = money_block(
        request, worked, average, shown_rate=shown, worked_problem=lesson, versus=versus
    )
    return MoneyTurn(request, worked, block, average, lookup, stand_in)


async def prepare_standing_turn(
    text: str,
    settings: Settings,
    redis: Redis | None,
    *,
    user: User | None,
    location: str | None,
    earlier: Sequence[str | Sequence[str]],
    last_reply: str,
    search_budget: TavilyBudget | None = None,
) -> MoneyTurn | None:
    """The chat's earlier loan for a message about it that is no money request itself."""
    if not settings.money_enabled or not about_the_loan(text, last_reply):
        return None
    request = await _read(standing_of, settings, earlier_parts(earlier))
    # "The interest rate on a savings account" after a mortgage is about another product.
    if request is None or request.rates_only or switches_product(request.product, text):
        return None
    request = replace(request, currency=currency_for(request.currency, location))
    product = request.product
    average = None
    lookup = product.rate_lookup(request.variant)
    if rate_name(product) not in request.values and lookup is not None:
        term = request.values.get("years", request.values.get("months"))
        if term is None:
            term = product.defaults.get("years", product.defaults.get("months"))
        country = country_for(request.currency, location)
        task = create_background_task(
            current_average(
                product,
                term,
                country,
                settings,
                redis,
                user=user,
                variant=request.variant,
                budget=side_search_budget(search_budget),
            ),
            name="money_average_standing",
        )
        average = await _collect(task, _PROMPT_WAIT_SECONDS)
    worked = work(request, average.value if average else None)
    if worked is None:
        return None
    grid = figures(worked)
    own = worked.values.get(grid.term_name) if grid else None
    others = {
        term: grid.by_term[term]
        for term in COMMON_TERMS.get(product.key, ())
        if grid is not None and term != own and term in grid.by_term
    }
    block = standing_block(request, worked, others)
    return MoneyTurn(request, worked, block, None, None, standing=True)


async def finish_money_reply(
    turn: MoneyTurn,
    text: str,
    settings: Settings,
    *,
    english: bool = True,
    earlier: Sequence[str] = (),
) -> str:
    """The reply with the market note and the calculator card under it.

    A reply whose stated payment is not the card's gets the card's figures in a line, at the
    top when it worked another loan, else above the note (``agreement``), when the chat is
    in English (the server writes English) and the reply answers this request alone. The
    model's words are never changed. A note for reference that one of the chat's ``earlier``
    replies gave already is not said again (``note.said_before``); the card keeps its
    marker."""
    if turn.worked is None:
        return text
    if turn.standing:
        return text
    # A comparison states two options' payments: neither is a misread of the card's.
    alone = not turn.multi and turn.request.versus is None
    figures = card_figures(text, turn.request, turn.worked) if english and alone else None
    if figures is not None and figures.on_top:
        text = f"{figures.line}\n\n{text.lstrip()}"
    figures_line = figures.line if figures is not None and not figures.on_top else None
    average = turn.average
    if average is None and turn.lookup is not None:
        average = await _average(turn.request, turn.lookup, turn.stand_in, _FINISH_WAIT_SECONDS)
    pieces = [text.rstrip(), figures_line or "", reading_note(turn.request, text) or ""]
    note = market_note(turn.worked, average, settings.money_unrealistic_ratio)
    if note and not said_before(note, earlier):
        pieces.append(note)
    card = calculator_fence(turn.worked, average, turn.request.currency)
    if card:
        pieces.append(card)
    return "\n\n".join(piece for piece in pieces if piece)


async def _read[T](fn: Callable[..., T], settings: Settings, *args: Any) -> T | None:
    """A money reading of the user's words (``reading``): the one the turn's pool read made,
    else read in the pool now; None when the pool gives up, as a turn's declined read is."""
    return await read_aside(fn, *args, timeout=settings.subject_read_timeout_seconds)


async def _average(
    request: MoneyRequest,
    lookup: asyncio.Task[MarketRate | None],
    stand_in: asyncio.Task[MarketRate | None] | None,
    seconds: float,
) -> MarketRate | None:
    """The kind's average within ``seconds``, else the product's own, said as standing in."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    found = await _collect(lookup, seconds)
    variant = request.product.variant(request.variant)
    if found is not None or stand_in is None or variant is None:
        return found
    plain = await _collect(stand_in, max(deadline - loop.time(), _LAST_LOOK_SECONDS))
    return replace(plain, caveat=variant.stand_in) if plain is not None else None


async def _collect(lookup: asyncio.Task[MarketRate | None], seconds: float) -> MarketRate | None:
    """The lookup's answer within ``seconds``; a late one keeps running to fill the cache."""
    try:
        return await asyncio.wait_for(asyncio.shield(lookup), timeout=seconds)
    except TimeoutError:
        return None
    except Exception:
        logger.info("money average lookup failed", exc_info=True)
        return None
