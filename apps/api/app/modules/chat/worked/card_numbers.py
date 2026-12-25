# ruff: noqa: RUF001, RUF002, RUF003 -- the module reads × and − as a card writes them.
"""Every answer card's number shown by the one rule (``services.stem.rounding_rule``), whoever
wrote the card: a subject's solver, the worked layout, the formal check or the model; a
chemistry solver's checked card and a gas law's are the exceptions (below).

A card that states plain values (``P = 109324.04\\,\\mathrm{Pa}``, ``x = 2 or x = -3``) has
each number written again by the rule, in the precision the question asks for. A card holding
one value the working above it reached unrounded shows the working's value rounded once: the
model's own "3 significant figures" made 109324.04 Pa a card of 1.09 × 10⁵ (the owner's chat,
2026-11-18). An expression, a fraction, a sum of money and a pH are left as written: a pH keeps
the decimals its data's figures give it. An exact value gains a decimal asked (``card_decimals``).

A chemistry solver's checked cards keep the significant figures of the question's data
(``chemistry.sig_figs``; owner, 2026-11-23); only a precision asked rounds them again here,
its notation's too (``card_chemistry``). The model's own unchecked card on a chemistry turn
takes the same rule from its subject (``card_precision``): "14.30 g" from 10.0 g of iron is
14.3 g (chemistry round, 2026-12-02).

A gas law is graded the same way whichever subject reads it (owner, 2026-12-03): physics'
checked card of one keeps the data's figures its solve read (``graded_figures``), never more
than the working above it knows, and a card in °C keeps the rule; the model's own card on a
gas-law turn takes them from its subject (``card_precision``).
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from typing import TYPE_CHECKING

from app.core.aio import settled_result
from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.finalize.request_sections import map_question_sections, worksheet_parts
from app.modules.chat.formal_lines import server_valued
from app.modules.chat.money_cards import is_money, money_to_the_cent
from app.modules.chat.worked.card_chemistry import asked_of_chemistry_card
from app.modules.chat.worked.card_decimals import with_asked_decimals
from app.modules.chat.worked.card_intervals import interval_cards
from app.modules.chat.worked.card_lists import known_value, listed_values
from app.modules.chat.worked.card_question import card_question
from app.modules.chat.worked.card_walk import answer_cards
from app.modules.chat.worked.card_working import (
    ROUNDED_TO,
    log_quantity,
    measured,
    unrounded,
    unrounded_each,
    worked_value,
)
from app.modules.chat.worked.card_zeros import working_zeros
from app.modules.chat.written_numbers import (
    WRITTEN_NUMBER,
    any_numbers,
    first_number,
    power_of,
    reply_writes_decimal_comma,
)
from app.services.solving import SubjectName, VerifiedSolveBlock
from app.services.stem.answer_check import (
    TRAILING_DOTS,
    Number,
    VerifiedValue,
    read_verified_value,
)
from app.services.stem.answer_fence import (
    CHEMISTRY_NOTATION_LINE,
    UNCHECKED_ANSWER_MARKER,
    VERIFIED_ANSWER_MARKER,
    answer_header_and_value,
)
from app.services.stem.question_form import asks_interval
from app.services.stem.rounding_rule import (
    PLACES,
    RULE,
    SMALL_BELOW,
    UNASKED,
    Precision,
    asked_precision,
    data_precision,
    for_card,
    number_latex,
    number_parts,
    without_form,
)
from app.services.stem.school_rounding import round_places, trim_zeros
from app.services.subjects.registry import subject_adapter

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

# Left as written: money, a decimal comma, a pH, pOH or pK.
_KEPT = re.compile(r"\\\$|[€£¥]|\{,\}|\bp(?:H|OH|K[ab]?)\b")
# A line that is a bold heading alone, in any language: "**Answer (b)**".
_BOLD_LINE = re.compile(r"\*\*[^*\n]+\*\*")


# A temperature in degrees Celsius or Fahrenheit, as a card's unit writes it.
_CELSIUS_UNIT = re.compile(r"°\s*[CF]|\\circ|deg[CF]|celsius|fahrenheit", re.IGNORECASE)
# A decimal comma between digits: "10,0 g", "25,0 °C".
_DECIMAL_COMMA = re.compile(r"\d,\d(?!\d{2})")
# A decimal comma a card may write bare: "0,154" (no thousands group starts with 0).
_ZERO_COMMA = re.compile(r"(?<![\d.,])0,\d")
# The last separator between digits: "1.234,5678" ends on its decimal comma, "1,234.5" on its
# decimal point.
_LAST_SEPARATOR = re.compile(r"\d([.,])\d(?!.*\d[.,]\d)")


def writes_a_decimal_comma(body: str, comma_language: bool) -> bool:
    """The card writes its value with a decimal comma, which no rule here reads: "M =
    0,154 mol/L" read as thousands lost its "0," and showed 154 mol/L (sofia#17). In a reply
    that writes decimal commas, a value whose last separator is a comma ("2,250 g",
    "1.234,5678 J") is one too."""
    _headers, value = answer_header_and_value(body)
    if _ZERO_COMMA.search(value):
        return True
    last = _LAST_SEPARATOR.search(value)
    return comma_language and last is not None and last.group(1) == ","


# How the model's own card of a value (its decimal places, its unit) rounds on the turn's
# subject; None for the rule's.
OwnPrecision = Callable[[float, int, str], Precision | None]


def _subject_precision(
    name: SubjectName | None, asked: Precision, question: str
) -> OwnPrecision | None:
    """The subject's rounding of the model's own cards, when the question asks for none."""
    # "To the correct number of significant figures" asks for the data's figures, which the
    # subject reads as when nothing is asked (review of #2706).
    # One asked of a unit ("to the nearest degree") leaves the other cards to it (``for_card``).
    if not asked.unit and without_form(asked) not in UNASKED:
        return None
    if name is None:
        return None
    fence = subject_adapter(name).fence
    if _DECIMAL_COMMA.search(question):
        return None  # "10,0 g": the subject reads no number written with a decimal comma
    return lambda value, places, unit: fence.card_precision(question, value, places, unit)


def _read_subject(state: FinalizeState) -> SubjectName | None:
    """The subject the turn's read names."""
    live = getattr(state.ctx, "live_read", None)
    decision = settled_result(live) if isinstance(live, asyncio.Future) else None
    return READ_SUBJECTS.get(getattr(decision, "subject", None) or "")


