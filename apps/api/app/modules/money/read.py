"""Read a money request from the user's words: which product, and the numbers they gave.

"what is my mortgage for 300k dollars house if mr rate is 1 percent" is a mortgage of
300 000 USD at 1 %, its term left to the product's default. The reader is word rules
only, no model call, and it reads nothing it cannot find: a missing number stays
missing for ``solve`` to fill from a default or today's average, or for the model to ask.

A product word alone is not a request ("I'm saving for a house", "credit card design"):
the message also needs a rate, an amount with a loan word, or a question about today's
rates. Yearly simple or compound interest ("compound interest on 1000 at 5% for 3
years") is maths homework and stays with maths.

The kind of the product is read by ``kinds`` ("buying a used car" is looked up at the
used-car average), each sum's role by ``sums`` and the loan among them by ``loan_sums``.
The percent and the length of time (``phrases``) are shared with ``change_line``, which
reads a follow-up ("what if i only do 3 years instead") by its own stricter grammar.
``periods`` reads how often the rate runs ("2% per month" is 24% a year), ``schedule`` how
often the loan's own payments do ("8 quarterly payments", never "HOA dues paid quarterly")
and ``terms`` the term ("48 monthly payments" is 4 years).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from app.core.readings import kept_per_turn
from app.modules.money.catalog import PRODUCTS, Product
from app.modules.money.compounding import UNKNOWN, compounding_per_year
from app.modules.money.fits import (
    lends,
    names_another_loan,
    naming_words,
    own_names,
    said_by_period,
    said_of_another,
    shaped_otherwise,
    states_payment,
    term_fits,
)
from app.modules.money.kinds import named_variant
from app.modules.money.loan_sums import LoanSums, loan_sums, rest_is_borrowed
from app.modules.money.periods import FREQUENCIES, paid_by, rate_period, rate_periods_said
from app.modules.money.phrases import (
    AMOUNT,
    BARE_RATE,
    CURRENCY_WORD,
    CURRENCY_WORDS,
    EFFECTIVE_RATE,
    MULTIPLIERS,
    RATE,
    SPELLED_PERCENT,
    amount_value,
    grouped,
    percent_value,
)
from app.modules.money.schedule import flow_frequency, loose_rate_period, other_payments
from app.modules.money.sums import MEASUREMENT, SAYS_MONEY, Sum, amounts
from app.modules.money.terms import read_term

_YEAR = re.compile(r"(?:19|20)\d{2}")
# A percent that is a share of the price put down: "20% down", "a down payment of 20%",
# "down payment 20%", "putting down 20%". Not a rate beside a sum down ("at 7% down
# payment of 5000", "100k down payment 6.25%"), "6% down payment 20%" (the 20% is the
# share), "rate is 6% down from 7%" or "at 6%".
_MONEY_NEXT = (
    r"\s?(?:[$€£¥₹₦]\s?\d|\d[\d,]*(?:\.\d+)?\s?(?:k|m|thousand|million|mil|grand)\b"
    r"|\d{1,3}(?:,\d{3})+|\d{4,})"
)
_PERCENT_NEXT = r"\s?\d{1,3}(?:\.\d+)?\s?(?:%|percent\b|per\s?cent\b|pct\b)"
# "6% down from 7%" is a rate that fell; "20% down on a $400k home" is the share put down.
_NOT_A_SHARE = r"(?!\s(?:from|to|by)\b)"
_SHARE_DOWN_AFTER = re.compile(
    rf"\s?down\s?payment\b{_NOT_A_SHARE}(?!{_MONEY_NEXT})(?!{_PERCENT_NEXT})"
    rf"|\s?(?:as\s(?:a\s)?down\s?payment|down(?!\s?payment))\b{_NOT_A_SHARE}(?!{_MONEY_NEXT})",
    re.I,
)
_SHARE_DOWN_BEFORE = re.compile(
    r"\bdown\s?payment(?:\s(?:of|is))?\s?$|\bput(?:ting)?\s(?:down\s)?$", re.I
)
# "100k down payment 6.25%": a sum is the down payment, so the percent is the rate.
_SUM_DOWN_BEFORE = re.compile(
    # From a number's first digit (quadratic from each of a long run, the regex scan of
    # 2026-12-14).
    r"(?:[$€£¥₹₦]\s?)?(?<!\d)(?<!\d[,.])\d[\d,.]*\s?(?:k|m|thousand|million|mil|grand)?\s"
    r"(?:as\s(?:a\s)?)?down\s?payment(?:\s(?:of|is))?\s?$",
    re.I,
)
_RATE_BEFORE = re.compile(r"\b(?:at|@)\s?$", re.I)
# Words that make a product word a money request ("car" alone is not; "car loan" at 6 % is).
_FINANCE = re.compile(
    r"\b(?:loan|loans|mortgage|payments?|pay|paying|apr|interest|rates?|finance|financing|"
    r"borrow(?:ing)?|owe|balance|monthly|deposit(?:ing)?|compounded|save\s\d)\b",
    re.I,
)
_RATES_QUESTION = re.compile(
    r"\b(?:current|today'?s|latest|average|typical|going)\b[^.?!\n]{0,40}\b(?:rates?|aprs?|apy)\b"
    r"|\b(?:rates?|aprs?|apy)\b[^.?!\n]{0,40}\b(?:now|today|currently|these\sdays|"
    r"this\s(?:week|month|year))\b",
    re.I,
)
# Yearly simple or compound interest is a school exercise maths works (math.solve.school_ops), and
# interest said to be simple ("if interest is simple", "no compounding", "I = PRT") is no
# amortised loan or compounded saving.
_HOMEWORK_INTEREST = re.compile(
    r"\b(?:simple|compound)\s+interest\b|\bcompounded\s+(?:annually|yearly|every\s+year)\b"
    r"|\binterest\s+is\s+simple\b|\b(?:no|without)\s+compounding\b|\bnot\s+compounded\b"
    r"|\bI\s*=\s*P\s*[*\u00d7\u00b7]?\s*R\s*[*\u00d7\u00b7]?\s*T\b",
    re.I,
)
# A recurring deposit pays in every month: "Rs 10,000 in a recurring deposit" read as one
# lump sum worked the wrong account (2026-10-31). Savings that says so must read a monthly
# deposit, or it is not worked.
_RECURRING = re.compile(r"\brecurring\s+deposits?\b|\binstal+ments?\b", re.I)
_RD = re.compile(r"\bRDs?\b")
_CURRENCIES = {
    "$": "USD",
    "dollar": "USD",
    "dollars": "USD",
    "bucks": "USD",
    "usd": "USD",
    "€": "EUR",
    "euro": "EUR",
    "euros": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "pound": "GBP",
    "pounds": "GBP",
    "gbp": "GBP",
    "birr": "ETB",
    "etb": "ETB",
    "₹": "INR",
    "rupee": "INR",
    "rupees": "INR",
    "inr": "INR",
    "₦": "NGN",
    "naira": "NGN",
    "ngn": "NGN",
    "shilling": "KES",
    "shillings": "KES",
    "kes": "KES",
    "¥": "JPY",
    "yen": "JPY",
    "jpy": "JPY",
    "cad": "CAD",
    "aud": "AUD",
}


@dataclass(frozen=True)
class MoneyRequest:
    """What the user asked: a product, the inputs they gave, and their currency."""

    product: Product
    values: dict[str, float] = field(default_factory=dict)
    # ISO code from a symbol or word in the message; "" when it names none.
    currency: str = ""
    # "What are mortgage rates now?": today's average is the answer, with no numbers to work.
    rates_only: bool = False
    # The kind of the product named (a catalog ``Variant`` key: "used"); "" for none.
    variant: str = ""
    # What a follow-up changed ("months", "rate"); empty for a first ask.
    changed: tuple[str, ...] = ()
    # A loan for something bought with money down: its price and the down payment. A new
    # down payment is taken off this price, never off the loan ("follow_up").
    price: float | None = None
    down: float | None = None
    # A bare amount beside a price, read as the "down" payment or the "loan" (``purchase``).
    guessed: str = ""
    # How many rates the line gave: a down payment is worked after one only, so a line
    # read wrong ("20% down … 6%") never carries into a worked follow-up.
    rates_given: int = 0
    # Settings the request fixed (``Product.settings``): "compounded quarterly" is
    # ``per_year`` 4, "8 quarterly payments" ``payments`` 4. One it left out takes the
    # product's usual value.
    settings: dict[str, float] = field(default_factory=dict)
    # Times a year the rate is charged as the user said it: "2% a month" is 12, and
    # ``values`` holds the yearly 24%.
    rate_per: int = 1
    # Inputs an earlier reply proposed, which the user asked it to choose or went on with
    # (``read_check``): said as the reply's, never as the user's.
    proposed: tuple[str, ...] = ()
    # The other option of a comparison ("a 3yr loan vs 5yr loan on 8k at 8%"): this request
    # with the one value the user compares changed (``read_check``). Both are worked.
    versus: MoneyRequest | None = None


def bare_year(text: str) -> bool:
    """``text`` is a year written as a bare number ("2026"), not a sum."""
    return _YEAR.fullmatch(text.strip()) is not None


# A list of labelled amounts with the product as one of its lines ("rent 1450, car 380,
# groceries 500, student loan 310"): a budget, where the product is one line among several,
# never a request about it. "Make me a pie chart of my monthly essentials" got a student-loan
# card that took the $310 payment for the loan (the owner's long chat, 2026-12-13). A request
# lists its own fields ("Car loan: price $30,000; down $5,000; term 60 months") or a budget
# beside its product ("balance 8000 at 24% apr. My budget: rent 1200, food 400, gas 150"),
# and no line of the list is the product.
_LABELLED_ITEM = re.compile(
    # After a list's separator, a label of one to three words (never "at 6%", "for 5 years":
    # a request's own words), then its amount, never a rate.
    r"(?:^|[,;:\n?!]|[ \t](?=and[ \t]))[ \t]*(?:and[ \t]+)?"
    r"(?!(?:at|for|of|in|to|by|per|over|with)\b)"
    r"(?P<label>[^\W\d_][^\W\d_]{0,20}"
    r"(?:[ \t]+(?!(?:at|for|of|in|to|by|per|over|with)\b)[^\W\d_]{1,20}){0,2})"
    r"[ \t]+(?:is[ \t]+|was[ \t]+|=[ \t]*)?[$€£₹¥]?[ \t]?\d+(?:[.,]\d+)*[kK]?"
    # Never a rate, nor a sum lent at a rate or over a term ("Car loan 25000 at 6%"): the
    # request's own line.
    r"(?![\d.,]*[ \t]?%)(?![\d.,]*[ \t]+(?:at|for|over)[ \t]+\d)",
)
_LIST_ITEMS = 3


def labelled_list(text: str, product: Product) -> bool:
    """Whether ``text`` lists three or more labelled amounts, one of them ``product``."""
    labels = [item["label"].lower() for item in _LABELLED_ITEM.finditer(text)]
    names = naming_words(product)
    # The whole label is the product ("student loan", "my car payment"), never a line that
    # only holds one of its words ("car insurance", "home insurance", "car price").
    return len(labels) >= _LIST_ITEMS and any(
        re.fullmatch(rf"(?:my\s+)?{re.escape(name.lower())}(?:\s+(?:payments?|bill))?", label)
        for label in labels
        for name in names
    )


@kept_per_turn
def read_money_request(text: str) -> MoneyRequest | None:
    """The money request in ``text``, or None when it is not one.

    Each slot (the sum, the rate, the term, the money down, the compounding) is read only
    when the message gives one value for it, read whole. Two rates or two terms ("a
    15-year at 5.5% or a 30-year at 6.25%"), two sums for one slot, a sum the reader
    cannot read whole ("₹5,00,00") or one paid each week give no worked numbers: the model
    answers."""
    if not text or len(text) > 600:
        return None
    found = named_product(text)
    if found is None or _HOMEWORK_INTEREST.search(text) or measures_without_money(text):
        return None
    if labelled_list(text, found):
        return None
    if names_another_loan(found, text):
        return None
    rates, shares, periods = _percents(text, naming_words(found))
    sums = amounts(text)
    if sums is None or len(rates) > 1 or len(shares) > 1:
        return None
    if any(item.other_period and not item.income for item in sums):
        return None
    if found.family == "savings" and any(item.goal for item in sums):
        # "invest now at 5% to have $20,000 in 10 years" asks what to put in.
        return None
    rate, share = next(iter(rates), None), next(iter(shares), None)
    currency = _currency(text)
    variant = named_variant(found, text)
    if rate is None and not sums:
        if _RATES_QUESTION.search(text):
            return MoneyRequest(found, {}, currency, rates_only=True, variant=variant)
        return None
    if rate is None and not _FINANCE.search(_RATE_OF_A_QUANTITY.sub(" ", text)):
        return None
    own, names = own_names(found, text), naming_words(found)
    rate_per = _rate_per(text, periods, own) if rate is not None else 1
    if rate is not None and rate_per > 1 and not said_by_period(found, rate * rate_per):
        return None
    compounds = compounding_per_year(text)
    if rate is not None and EFFECTIVE_RATE.search(text):
        # A savings rate said as its year's yield compounds once a year at it; a loan's or a
        # card's is no rate the card charges.
        if found.family != "savings" or rate_per != 1 or compounds not in (None, 1):
            return None
        compounds = 1
    charged = rate_per if rate_per > 1 else None
    flow = flow_frequency(text, own, names, backing=(compounds, charged))
    settings = _settings(found, rate_per, flow, compounds)
    if settings is None or (found.family == "loan" and other_payments(text, own, names)):
        return None
    if shaped_otherwise(found, text, names, int(settings.get("payments", 12))):
        return None
    loan = loan_sums(sums, share, rest_is_borrowed(text)) if found.family == "loan" else None
    values = _values(found, rate, sums, loan, rate_per)
    # A count of payments with no frequency of its own ("12 equal payments") is paid as
    # the message says, else as often as its rate is charged ("1% per month").
    schedule = int(settings.get("payments", 12))
    term = read_term(found, text, flow if flow is not None else charged, schedule, names, own)
    if values is None or term is None or not term_fits(found, term, settings):
        return None
    # "my payment is $100 a month. How long?", "48 monthly payments of $500. What is my
    # rate?": what is missing is the question, never assumed.
    if found.family == "loan" and (not term or rate is None) and states_payment(sums):
        return None
    values.update(term)
    if not any(name in values for name in _principal_names(found)):
        return None
    if found.family == "savings" and not term and _lump_beside_deposit(sums):
        return None
    recurring = _RECURRING.search(text) is not None or _RD.search(text) is not None
    if found.family == "savings" and recurring and "deposit" not in values:
        return None
    return MoneyRequest(
        found,
        values,
        currency,
        variant=variant,
        price=loan.price if loan else None,
        down=loan.down if loan else None,
        rates_given=len(rates),
        settings=settings,
        rate_per=rate_per,
    )


def _lump_beside_deposit(sums: list[Sum]) -> bool:
    """A lump sum beside a monthly deposit, no word saying it is already put aside, and no time
    to save for: it may be the start or the sum saved for. "a laptop, its 45000 birr. i can
    save 3500 birr a month ... how long" was worked as ten years of savings that started at
    45,000 (round 2 live chat, 2026-12-06, kebede#76); the model's reading of the chat says
    which (``read_check``: a goal and a deposit with no term is the time to reach it)."""
    once = [item for item in sums if not item.monthly and not item.income]
    # Held is each sum's own words ("$5,000 in savings", "invest 10k now", "has $5,000"),
    # never a word elsewhere in the line ("how long until i have enough"); a price is never
    # held (review of #2878).
    held = any((item.start or item.paid or item.held) and not item.price for item in once)
    return bool(once) and any(item.monthly for item in sums) and not held


def _rate_per(text: str, beside: set[int], own: tuple[str, ...]) -> int:
    """Times a year the one rate is charged, as its percent's words say; 1 when they say
    none. A period the message says of the interest or the rate away from the percent
    must agree, or the rate is ``UNKNOWN``: "interest per month at the rate of 2%" is no
    yearly 2%, and "pays interest each month at 4%" may be a yearly 4% paid monthly. So is
    a period in the percent's sentence that belongs to nothing else ("The bank charges 2%
    on the unpaid balance each month", ``schedule.loose_rate_period``)."""
    if loose_rate_period(text, own):
        return UNKNOWN
    said = beside | rate_periods_said(text)
    if len(said) > 1 or UNKNOWN in said:
        return UNKNOWN
    per = beside.pop() if beside else (UNKNOWN if said - {1} else 1)
    # "0.5% every 2 months" is 6 a year, a period no card or note words: unknown, not
    # FREQUENCIES[6] (review of #2457).
    return per if per in FREQUENCIES else UNKNOWN


def _settings(
    product: Product, rate_per: int, flow: int | None, compounds: int | None
) -> dict[str, float] | None:
    """The settings ``text`` fixes; None when it says one the product cannot work, or two
    that disagree: savings "compounded continuously" or paid into each quarter, a loan
    compounded or charged by another period than it is paid ("1% per month" repaid
    quarterly), or a rate or a payment the reader cannot place ("1.5% monthly", "bi-weekly
    payments"). A card's APR is charged a month at a time however it compounds, as its
    statement works it, and it is paid monthly."""
    if UNKNOWN in (rate_per, flow, compounds):
        return None
    if product.family == "card_payoff":
        return {} if flow in (None, 12) else None
    if "per_year" in product.settings:
        # Deposits are paid monthly; a rate charged by a period compounds by it.
        if flow not in (None, 12) or (rate_per > 1 and compounds not in (None, rate_per)):
            return None
        compounds = compounds or (rate_per if rate_per > 1 else None)
        return {} if compounds is None else {"per_year": compounds}
    payments = flow or 12
    if not paid_by(payments) or rate_per not in (1, payments):
        return None
    if compounds not in (None, payments):
        return None
    return {} if payments == 12 else {"payments": payments}


def named_product(text: str) -> Product | None:
    """The first product, most specific words first, that the message names. A word that
    names one only as a loan lent at a rate and repaid in payments ("borrowed",
    ``Product.asked_words``) counts when no product's own word is said."""
    found = _named(text, lambda item: item.words)
    if found is None and lends(text):
        found = _named(text, lambda item: item.asked_words)
    return found


def _named(text: str, words: Callable[[Product], tuple[str, ...]]) -> Product | None:
    lowered = text.lower()
    best: tuple[int, Product] | None = None
    for item in PRODUCTS:
        for word in words(item):
            match = re.search(rf"\b{re.escape(word)}\b", lowered)
            if match is None:
                continue
            # A longer phrase ("car loan") beats a word inside it ("loan").
            if best is None or len(word) > best[0]:
                best = (len(word), item)
    return best[1] if best is not None else None


def _percents(text: str, names: tuple[str, ...]) -> tuple[set[float], set[float], set[int]]:
    """The rates and the shares of the price put down ("20% down") the message gives, and
    the periods its rates' own words say they are charged by: "a 400k house with 20% down
    at 6%" is the rate 6 and the share 20; "2% per month" the rate 2 charged 12 times a
    year. A share that is no part of a price (0%, 100%) is one the reader cannot use,
    given as two."""
    rates: set[float] = set()
    shares: set[float] = set()
    periods: set[int] = set()
    if SPELLED_PERCENT.search(text) or BARE_RATE.search(text):
        # "a car loan at six percent", "interest rate: 6": a rate said in words or with no
        # percent is none the reader can certify.
        rates |= {-1.0, -2.0}
    for match in RATE.finditer(text):
        value = percent_value(match["pct"])
        if value is None:
            # A percent the reader cannot read ("3,125%") is one it cannot certify: given
            # as two, so the slot takes no value.
            rates |= {-1.0, -2.0}
        elif said_of_another(text, *match.span(), names) and not _is_share_down(text, match):
            # "at 3% raise", "1% a month in fees": another thing's share, never the rate.
            rates |= {-1.0, -2.0}
        elif not _is_share_down(text, match):
            rates.add(value)
            period = rate_period(text, match.start(), match.end())
            if period is not None:
                periods.add(period)
        else:
            shares |= {value} if 0 < value < 100 else {-1.0, -2.0}
    return rates, shares, periods


def stated_sums(text: str) -> list[float]:
    """Every sum of money the message states, in order."""
    return [item.value for item in amounts(text) or []]


def _is_share_down(text: str, match: re.Match[str]) -> bool:
    before = text[max(0, match.start() - 24) : match.start()]
    if _RATE_BEFORE.search(before) or _SUM_DOWN_BEFORE.search(before):
        return False
    return bool(_SHARE_DOWN_AFTER.match(text, match.end()) or _SHARE_DOWN_BEFORE.search(before))


# "at the rate of 40 miles per hour", "a rate of 6 m/s2": a rate with no percent is no
# interest rate.
_RATE_OF_A_QUANTITY = re.compile(
    r"\brates?\s+of\s+\d[\d.,]*\s*(?!\d|%|per\s?cent|percent|pct)"
    r"|\b(?:constant|steady|uniform|same|average)\s+rates?\b",
    re.I,
)


def measures_without_money(text: str) -> bool:
    """A physics or maths quantity ("a 1500 kg car at the rate of 6m/s2") and no money
    word, currency or percent: "car" and "rate" there are no car loan (2026-10-30)."""
    return MEASUREMENT.search(text) is not None and SAYS_MONEY.search(text) is None


def read_sum(text: str) -> tuple[float, str] | None:
    """The one sum ``text`` is, whole ("$20k", "20,000 dollars", "3 grand"), with the
    currency it names (""), or None. A bare number is a sum only from 1000 up: "20 at 6%"
    is no loan."""
    text = text.strip()
    word = re.search(rf"\s?\b(?:{CURRENCY_WORDS})$", text, re.I)
    match = AMOUNT.fullmatch(text[: word.start()] if word else text)
    if match is None:
        return None
    number = amount_value(match["num"])
    if match["mult"]:
        number *= MULTIPLIERS[match["mult"].lower()]
    elif not (match["sym"] or word or grouped(match["num"]) or number >= 1000):
        return None
    return number, _currency(text)


def named_currency(text: str) -> str:
    """The ISO code of the currency ``text`` names by a symbol or a word; "" for none."""
    return _currency(text)


def _currency(text: str) -> str:
    symbol = re.search(r"[$€£¥₹₦]", text)
    if symbol is not None:
        return _CURRENCIES[symbol.group(0)]
    for match in CURRENCY_WORD.finditer(text):
        return _CURRENCIES.get(match.group(1).lower(), "")
    return ""


def sized(request: MoneyRequest) -> bool:
    """The request has what sizes it (a loan's amount, a card's balance, a saving's start or
    deposit); one a model read without it asks for it (``read_check``)."""
    return request.rates_only or any(
        name in request.values for name in _principal_names(request.product)
    )


def _principal_names(product: Product) -> tuple[str, ...]:
    """The inputs that size the problem: without one there is nothing to work."""
    return {
        "loan": ("amount",),
        "card_payoff": ("balance",),
        "savings": ("start", "deposit"),
        "afford": ("income",),
        "goal": ("goal",),
        "goal_time": ("goal",),
    }[product.family]


def _values(
    product: Product,
    rate: float | None,
    amounts: list[Sum],
    loan: LoanSums | None,
    rate_per: int = 1,
) -> dict[str, float] | None:
    """The inputs the sums give, each read from one sum; None when a slot has two. The rate
    is yearly: one charged ``rate_per`` times a year is that many times it, as an APR is."""
    values: dict[str, float] = {}
    if rate is not None:
        values["apr" if product.family == "card_payoff" else "rate"] = round(rate * rate_per, 10)
    once = [item for item in amounts if not item.monthly and not item.income]
    monthly = {item.value for item in amounts if item.monthly}
    if loan is not None:
        slots = {"amount": {loan.amount} if loan.amount else set()}
    elif product.family == "card_payoff":
        slots = {"balance": {item.value for item in once}, "payment": monthly}
    else:
        starts = {item.value for item in once if item.start}
        slots = {"start": starts or {item.value for item in once}, "deposit": monthly}
    for name, said in slots.items():
        if len(said) > 1:
            return None
        if said and (value := said.pop()) > 0:
            values[name] = value
    return values
