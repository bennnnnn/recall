"""School rounding, for every subject: a 5 rounds up, on the number as it is written.

A float is read as the shortest decimal that names it, so a tie a student sees is a tie:
2.675 to two places is 2.68 and 62.5 to two figures is 63, not the 2.67 and 62 that a binary
float's round-half-even gives. A 5 rounds away from zero (-2.675 is -2.68). How many places
or figures an answer keeps is each subject's own policy; only the rule lives here.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Context, Decimal
from fractions import Fraction

from pint.errors import PintError

from app.services.stem.rounding_asks import (
    OTHER_ROUNDING,
    answer_precision,
    may_be_the_answers,
    other_roundings,
)
from app.services.text.number_text import count_word_pattern, number_word_value
from app.services.units import get_unit_registry

# Decimal's default precision. A wider value gets the digits it needs, since 1e20 to twelve
# places has 33 and quantize would otherwise refuse it.
_PRECISION = 28


def _exact(value: float | str | Fraction | Decimal) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, Fraction):
        return Decimal(value.numerator) / Decimal(value.denominator)
    if isinstance(value, str):
        return Decimal(value)
    return Decimal(repr(float(value)))


def round_places(value: float | str | Fraction | Decimal, places: int) -> Decimal:
    """``value`` half up to ``places`` decimals; a negative ``places`` rounds to tens, hundreds…"""
    exact = _exact(value)
    context = Context(prec=max(exact.adjusted() + 1 + places, _PRECISION))
    return exact.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP, context=context)


def round_figures(value: float | str | Fraction, figures: int) -> tuple[Decimal, int]:
    """``value`` half up to ``figures`` significant figures as ``(mantissa, exponent)``.

    The mantissa keeps every figure, zeros included; zero is ``(0, 0)``.
    """
    exact = _exact(value)
    if exact == 0:
        return Decimal(0), 0
    exponent = exact.adjusted()
    rounded = round_places(value, figures - 1 - exponent)
    if rounded.adjusted() != exponent:
        # 9.995 to three figures is 10.0: the rounding carried into a new leading digit.
        exponent = rounded.adjusted()
        rounded = rounded.quantize(Decimal(1).scaleb(exponent - figures + 1))
    return rounded.scaleb(-exponent), exponent


def format_places(value: float | str | Fraction | Decimal, places: int) -> str:
    """``value`` to ``places`` decimals with the zeros a class writes: 3.999 is ``4.00``."""
    return format(round_places(value, places), "f")


# Two places: a sum of money to the cent.
CENT_PLACES = 2


def to_the_cent(value: float | str | Fraction | Decimal) -> Decimal:
    """``value`` to the cent, a 5 rounding up: every sum of money the app writes (a money
    reply, a recurring payment, a formal answer, a card) rounds by this one rule; 2.675 is
    2.68, never a binary float's 2.67."""
    return round_places(value, CENT_PLACES)


# ISO 4217 currencies with no minor unit, written whole (¥1,500, never ¥1,500.00), as the
# phone's Intl currency format writes them.
WHOLE_CURRENCIES = frozenset(
    {
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "ISK",
        "JPY",
        "KMF",
        "KRW",
        "PYG",
        "RWF",
        "UGX",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    }
)
# Their signs, where a card writes the sign and no code.
# ("¥" is not one: it is the yuan's sign too, which has cents; ``sign_currency``.)
WHOLE_CURRENCY_SIGNS = frozenset({"₩", "₫"})
_WHOLE_CURRENCY_WORDS = frozenset({"yen", "won", "dong"})


def minor_places(currency: str) -> int:
    """How many decimals ``currency`` (an ISO code, a sign or a name) is written to: 2, or
    0 for yen (JPY, "yen") and won."""
    name = currency.strip().strip("{}").removeprefix("\\text").strip("{} ")
    whole = (
        name.upper() in WHOLE_CURRENCIES
        or name in WHOLE_CURRENCY_SIGNS
        or name.casefold() in _WHOLE_CURRENCY_WORDS
    )
    return 0 if whole else CENT_PLACES