def format_card_numbers(state: FinalizeState) -> str:
    """The reply's cards by the rule: a worksheet's question by question, each by its own
    question and its own solve (a circle beside a chemistry question took its figures, and
    154 cm² was carded 150; 2026-12-25)."""
    if worksheet_parts(state):
        return map_question_sections(
            state,
            lambda body, part, block: _format_cards(
                state, body, part.text, block, block.subject if block is not None else None
            ),
        )
    verified = state.ctx.verified_subject
    # A follow-up that names no value is graded by the problem it continues (``card_question``).
    return _format_cards(
        state,
        state.text,
        card_question(state.ctx),
        verified,
        verified.subject if verified is not None else _read_subject(state),
    )


def _format_cards(
    state: FinalizeState,
    written: str,
    question: str,
    verified: VerifiedSolveBlock | None,
    subject: SubjectName | None,
) -> str:
    """The reply with each card's numbers by the rule (the module docstring). A solver that
    writes its cards to its subject's own precision (chemistry's significant figures of the
    data) keeps them, unless the question asks for another. A card the rule leaves as
    written keeps the zeros its working wrote (``card_zeros``)."""
    text = interval_cards(written) if asks_interval(question) else written
    asked = asked_precision(question)
    own = _subject_precision(subject, asked, question)
    # A gas law's checked card keeps its data's figures unasked (owner, 2026-12-03): 48.9
    # g/mol. Only the server's card: the model's own takes its subject's (``own``).
    graded = verified.graded_figures if verified is not None and without_form(asked) == RULE else 0
    checked = replace(Precision(figures=graded), power=asked.power) if graded else None
    # Only a physics solve says its data's figures; chemistry's checked card keeps its own
    # (``chemistry.sig_figs``), so the data's precision there is the rule's for every card.
    precision = data_precision(asked, verified.data_figures if verified is not None else 0)
    laid_out = getattr(state.ctx, "worked", None) is not None
    locale = getattr(getattr(state.ctx, "user", None), "locale", None)
    comma = reply_writes_decimal_comma(
        question, locale if isinstance(locale, str) else None, written
    )
    if verified is None or not verified.cards_keep_precision:
        shown = card_numbers(
            text, precision, model_cards=not laid_out, own=own, checked=checked, comma=comma
        )
        return shown if comma else working_zeros(shown, question, plain_numbers)
    # A photo read uncertainly unchecks the solver's card; it is still the solver's, and is
    # known by its numbers. The model's own card there takes its subject's rounding (``own``).
    unchecked: frozenset[str] = frozenset()
    if state.ctx.photo_uncertain is True:
        answers = (verified, *verified.question_parts)
        unchecked = frozenset(
            number for block in answers for number in any_numbers(block.canonical_answer or "")
        )
    shown = card_numbers(
        text, precision, keep_checked=True, solver_numbers=unchecked, own=own, comma=comma
    )
    return shown if comma else working_zeros(shown, question, plain_numbers)


