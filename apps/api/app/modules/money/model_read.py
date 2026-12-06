"""A money request read from the chat by a model, in any wording, over any number of lines.

The word rules (``read``, ``follow_up``, ``purchase``) read one line, or a change of the
line before, by a positive grammar, and leave everything else to the model. In one chat
(the owner's, 2026-11-22) a car of 40k, "The interest is 6", "Down payment is 20 percent"
and "72 months" came over five lines, and "What would be my exact monthly payment?" asked
for it: no rule read any of them, so the reply's model did the sums, and a "correction" it
made was wrong ($4,550.63 for $4,563.29). When the turn's read says the message is about
the user's money (``chat.decision.turn_decision``: ``subject`` money), a model reads the chat and
writes the request down as it stands now: the product, whether a figure is asked, and each
value with the words that state it (``MoneyReading``). The server holds each value to those
words in the chat and works the numbers (``read_check``); the model never does a sum.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import Settings
from app.models.routing_lanes import ROUTING

logger = logging.getLogger(__name__)

ProductKey = Literal[
    "mortgage",
    "car",
    "student",
    "personal",
    "loan",
    "card",
    "savings",
    "investing",
    "afford",
    "goal",
    "goal_time",
    "none",
]
ValueName = Literal[
    "price",
    "down",
    "down_percent",
    "amount",
    "rate",
    "years",
    "months",
    "balance",
    "apr",
    "payment",
    "start",
    "deposit",
    "income",
    "monthly_income",
    "debts",
    "goal",
    "extra",
]
_PRODUCTS: tuple[str, ...] = get_args(ProductKey)
_NAMES: tuple[str, ...] = get_args(ValueName)

_MAX_TOKENS = 400
# The chat the read sees: the last messages, a user line whole up to its cap, a reply's
# start (its numbers are context; only a proposed amount is ever taken from one).
_MESSAGES = 12
_USER_CHARS = 400
_REPLY_CHARS = 500

PROMPT = (
    "You read a chat for an app that works out the user's own money: loans (a mortgage, a "
    "car, a student, a personal or any other loan), paying off a credit card, savings or "
    "investments growing, a sum to save by a time or how long saving takes to reach it, "
    "paying extra on a loan, and how big a mortgage an income can afford. Read the user's "
    "last message against the chat before it and write down, as JSON, the money request "
    "it makes as the request stands now.\n"
    "\n"
    "calculate: true when the last message asks for a figure worked out from amounts (a "
    "monthly payment, a total, the interest, how long to pay off, what savings grow to, "
    "what mortgage or home they can afford, what to put away each month to reach a sum, how "
    "long a monthly saving takes to reach a sum, what paying extra each month saves), "
    "or gives or changes a value of a figure an "
    "earlier message asked for (a rate, a term, a down payment, a price, a deposit; also "
    'asked as "can I put 800 instead?"), or asks why the '
    "app's calculator was not used for one. false for advice and opinions (whether a salary "
    "is good, whether to buy something, how much to spend or save), how loans or interest "
    "work, today's rates in general, a fact about the user's money with no figure asked, "
    "and anything else.\n"
    "product: mortgage (a home), car, student, personal, loan (any other loan), card (a "
    "credit card balance), savings, investing, afford (the user asks what mortgage or home "
    "price their income allows), goal (the user names a sum to have by a time and asks what "
    "to put away each month), goal_time (the user names a sum to have and what they put away "
    "each month, and asks how long it takes or whether they have it by a time); saving up to "
    "buy something, a car or a trip, is a goal or goal_time, never a loan; a monthly deposit "
    "with no sum to reach is savings; or none.\n"
    "used: true only when the car bought is used (pre-owned, second-hand).\n"
    "plain: false when the request is not a fixed yearly rate with equal monthly payments "
    "or deposits (interest-only, a balloon, a deferment, simple interest, weekly or yearly "
    "payments, a rate per month), or when the last message compares options that differ in "
    "more than one value; otherwise true. Two options that differ in one value (two terms, "
    "two rates, two amounts, two deposits) are plain: give that name twice, once for each "
    "option, in the order the user said them.\n"
    "values: each value the request uses, from anywhere in the chat, the latest one when "
    "the user changed it, one entry per name (two for a value compared): name, value (a "
    "plain number: 40k is 40000, "
    "6% is 6), quote (the user's own words that state it, copied exactly from their "
    "message), from (user; a sum a reply first named that the user's own message names "
    'again, "the extra 50", is the user\'s). Only an amount an assistant reply proposed, '
    "which the user "
    "asked it to choose or went on with, is quoted from that reply, with from assistant; "
    "never take a rate or a term from a reply. Names:\n"
    "- price: what the thing bought costs; down: money put down, as a sum; down_percent: "
    "money put down, as a percent of the price; amount: the sum borrowed, when the user "
    "names the loan itself\n"
    "- rate: the yearly interest rate, in percent\n"
    "- years or months: the term, in the unit the user said it in\n"
    "- balance, apr, payment: a credit card's balance, its APR and the monthly payment "
    "toward it\n"
    "- start, deposit: savings' starting amount (money already put aside, never the price "
    "of what they save for) and monthly deposit\n"
    "- extra: a sum paid each month on top of a loan's payment, only when a user's message "
    'states it ("the extra 50", "if I pay $100 more a month")\n'
    "- for goal: goal (the sum to have), start (what is already put aside), and the time "
    'to save it in as years or months; a deadline said as a month ("by August", "by '
    'June 2027") is the months from this month to that one, quoted as said\n'
    "- for goal_time: goal (the sum to have, the price of what they save for), start, "
    "deposit (what they put away each month), and no term\n"
    "- for afford only: income (gross income a year) or monthly_income (a month's); "
    "debts (monthly payments on other debts, 0 when they say they have none); price (a "
    "home they ask about)\n"
    "Leave out every value nobody stated: never fill one in or estimate one (the app has "
    "its own defaults and today's average rates). Never leave out a value the last message "
    'states, even when it states it to check a figure ("780 a month at 4% for 24 months '
    'is 19,450" states the deposit, the rate and the term).\n'
    "\n"
    'Example: "User: thinking of buying a car for 30k" ... "User (last): rate is 5, 48 '
    'months, what\'s the payment?" -> {"calculate": true, "product": "car", "used": false, '
    '"plain": true, "values": [{"name": "price", "value": 30000, "quote": "30k", "from": '
    '"user"}, {"name": "rate", "value": 5, "quote": "rate is 5", "from": "user"}, {"name": '
    '"months", "value": 48, "quote": "48 months", "from": "user"}]}\n'
    'Example: "User (last): compare a 3yr vs 5yr loan on 8k at 8%" -> {"calculate": true, '
    '"product": "loan", "used": false, "plain": true, "values": [{"name": "amount", "value": '
    '8000, "quote": "8k", "from": "user"}, {"name": "rate", "value": 8, "quote": "8%", '
    '"from": "user"}, {"name": "years", "value": 3, "quote": "3yr", "from": "user"}, '
    '{"name": "years", "value": 5, "quote": "5yr", "from": "user"}]}'
)


def _known(value: Any, choices: tuple[str, ...], default: str) -> str:
    text = str(value).strip().lower() if value is not None else ""
    return text if text in choices else default


class StatedValue(BaseModel):
    """One value of the request, with the chat's own words for it."""

    model_config = ConfigDict(populate_by_name=True)

    name: ValueName
    value: float = Field(allow_inf_nan=False)
    quote: str = Field(max_length=120)
    said_by: Literal["user", "assistant"] = Field(default="user", alias="from")

    @field_validator("said_by", mode="before")
    @classmethod
    def _said_by(cls, value: Any) -> str:
        return _known(value, ("user", "assistant"), "user")