def sign_currency(sign: str, written_whole: bool) -> str:
    """The currency to write an amount after ``sign`` in: "¥" is yen (no cents) when the
    amount is written whole (¥1500) and the yuan's (cents kept) when it is not (¥7.50)."""
    if sign == "¥":
        return "JPY" if written_whole else "CNY"
    return sign


def money_amount(
    value: float | str | Fraction | Decimal, *, thousands: str = ",", currency: str = ""
) -> str:
    """A sum of money as every writer shows it (owner, 2026-12-02): to the cent, a 5 rounding
    up, its thousands grouped: 23,761.44, 300,000.00, 0.50; a currency with no minor unit
    whole (``currency`` "JPY": 1,500). ``thousands``: the mark between groups, ``"{,}"`` in
    TeX, where a bare comma is punctuation and spaces the digits."""
    places = minor_places(currency)
    rounded = round_places(value, places) + 0  # never "-0.00"
    whole, _, cents = f"{abs(rounded):.{places}f}".partition(".")
    grouped = f"{int(whole):,}".replace(",", thousands)
    return f"{'-' if rounded < 0 else ''}{grouped}{'.' if places else ''}{cents}"


def trim_zeros(text: str) -> str:
    """A written decimal without its trailing zeros: ``2.50`` is ``2.5``, ``3.0`` is ``3``."""
    return text.rstrip("0").rstrip(".") if "." in text else text


# "to three significant digits", "correct to 2 decimal places", "to the nearest tenth". On
# one line, its spaces horizontal, and an abbreviation's stop never the sentence's: "from t = 0
# to 1 s. F(t) = 5t^2 N." is one second, then a force (Gemini on #2489). The count follows a
# word that asks it ("to", "give", "with", "using", "I need"): "Give three significant
# figures" read as no precision put 8 L on a card asked 8.00 L, and "to the nearest kelvin"
# kept 298.15 K (STEM QA, 2026-12-17); "0.500 has three significant figures" asks none.
_H = r"[ \t]"
_STOP = rf"\.(?!{_H}+(?-i:[A-Z]))"
_LEAD = rf"to|in|correct{_H}+to|with|using|use|give|giving|keep|keeping|report|express|need|want"
_ROUNDING = re.compile(
    # A precision said beside a value, "9 g, one significant figure" or "(3 s.f.)", asks it too.
    rf"(?:\b(?:{_LEAD}){_H}+|[,(]{_H}*)(?:(?P<count>\d+|{count_word_pattern(low=1, high=12)}){_H}+"
    rf"(?:(?P<figures>significant{_H}+(?:figures?|digits?)|sig\.?{_H}*figs?|s(?:{_STOP})?{_H}?f\.?)"
    rf"|(?P<places>decimal{_H}+places?|d(?:{_STOP})?{_H}?p\.?))"
    rf"|the{_H}+nearest{_H}+(?P<nearest>whole{_H}+number|whole|integer|tenth|hundredth"
    rf"|thousandth|degrees?|kelvins?|percent(?:age{_H}+point)?|per{_H}+cent|unit"
    # Any other word is the unit's own name ("pound", "metre", "student"), never the first
    # of a longer unit: "cm²" is no centimetre, "m/s" no metre.
    rf"|(?P<named>[a-z]+)(?!{_H}*[\^/²³⁻]|{_H}+(?:per|squared|cubed)\b)))"
    r"(?![a-z])",
    re.I,
)
# The most significant figures or decimal places an answer is worked to; more is no
# precision a card keeps ("to 30 d.p." would ask Decimal for more digits than it holds).
MOST_DIGITS = 15
# The places of a nearest; a unit's nearest (a degree) is read apart (``nearest_unit``).
_NEAREST = {"tenth": 1, "hundredth": 2, "thousandth": 3}