def card_numbers(
    text: str,
    precision: Precision,
    *,
    keep_checked: bool = False,
    solver_numbers: frozenset[str] = frozenset(),
    model_cards: bool = True,
    own: OwnPrecision | None = None,
    checked: Precision | None = None,
    comma: bool = False,
) -> str:
    """``keep_checked``: a checked card keeps its solver's precision, taking one asked only
    when the working knows the value to it (2.4 is no 2.400). ``solver_numbers``: the solver's
    numbers, held by an unchecked card that is the solver's (a photo read uncertainly); the
    model's own takes ``own`` there, else the rule. ``model_cards``: the unchecked cards are
    the model's, not the layout's (``_written_digits``). ``own``: the subject's rounding of
    the model's unchecked cards (``_subject_precision``). ``checked``: a checked card's
    precision when none is asked (a gas law's data's figures). ``comma``: a card in a
    decimal-comma language that writes one is left as written."""
    changes: list[tuple[int, int, str]] = []
    asked = precision
    for card in answer_cards(text):
        fence = card.fence
        above, body = text[card.since_card : fence.start], card.body(text)
        if writes_a_decimal_comma(body, comma):
            continue
        precision = for_card(asked, answer_header_and_value(body)[1])
        unasked = without_form(precision) in UNASKED
        mine = own if unasked else None
        if not unasked and (chemistry := asked_of_chemistry_card(body, precision)) is not None:
            changes.append((fence.body_start, fence.body_end, chemistry))  # a precision asked
            continue
        decimals = with_asked_decimals(body, precision)
        if decimals != body:
            # An exact value keeps its form and gains the decimal asked (``card_decimals``).
            changes.append((fence.body_start, fence.body_end, decimals))
            continue
        # A sum of money to the cent: by the rule only (a precision asked wins), and never a
        # server's own value, which writes a price of a fraction of a cent as it is.
        ruled = without_form(precision) == RULE
        cents = money_to_the_cent(body) if ruled and not server_valued(above) else body
        if cents != body:
            changes.append((fence.body_start, fence.body_end, cents))
            continue
        if keep_checked and _solver_card(body, solver_numbers):
            # A form asked (scientific notation) is no precision: a checked card keeps its
            # data's figures, shown in the form (146 g is 1.46 x 10^2 g; review of #2716).
            if (ruled and not precision.power) or (
                not ruled and not _known_to(body, above, precision)
            ):
                continue
        graded = _graded(body, above, checked) if checked is not None else None
        if graded is not None:
            shown = _shown(body, above, graded, model=False)
            if shown is not None and shown != body:
                changes.append((fence.body_start, fence.body_end, shown))
            continue
        server = server_valued(above)
        card_precision = _own_precision(body, above, mine) if mine and not server else None
        if card_precision is not None:
            card_precision = replace(card_precision, power=precision.power)
        shown = _shown(
            body,
            above,
            card_precision or precision,
            model=model_cards and not server,
            own=None if server else mine,
        )
        if shown is not None and shown != body:
            changes.append((fence.body_start, fence.body_end, shown))
    for start, end, body in reversed(changes):
        text = text[:start] + body + text[end:]
    return text