class MoneyReading(BaseModel):
    """The money request the chat makes now, as a model reads it: a candidate only."""

    calculate: bool = False
    product: ProductKey = "none"
    used: bool = False
    plain: bool = True
    values: list[StatedValue] = Field(default_factory=list, max_length=14)

    @field_validator("product", mode="before")
    @classmethod
    def _product(cls, value: Any) -> str:
        return _known(value, _PRODUCTS, "none")

    @field_validator("values", mode="before")
    @classmethod
    def _values(cls, value: Any) -> Any:
        """Entries with a name the schema does not know are dropped, not the whole read."""
        if not isinstance(value, list):
            return value
        return [
            item
            for item in value
            if not isinstance(item, dict) or str(item.get("name", "")).strip().lower() in _NAMES
        ]


def this_month(today: date | None = None) -> str:
    """The month a deadline said as a month ("by August") is counted from."""
    return f"This month: {(today or datetime.now(UTC).date()):%B %Y}."


def chat_lines(conversation: list[tuple[str, str]], text: str) -> str:
    """The chat as the read sees it, the last message marked."""
    lines = []
    for role, content in conversation[-_MESSAGES:]:
        if role == "user":
            lines.append(f"User: {content[:_USER_CHARS]}")
        else:
            lines.append(f"Assistant: {content[:_REPLY_CHARS]}")
    lines.append(f"User (last): {text[:_USER_CHARS]}")
    return "\n".join(lines)


async def read_money_chat(
    settings: Settings,
    conversation: list[tuple[str, str]],
    text: str,
    *,
    model_alias: str | None = None,
) -> MoneyReading | None:
    """The model's reading of the chat's money request, or None when there is no read."""
    from app.core.redis import get_redis_client
    from app.gateways.structured_completion import complete_structured
    from app.services import quota as quota_service

    try:
        if await quota_service.global_spend_exceeded(get_redis_client(), settings):
            return None
        return await complete_structured(
            settings=settings,
            model_alias=model_alias or ROUTING.money_read,
            messages=[
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": f"{this_month()}\n{chat_lines(conversation, text)}"},
            ],
            schema=MoneyReading,
            max_tokens=_MAX_TOKENS,
            timeout_seconds=settings.money_read_timeout_seconds,
            allow_fallback=False,
            quiet_timeout=True,
        )
    except Exception as exc:  # A read is a hint: any failure reads nothing.
        logger.info("money read failed (%s)", type(exc).__name__)
        return None