def asked_rounding(text: str) -> tuple[int, int, tuple[int, int] | None]:
    """The precision ``text`` asks an answer to: (significant figures, decimal places, the
    span that asks), 0 and -1 for neither ("to 4 s.f." is (4, -1), "to the nearest tenth"
    is (0, 1)), in English or another app language (``rounding_asks``). Of several, the
    answer's, never the working's (``rounding_asks.answer_precision``). A nearest of a unit
    ("to the nearest degree") is no count of any card's places: (0, -1, its span), the unit
    read from the span (``nearest_unit``) and kept to that unit's cards by
    ``rounding_rule.for_card`` (h = 4.625 m beside the angle was carded 5 m; review of #3109)."""
    found = [*_english_roundings(text), *other_roundings(text)]
    # Figures or places said outright are the answer's, whatever else is "the nearest",
    # unless they are the working's, a constant's or an instrument's.
    outright = [ask for ask in found if not _named(text[slice(*ask[2])])]
    if any(may_be_the_answers(text, ask) for ask in outright):
        found = outright
    chosen = answer_precision(text, found)
    if chosen is None:
        return (0, -1, None)
    if nearest_unit(text[chosen[2][0] : chosen[2][1]]):
        return (0, -1, chosen[2])
    return chosen


def _is_a_unit(word: str, text: str) -> bool:
    """``word`` is a unit of measure, or what ``text`` counts ("20,000 students", "how many
    students")."""
    if number_word_value(word) is not None or _ROUND_NUMBER.fullmatch(word):
        return False
    try:
        get_unit_registry().parse_units(word)
        return True
    except (PintError, AttributeError, TypeError, ValueError):
        noun = re.escape(word.lower().removesuffix("s"))
        return (
            re.search(rf"(?:\d|\bhow{_H}+many|\bnumber{_H}+of){_H}+{noun}s?\b", text, re.I)
            is not None
        )


def _english_roundings(text: str) -> list[tuple[int, int, tuple[int, int]]]:
    found: list[tuple[int, int, tuple[int, int]]] = []
    for match in _ROUNDING.finditer(text):
        span = match.span()
        if match.group("named") and not _is_a_unit(match.group("named"), text):
            continue  # "to the nearest town" is a place, "to the nearest hundred" no unit
        if match.group("nearest"):
            found.append((0, _NEAREST.get(match.group("nearest").lower(), 0), span))
            continue
        said = match.group("count").lower()
        count = int(said) if said.isdigit() else number_word_value(said) or 0
        found.append((count, -1, span) if match.group("figures") else (0, count, span))
    return found


_ROUND_NUMBER = re.compile(r"(?:ten|hundred|thousand|million|billion)s?", re.IGNORECASE)
# The unit a nearest names: "to the nearest degree", "au degré près", "nearest kelvin".
_NEAREST_UNITS = {
    "degree": re.compile(r"\bdegrees?\b|grado|degré|grau", re.IGNORECASE),
    "kelvin": re.compile(r"kelvin", re.IGNORECASE),
    "percent": re.compile(r"percent|per[ \t]+cent|percentage", re.IGNORECASE),
}


def _named(said: str) -> str:
    match = _ROUNDING.search(said)
    return (match.group("named") or "").lower() if match is not None else ""


def nearest_unit(said: str) -> str:
    """The unit an asked nearest (``said``, the words that ask it) names: "degree",
    "kelvin", "percent", any other in the question's own word ("pound"), or "" for a place
    of any value (a tenth, a whole number)."""
    known = next((unit for unit, names in _NEAREST_UNITS.items() if names.search(said)), "")
    return known or _named(said)


def without_asked_rounding(text: str) -> str:
    """Remove recognized rounding instructions before reading numerical inputs."""
    return OTHER_ROUNDING.sub(" ", _ROUNDING.sub(" ", text))