def _graded(body: str, above: str, checked: Precision) -> Precision | None:
    """The data's figures for a checked card, never more than its working or the card itself
    knows (a card of 0.81 under no unrounded working is no 0.810); None for a card it leaves
    to the rule: the model's own, or a temperature in Celsius, a reading moved by a change
    whose figures are its places (review of #2743; chemistry's rule leaves one too)."""
    headers, _value = answer_header_and_value(body)
    read = read_verified_value(body)
    if VERIFIED_ANSWER_MARKER not in headers or read is None:
        return None
    numbers = [number for number in read.numbers if number.places is not None]
    if not numbers or any(_CELSIUS_UNIT.search(number.unit or "") for number in numbers):
        return None
    each = unrounded_each(numbers, above)
    figures = min(
        checked.figures
        if _exact_whole(worked or number)
        else _no_padding(checked, worked or number).figures
        for number, worked in zip(numbers, each, strict=True)
    )
    return replace(checked, figures=max(figures, 1))


def _exact_whole(number: Number) -> bool:
    """A checked whole number written bare: the rule writes a value it rounded with its places
    ("3.00") and only an exact one bare ("3"), so it knows every figure the data's ask (2.0 L
    at 300 K to 450 K is 3.0 L, live QA 2026-12-05)."""
    return number.places == 0 and number.value.denominator == 1


def _own_precision(body: str, above: str, own: OwnPrecision) -> Precision | None:
    """The subject's precision for a model's unchecked card of one value, worked out from the
    working's unrounded value when the card rounds it."""
    headers, value = answer_header_and_value(body)
    read = read_verified_value(body)
    if UNCHECKED_ANSWER_MARKER not in headers or read is None or len(read.numbers) != 1:
        return None
    if len(WRITTEN_NUMBER.findall(value)) > 1:
        return None  # several values, each its own (``_listed_precisions``)
    number = read.numbers[0]
    # A bare 11.78 under "pH = 11.778" is a pH (``card_working.log_quantity``).
    return _number_precision(number, unrounded(number, above), own, log_quantity(value, above))


def _number_precision(
    number: Number, worked: Number | None, own: OwnPrecision, quantity: str = ""
) -> Precision | None:
    """The subject's precision for one number of a model's unchecked card, each value of a
    card of several its own (0.411 mol and 0.371 mol from 10.0 g, 2026-12-02); never padded
    past the figures its working, or the card, knows: 58.4 g is no 58.40 g (review of #2706)."""
    if number.places is None:
        return None
    known = worked or number
    precision = own(float(known.value), max(number.places, 0), number.unit or quantity)
    return None if precision is None else _no_padding(precision, known)


def _no_padding(precision: Precision, number: Number) -> Precision:
    """``precision``, showing no more figures or places than ``number`` was written to."""
    places = number.places or 0
    if precision.places >= 0:
        return Precision(places=min(precision.places, max(places, 0)))
    written = len(round_places(number.value, places).as_tuple().digits)
    return Precision(figures=min(precision.figures, max(written, 1)))


def _solver_card(body: str, solver_numbers: frozenset[str]) -> bool:
    """Whether a card is the solver's: checked, or unchecked with a solver's value (the first
    number after its last "=": "0.1298" of "c_{2} = 0.1298\\,\\mathrm{mol/L}")."""
    headers, value = answer_header_and_value(body)
    if VERIFIED_ANSWER_MARKER in headers:
        return True
    found = first_number(value.rpartition("=")[2])
    return UNCHECKED_ANSWER_MARKER in headers and found is not None and found in solver_numbers


def cards_again(text: str, precision: Precision) -> list[tuple[str, str]] | None:
    """Every answer card of ``text`` again, its numbers in ``precision`` (of that card:
    ``for_card``), each with the Answer heading above it ("**Answer (b)**", "" for none): a
    precision-only follow-up ("1 digit") shows the cards of the reply before it once more.
    None when a card cannot show it honestly: a number known to fewer places or figures than
    asked (a card of 3.13 with no working above it is no 3.130), one the precision would show
    as no figure at all (0.0456 A to one place is no 0.0 A), or one the rule leaves as
    written (an expression, a fraction, a sum of money, a pH).
    """
    cards: list[tuple[str, str]] = []
    for card in answer_cards(text):
        fence = card.fence
        above, body = text[card.since_card : fence.start], card.body(text)
        held = for_card(precision, answer_header_and_value(body)[1])
        shown = _shown(body, above, held)
        if shown is None or not _known_to(body, above, held):
            return None
        whole = text[fence.start : fence.body_start] + shown + text[fence.body_end : fence.end]
        cards.append((_heading_above(above), whole.strip()))
    return cards or None


def _heading_above(above: str) -> str:
    """The heading right above a card, as written: "**Answer (b)**", "**Respuesta**"."""
    lines = [line for line in above.strip().split("\n") if line.strip()]
    return lines[-1].strip() if lines and _BOLD_LINE.fullmatch(lines[-1].strip()) else ""


def _known_to(body: str, above: str, precision: Precision) -> bool:
    """Each number the card shows is known to the precision asked: the working's value
    unrounded, or the card's own, has as many places or figures."""
    read = read_verified_value(body)
    if read is None:
        return False
    worked = unrounded(read.numbers[0], above) if len(read.numbers) == 1 else None
    known = [worked] if worked is not None else list(read.numbers)
    if precision.unrounded:
        return worked is not None
    if len(known) == 1 and _exactly_whole(known[0], above):
        return True  # T = 75 N, worked to 75 N: 75.0 N is no figure it lacks
    return all(_holds(number, precision) for number in known)


def _exactly_whole(card: Number, above: str) -> bool:
    """A whole card the working above it reached as the same whole number."""
    worked = worked_value(above)
    return (
        card.places == 0
        and worked is not None
        and worked.places == 0
        and worked.unit == card.unit
        and worked.value == card.value
    )


def _holds(number: Number, precision: Precision) -> bool:
    if number.places is None:
        return False
    if precision.places >= 0:
        shown = round_places(number.value, precision.places)
        return number.places >= precision.places and (shown != 0 or number.value == 0)
    # The digits the card knows: 4 × 10^1 knows one, though "40" reads as two (review).
    known = round_places(number.value, number.places).as_tuple().digits
    return len(known) >= precision.figures


def plain_numbers(body: str) -> tuple[list[str], str, VerifiedValue] | None:
    """A card's headers, its value line and the numbers in it, when the rule writes them
    again; None for a card left as written: several lines, chemistry notation, an
    expression, an exact fraction, a sum of money, a decimal comma or a pH."""
    headers, value = answer_header_and_value(body)
    if not value or "\n" in value or CHEMISTRY_NOTATION_LINE in headers or _KEPT.search(value):
        return None
    read = read_verified_value(body)
    if read is None or len(WRITTEN_NUMBER.findall(value)) != len(read.numbers):
        return None
    if any(number.places is None for number in read.numbers):
        return None  # an exact fraction
    if any(is_money(number.unit) for number in read.numbers):
        return None  # a sum of money, to the cent as written
    return headers, value, read


def _shown(
    body: str,
    above: str,
    precision: Precision,
    *,
    model: bool = True,
    own: OwnPrecision | None = None,
) -> str | None:
    """The card's body with its numbers by the rule, or None to leave it as written. ``own``:
    the subject's precision of each value of a model's unchecked card of several."""
    decimals = measured_fractions(body, precision)
    if decimals != body:
        return _shown(decimals, above, precision, model=model, own=own) or decimals
    plain = plain_numbers(body)
    if plain is None:
        return _listed_shown(body, above, precision, model=model, own=own)
    headers, value, read = plain
    numbers = list(read.numbers)
    written = list(WRITTEN_NUMBER.finditer(value))
    each = unrounded_each(numbers, above)
    pieces, at = [], 0
    unchecked = model and UNCHECKED_ANSWER_MARKER in headers
    several = own is not None and unchecked and len(numbers) > 1
    subjects = _each_own(numbers, each, own) if several and own else [None] * len(numbers)
    for match, number, worked, subject in zip(written, numbers, each, subjects, strict=True):
        known = worked or _known(match, value, above, unchecked=unchecked)
        shown_as = (
            replace(subject, power=precision.power)
            if subject is not None
            else precision
            if known is not None
            else _no_new_figures(match, number, precision, unchecked=unchecked, above=above)
        )
        # The sign stays where the card wrote it, before the match.
        pieces += [value[at : match.start()], _number_shown(match, known or number, shown_as)]
        at = _past_dots(value, match.end())
    shown = "".join([*pieces, value[at:]])
    return "\n".join([*headers, shown]) + ("\n" if body.endswith("\n") else "")


# A fraction of whole numbers a card writes: "7/9", "-23/9", "\frac{30}{7}". Never inside a
# unit's group ("m/s"), whose parts are letters.
_FRACTION = re.compile(
    r"(?:(?P<sign>[-−])\s*)?(?:\\d?frac\s*\{\s*(?P<top>\d+)\s*\}\s*\{\s*(?P<bottom>\d+)\s*\}"
    r"|(?<![\w./{])(?P<num>\d+)\s*/\s*(?P<den>\d+)(?![\w./]))"
    # A fraction that multiplies a symbol ("\frac{9}{2}\pi") is an exact expression.
    r"(?!\s*(?:\\(?:pi|sqrt|cdot|times)\b|[A-Za-z(]))"
)
_UNIT_RUN = re.compile(r"\\(?:mathrm|text|textrm)\s*\{([^{}]*)\}")


def measured_fractions(body: str, precision: Precision = RULE) -> str:
    """A card of a measured quantity with its numbers as fractions ("(7/9, −23/9) m/s") has
    each written as a decimal by the rule, which knows them exactly: a velocity is read to
    two places, never as ninths (textbook round, 2026-11-26). Only the model's own card: the
    server's exact form beside its decimal ("\\frac{110}{3} \\approx 36.67 cm") stays, and so
    does any card that already gives the decimal, a pure number (x = 1/3 is maths' exact
    answer) and money."""
    headers, value = answer_header_and_value(body)
    if precision.unrounded or UNCHECKED_ANSWER_MARKER not in headers or ROUNDED_TO.search(value):
        return body  # "the exact value" asks for the fraction
    units = [group for group in _UNIT_RUN.findall(value) if measured(group.replace("·", "*"))]
    if not value or not units or _KEPT.search(value) or _FRACTION.search(value) is None:
        return body

    def decimal(match: re.Match[str]) -> str:
        top, bottom = match["top"] or match["num"], match["bottom"] or match["den"]
        # A mixed number ("3\\frac{3}{4}", "3 3/4") is left as written: its fraction alone
        # read 30.75 m (review of #2604).
        whole_before = value[: match.start()].rstrip()[-1:].isdigit()
        if int(bottom) in (0, 1) or whole_before:
            return match[0]
        sign = "-" if match["sign"] else ""
        return sign + number_latex(Fraction(int(top), int(bottom)), precision)

    shown = _FRACTION.sub(decimal, value)
    return "\n".join([*headers, shown]) + ("\n" if body.endswith("\n") else "")


def _past_dots(value: str, at: int) -> int:
    """Past an ellipsis after a number's digits ("0.357142857\\ldots"): once the number is
    rounded it no longer goes on."""
    dots = TRAILING_DOTS.match(value, at)
    return dots.end() if dots is not None else at


# A decimal the working above a card writes.
_WORKED_DECIMAL = re.compile(r"(?<![\w.])\d+\.\d+")


def _written_digits(match: re.Match[str], *, unchecked: bool, above: str = "") -> str:
    """The card's number as known: a model's zeros after its last figure are no figures
    it knows, unless the working above wrote the value to more places ("8.6957" under a
    card of 8.70). "20.10 m/s" under a working of "v = 20.1 m/s" claimed a digit nothing
    worked out, and 21.65 m/s carded "21.70" (textbook round, 2026-11-26): such a card is
    read as 20.1, worked out again when the working can, never padded (#2591)."""
    written = match.group("number").replace(",", "")
    trimmed = trim_zeros(written) if "." in written else written
    if not unchecked or trimmed == written or power_of(match) is not None:
        return written
    places = len(written.partition(".")[2])
    shown = round_places(written, places)
    for worked in _WORKED_DECIMAL.findall(above):
        if len(worked.partition(".")[2]) > places and round_places(worked, places) == shown:
            return written
    return trimmed


def _known(
    match: re.Match[str], value: str, above: str, *, unchecked: bool = False
) -> Number | None:
    """The value a card's number rounds, as the working above it works it out
    (``card_lists.known_value``), when the card shows fewer places than the rule."""
    written = _written_digits(match, unchecked=unchecked, above=above)
    places = len(written.partition(".")[2])
    # A whole number ("120 N/m") claims no places to fill: working through rounded steps
    # (1/0.008333 is 120.0048) would pad it to 120.00 from a value no step knows exactly.
    if places == 0 or places >= PLACES or power_of(match) is not None:
        return None
    found = known_value(written, value[match.end() :], above, value[: match.start()])
    return None if found is None else Number(Fraction(repr(found)), None)


def _listed_shown(
    body: str,
    above: str,
    precision: Precision,
    *,
    model: bool = True,
    own: OwnPrecision | None = None,
) -> str | None:
    """A card of several values no single reading takes, each a number standing as a value: a
    vector's components ("(-9.0434 î + 8.6956 ĵ) m/s"), a magnitude, an angle and its
    direction. Each decimal number is written by the rule; a whole number, a script, a
    fraction's part, money and an expression are left as written (``listed_values``). ``own``:
    the subject's precision of each value, on a model's unchecked card of named values."""
    headers, value = answer_header_and_value(body)
    if not value or "\n" in value or CHEMISTRY_NOTATION_LINE in headers or _KEPT.search(value):
        return None
    bare = _without_label(value)
    if not listed_values(bare, named=bare != value):
        return None
    unchecked = model and UNCHECKED_ANSWER_MARKER in headers
    decimals = [
        match
        for match in WRITTEN_NUMBER.finditer(value)
        if "." in match.group("number") and power_of(match) is None
    ]
    subject = _listed_precisions(value, decimals, above, own) if own and unchecked else {}
    pieces, at = [], 0
    for match in decimals:
        number = match.group("number")
        read = Number(Fraction(Decimal(number.replace(",", ""))), len(number.partition(".")[2]))
        known = _known(match, value, above, unchecked=unchecked)
        worked, own_shown = subject.get(match.start(), (None, None))
        if own_shown is not None:
            shown_as, shown_number = replace(own_shown, power=precision.power), worked or read
        elif known is not None:
            shown_as, shown_number = precision, known
        else:
            shown_as = _no_new_figures(match, read, precision, unchecked=unchecked, above=above)
            shown_number = read
        pieces += [value[at : match.start()], _number_shown(match, shown_number, shown_as)]
        at = _past_dots(value, match.end())
    shown = "".join([*pieces, value[at:]])
    return "\n".join([*headers, shown]) + ("\n" if body.endswith("\n") else "")


def _listed_precisions(
    value: str, decimals: list[re.Match[str]], above: str, own: OwnPrecision
) -> dict[int, tuple[Number | None, Precision | None]]:
    """Each named value of a card of several, by where it starts: the working's value it
    rounds and the subject's precision for it, for every value or for none. Each is read with
    its own unit ("n_{Mg} = 0.41\\,\\mathrm{mol}"), or the next one's when the card writes it
    once at the end ("0.41, 0.37 mol"): 0.411 mol and 0.371 mol from 10.0 g (chemistry round
    2, m09)."""
    read: list[tuple[int, Number]] = []
    for match in decimals:
        after = _VALUE_END.search(value, match.end())
        piece = read_verified_value(value[match.start() : after.start() if after else None])
        if piece is not None and len(piece.numbers) == 1:
            read.append((match.start(), piece.numbers[0]))
    unit = ""
    for index in range(len(read) - 1, -1, -1):
        at, number = read[index]
        unit = number.unit or unit
        read[index] = (at, Number(number.value, number.places, unit))
    if not read or len(read) != len(decimals):
        return {}
    numbers = [number for _at, number in read]
    worked = unrounded_each(numbers, above)
    subjects = _each_own(numbers, worked, own)
    if not all(subjects):
        return {}
    return {
        at: (known, subject)
        for (at, _number), known, subject in zip(read, worked, subjects, strict=True)
    }


def _each_own(
    numbers: list[Number], worked: list[Number | None], own: OwnPrecision
) -> list[Precision | None]:
    """The subject's precision for each value of a model's card of several, all or none: one
    card is never shown at two precisions (review of #2743)."""
    each = [
        _number_precision(number, known, own) for number, known in zip(numbers, worked, strict=True)
    ]
    return each if all(each) else [None] * len(numbers)


# A card's name for its value before it: "\\vec{a} = ", "v_{3} = ". A name is short: its
# runs are bounded, so a run of underscores is no cubic backtrack (CI's slow-regex check).
_LABEL_RUN = 80
_LABEL = re.compile(
    rf"^[^=\d]{{0,{_LABEL_RUN}}}(?:_\{{?\w{{1,{_LABEL_RUN}}}\}}?[^=\d]{{0,{_LABEL_RUN}}})?=\s*"
)


_BETWEEN_VALUES = re.compile(r"([,;])")
# Where one value of a card of several ends: a comma or a semicolon, never TeX's thin space.
_VALUE_END = re.compile(r"(?<!\\)[,;]")


def _without_label(value: str) -> str:
    """The card's values without the names it gives them: "\\vec{a} = 0.298\\hat{i} m/s²"
    lists one vector, as its value alone does, and "\\bar{x} = 6.22222,\\quad \\text{median}
    = 6" a mean and a median (maths QA round 2: a statistics card kept 6.22222)."""
    pieces = _BETWEEN_VALUES.split(value)
    return "".join(
        piece if at % 2 else _LABEL.sub("", piece.lstrip(), count=1)
        for at, piece in enumerate(pieces)
    )


def _number_shown(match: re.Match[str], number: Number, precision: Precision) -> str:
    """The number by the rule; a whole number with no unit written in full stays whole at
    any size: 2^40 is 1099511627776, an exact answer, not 1.10 x 10^12 (review)."""
    if number.places == 0 and not number.unit and power_of(match) is None and not precision.power:
        return str(abs(int(number.value)))
    return number_latex(abs(number.value), precision)


def _figures(text: str) -> int:
    return len(text.replace(",", "").replace(".", "").lstrip("0")) or 1


def _no_new_figures(
    match: re.Match[str],
    number: Number,
    precision: Precision,
    *,
    unchecked: bool = False,
    above: str = "",
) -> Precision:
    """The card's own value, with no working to take it from: the rule shows no more figures
    than the card wrote, never a padded zero. A Kp of 1.2 x 10^-4 (two figures, from
    1.242 x 10^-4) as 1.20 x 10^-4 claimed a precision it never had, and a θ of 43.9° (from
    43.879°) as 43.90° a digit the true value contradicts (owner, 2026-11-25). A value the
    working knows, or one the card wrote to more places, is written by the rule."""
    if without_form(precision) != RULE:
        return precision
    mantissa, exponent = number_parts(abs(number.value), precision)
    digits = _written_digits(match, unchecked=unchecked, above=above)
    written = _figures(digits)
    if precision.power and "." not in digits:
        # Asked in scientific notation, 12800 has the figures 128 (8, never 8.00 × 10⁰).
        written = _figures(digits.rstrip("0") or "0")
    if _figures(mantissa) <= written:
        return precision
    # Places come only from a number written in full: "1.5 \times 10^{3}" has one place in
    # its mantissa, and 1500 none (review, #2591: it read 1500.0 J).
    if exponent is not None or power_of(match) is not None or abs(number.value) < SMALL_BELOW:
        return Precision(figures=written, power=precision.power)
    return Precision(places=len(digits.partition(".")[2]))
