# ruff: noqa: RUF001, RUF002 -- a card's minus is read as either sign a reply writes.
"""An unchecked answer card held to the working's last line above it.

A model that ends its working on an expression it never works out ("$\\text{total} = 5 +
20$", "$D = 4 - 12$") does that last sum in its head, and sometimes misses it: the card
said ``total = 37`` and ``D = -7`` (live, 2026-11-22), with the closing line repeating the
card's number. The working check (``working_check.wrong_steps``) reads only the
equalities the working writes, so that last step, from the expression to the card, was
never read.

The card is that step: its value must be the expression's. When it is not, and the
expression is the working's own (each of its numbers written in the question or earlier in
the reply, or the line restating the line before it with the same value), the card takes the expression's
value, written to the card's own places (the working ends unrounded, the card rounds
once), and every repeat of the wrong value after the card follows it, so the card and the
closing summary never disagree. When the expression is not held by the working, which of
the two slipped is unknown: the reply keeps both and a note names the step.

Only a card no solver checked, holding one value, is read; only when nothing but
headings stands between the working's last line and the card; and only when the line
names what the card does (or nothing). A whole card next to a fractional value (4 buses
for 3.75) is a count rounded as the question needs, never a slip.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.modules.chat.worked.card_walk import answer_cards
from app.modules.chat.worked.either_pi import on_pi_itself
from app.modules.chat.worked.new_quantity import counted_numbers, scaled_by_the_question
from app.modules.chat.worked.statement_sides import statement_parts, top_relations
from app.modules.chat.worked.tex_arithmetic import (
    INLINE_MATH,
    UNIT_GROUP,
    evaluate,
    is_unit_word,
    math_statements,
    pi_is_stated,
    plain_arithmetic,
)
from app.modules.chat.worked.working_check import (
    NAME,
    OPERATOR,
    slip,
    wrong_steps,
)
from app.modules.chat.worked.working_numbers import rounds_to, shown_like
from app.modules.chat.written_numbers import SIGNED_NUMBER, any_numbers
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER, answer_header_and_value
from app.services.text.md_fence_scan import iter_fences

# A line that is a bold heading alone: "**Answer**", "**Answer (b)**".
_BOLD_LINE = re.compile(r"\*\*[^*\n]+\*\*")
_UPRIGHT = re.compile(r"\\(?:text|mathrm|operatorname|textrm)\s*\{([^{}]*)\}")


@dataclass(frozen=True)
class CardSlip:
    """The card at ``body_start:body_end`` shows ``shown`` where its working makes ``value``."""

    body_start: int
    body_end: int
    expression: str
    shown: str
    value: float
    # The expression is the working's own, and the card is the reply's last: the text after
    # it is the closing summary, not another part's working.
    held: bool


def _name(tex: str) -> str:
    """A name as written, its upright wrapper and spaces off: ``\\text{total}`` is total."""
    return re.sub(r"[\s{}]", "", _UPRIGHT.sub(r"\1", tex))


def card_value(body: str) -> tuple[str, str, bool] | None:
    """An unchecked card's symbol (or ""), its one value's TeX, and whether it says "≈"."""
    headers, value = answer_header_and_value(body)
    if not value or "\n" in value or VERIFIED_ANSWER_MARKER in headers:
        return None
    value = value.strip("*$ ")
    # "P(X=3) = 0.25" relates P(X=3) and 0.25 (``top_relations``).
    # The card's own text: "x = \\boxed{12}" is set in place, wrapper and all.
    parts = statement_parts(value, 0, unwrap=False)[0]
    relations = [match.group() for match in top_relations(value)]
    if len(parts) > 2:
        return None
    symbol, number = (parts[0].strip(" *$"), parts[1].strip(" *$")) if relations else ("", value)
    return symbol, number, bool(relations) and relations[0] != "="


def without_closing_headings(above: str) -> str:
    """``above`` without the blank lines and bold headings at its end."""
    kept = above.split("\n")
    while kept and (not kept[-1].strip() or _BOLD_LINE.fullmatch(kept[-1].strip())):
        kept.pop()
    return "\n".join(kept)


def only_headings(between: str) -> bool:
    """Nothing but blank lines and bold headings between the working and the card."""
    return all(
        not line.strip() or _BOLD_LINE.fullmatch(line.strip()) for line in between.split("\n")
    )


def _held(statements: list[str], expression: str, value: float, earlier: str, name: str) -> bool:
    """The expression is the working's own: the line before it worked the same name to the
    same value ("D = 2^2 - 4(3)(1)" then "D = 4 - 12"), or each of its numbers is written
    earlier in the reply ("part = 20" before "5 + 20")."""
    if len(statements) >= 2 and name:
        before = statement_parts(statements[-2], 0)[0]
        last = plain_arithmetic(before[-1].strip())
        same = evaluate(last) if last is not None else None
        if (
            len(before) > 1
            and _name(before[0]) == name
            and same is not None
            and math.isclose(same, value, rel_tol=1e-9, abs_tol=1e-12)
        ):
            return True
    return _plain_number(expression) is None and any_numbers(expression) <= any_numbers(earlier)


def counted(value: float, shown: str) -> bool:
    """A whole card beside a fractional value: a count rounded up or down as asked."""
    plain = plain_arithmetic(shown)
    number = evaluate(plain) if plain is not None else None
    return (
        number is not None
        and number == int(number)
        and number in (math.floor(value), math.ceil(value))
        and value != int(value)
    )


def card_slips(text: str, question: str = "") -> list[CardSlip]:
    """Each unchecked card whose one value is not the working's last expression's; a
    number of the ``question`` is one the working holds."""
    found: list[CardSlip] = []
    cards = list(answer_cards(text))
    last_card = cards[-1].fence.start if cards else -1
    counts = counted_numbers(question)
    for answer in cards:
        fence, start = answer.fence, answer.since_fence
        above = text[start : fence.start]
        card = card_value(answer.body(text))
        # The headings right above the card ("**Answer for $D$**") are no working (review,
        # #2536): the working's last line is the last maths above them.
        lines = list(INLINE_MATH.finditer(without_closing_headings(above)))
        if card is None or not lines or not only_headings(above[lines[-1].end() :]):
            continue
        if not _own_line(above, lines[-1].start()):
            continue
        statements = list(math_statements(without_closing_headings(above)))
        if not statements:
            continue
        parts = statement_parts(statements[-1], 0)[0]
        expression_tex = parts[-1].strip()
        expression = plain_arithmetic(expression_tex)
        if expression is None or (
            len(parts) == 1 and OPERATOR.search(expression.lstrip("-+")) is None
        ):
            continue
        name = _name(parts[0]) if len(parts) > 1 else ""
        symbol, shown_tex, approximate = card
        if name and _name(symbol) != name and not (not symbol and NAME.fullmatch(name)):
            continue
        shown = plain_arithmetic(shown_tex)
        value = evaluate(expression)
        if shown is None or value is None or counted(value, shown_tex):
            continue
        if scaled_by_the_question(evaluate(shown) or 0.0, value, counts):
            continue  # a total or a share of the last line's value (``new_quantity``)
        compare_values = (
            len(parts) == 2 and bool(name) and _plain_number(expression_tex) is not None
        )
        step = slip(
            expression_tex,
            shown_tex,
            expression,
            shown,
            approximate,
            {},
            compare_values=compare_values,
        )
        if step is None or _right_on_pi_itself(
            expression_tex, shown_tex, expression, shown, approximate, compare_values=compare_values
        ):
            continue
        earlier = f"{question}\n{text[: start + lines[-1].start()]}"
        held = (
            fence.start == last_card
            and _plain_number(shown_tex) is not None
            and not wrong_steps(text)
            and _held(statements, expression_tex, value, earlier, name or _name(symbol))
        )
        found.append(
            CardSlip(fence.body_start, fence.body_end, expression_tex, shown_tex, step.value, held)
        )
    return found


def _right_on_pi_itself(
    expression_tex: str,
    shown_tex: str,
    expression: str,
    shown: str,
    approximate: bool,
    *,
    compare_values: bool,
) -> bool:
    """A card on a question's own π that is right on π itself: "π × 144 = 452.39" under
    "Use π = 3.14" is no slip (``either_pi``), nor 452.16 the other way."""
    again = on_pi_itself(
        lambda: slip(
            expression_tex,
            shown_tex,
            expression,
            shown,
            approximate,
            {},
            compare_values=compare_values,
        )
    )
    return again is None and pi_is_stated()


# A list marker or a space: what may stand before the working's last line on its line.
_LINE_LEAD = re.compile(r"[ \t]*(?:(?:[-*+]|\d{1,3}[.)])[ \t]+)?")
_SPACING = re.compile(r"\\[,;: !]|\s")


def _own_line(above: str, at: int) -> bool:
    """The working's last maths stands on a line of its own: "Divide $100$ by $2 + 3$" is a
    sentence that goes on to work more out (review, #2536)."""
    lead = above[above.rfind("\n", 0, at) + 1 : at]
    return _LINE_LEAD.fullmatch(lead) is not None


def _plain_number(shown: str) -> str | None:
    """The card's value when it is one plain number, a unit after it or none; never one in
    powers of ten, a fraction or a multiple of pi, whose leading digits are no value
    ("6 \\times 10^3", "7/2", "8\\pi": review, #2536)."""
    written = SIGNED_NUMBER.match(shown)
    if written is None:
        return None
    rest = _SPACING.sub("", UNIT_GROUP.sub("", shown[written.end() :]))
    return written.group(0) if not rest or (rest.isalpha() and is_unit_word(rest)) else None


def repeats(numbers: set[str]) -> re.Pattern[str]:
    """The card's wrong number written again in prose or maths, in any of its ``numbers``
    spellings ("1200", "1,200"), never inside another number."""
    spellings = sorted(numbers, key=len, reverse=True)
    sign = "[-−]" if any(number.startswith(("-", "−")) for number in spellings) else ""
    # A minus after a number, a bracket or a letter takes away ("4-7"); it is no sign.
    lead = r"(?<![\w.,)])" if sign else r"(?<![\d.,\-−])"
    digits = "|".join(re.escape(number.lstrip("-−")) for number in spellings)
    return re.compile(rf"{lead}{sign}(?:{digits})(?![\d]|[.,]\d)")


def held_cards(text: str, question: str = "") -> tuple[str, str | None]:
    """``text`` with each card its own working contradicts set to the working's value, and
    the wrong value said again after it set the same; a note for a slip whose side is
    unknown (the module docstring)."""
    note: str | None = None
    for found in reversed(card_slips(text, question)):
        if not found.held:
            right = shown_like(found.value, found.shown)
            note = note or (
                f"The working gives ${found.expression}$ and the answer card gives ${found.shown}$. "
                "I couldn't confirm the result."
                if _plain_number(found.expression) is not None
                else f"Check the answer: ${found.expression} = {right}$, not ${found.shown}$."
            )
            continue
        # The number alone, as the card wrote it: its unit stays, and is the prose's own.
        number = _plain_number(found.shown) or found.shown
        said = shown_like(found.value, number)
        body = text[found.body_start : found.body_end]
        at = body.rfind(found.shown)
        if at < 0:  # a value the card does not write as read: leave the card as written
            continue
        body = body[:at] + said + body[at + len(number) :]
        wrong = repeats({number, plain_arithmetic(number) or number})
        closing = closing_end(text, found.body_end)
        earlier = wrong.search(text[: found.body_start]) is not None
        tail = said_again(text[found.body_end : closing], wrong, said, dropped=earlier)
        text = text[: found.body_start] + body + tail + text[closing:]
    return text, note


def closing_end(text: str, after: int) -> int:
    """Where the closing lines after a card end: the next fence (a picture, a table's code,
    another card), or the reply's end."""
    later = [fence.start for fence in iter_fences(text) if fence.start >= after]
    return min(later, default=len(text))


# A line that is no sentence of the closing summary: a table row, a heading, a quote.
NOT_PROSE = ("|", "#", ">")


def said_again(closing: str, wrong: re.Pattern[str], said: str, *, dropped: bool) -> str:
    """The closing lines with the card's wrong value said as the right one. When the working
    also wrote that value (a given, a step), which mention is the card's is unknown, so the
    lines saying it go. A table row, a heading or a quote is left as written (review, #2536)."""
    lines: list[str] = []
    for line in closing.split("\n"):
        if line.lstrip().startswith(NOT_PROSE) or not wrong.search(line):
            lines.append(line)
        elif not dropped:
            lines.append(wrong.sub(said, line))
    return "\n".join(lines)


# A vector's component as working writes one: "-9.0435\hat{i}", "8.6957 \hat{j}".
# With no sign it opens where its blanks and its number's digits do, never inside a run of
# either: a search from each read the rest of the run again (quadratic, the regex scan of
# 2026-12-14), and the run's first finds every match a later one would.
_COMPONENT = re.compile(
    r"(?P<sign>[-+−]|(?<!\s))\s*(?<!\d)(?P<number>\d+(?:\.\d+)?)\s*\\hat\s*\{?\s*[ijk]\b"
)
# A number on a card, and whether an angle's mark follows it.
_CARD_NUMBER = re.compile(
    r"(?<![\w.^_{])(?P<number>\d+(?:\.\d+)?)"
    r"(?P<angle>\s*(?:\\[,; ]\s*)?(?:\^\s*\{?\s*\\circ|°|\\degree\b))?"
)
# A script's or a unit's power, whose digits are no value: "s^{-1}", "m^2", "h^{-1}".
_SCRIPT = re.compile(r"[\^_]\s*(?:\{[^{}]*\}|[-−]?\d+)")
# A unit written in a group after a value: "\,\mathrm{m/s}".
_UNIT_AFTER = re.compile(r"\s*(?:\\[,; ]\s*)?\\(?:mathrm|text)\s*\{([^{}]*)\}")


def _unscripted(value: str) -> str:
    """``value`` with every script and power blanked, each character kept in place."""
    return _SCRIPT.sub(lambda found: " " * len(found.group()), value)


def _unit_at(value: str, at: int) -> str | None:
    found = _UNIT_AFTER.match(value, at)
    return None if found is None else re.sub(r"\s", "", found.group(1))


def _last_vector(above: str) -> list[float] | None:
    """The components the working's last line of vector maths reaches, unrounded."""
    for line in reversed(INLINE_MATH.findall(above)):
        side = statement_parts(line, 0)[0][-1]
        found = [
            float(match["number"]) * (-1 if match["sign"] in ("-", "−") else 1)
            for match in _COMPONENT.finditer(side)
        ]
        if len(found) >= 2:
            return found
    return None


# A float's own noise in a component or size worked from a card's numbers.
_NOISE = 1e-12

# A moment's unit on a card: N·m, N m, Nm, N\cdot m, N·cm.
_MOMENT_UNIT = re.compile(r"\bN\s*(?:·|⋅|\\cdot|\{\\cdot\}|\\,|\\ |\s)?\s*c?m\b")
# The sense a card says a moment turns in, with the brackets or words around it:
# "(clockwise)", "\text{ anticlockwise}", "counter-clockwise".
_SENSE_WORD = r"\(?\s*(?:(?:anti|counter)[\s-]?)?clockwise\s*\)?"
# The sense of turning a card claims, as a group of its own ("\ \text{clockwise}",
# "\text{ anticlockwise}") or as words inside the unit's group or after it ("\text{N·m
# (clockwise)}", "(clockwise)"). A group of its own goes whole, with the space before it;
# words inside a group go and the group stays closed (review of #2604).
# Each opens where its run of blanks and TeX spaces does (``_COMPONENT``).
_SENSE_GROUP = re.compile(
    rf"(?<!\s)(?<!\\[,; ])(?!(?<=\\) )(?:\s|\\[,; ])*\\text\s*\{{\s*{_SENSE_WORD}\s*\}}",
    re.IGNORECASE,
)
_SENSE = re.compile(rf"(?:(?<!\s)\s*+|(?<=\s)(?!\s)){_SENSE_WORD}", re.IGNORECASE)
# What a card's value may not end on once its sense is gone: a TeX space or a comma.
_LEFT_OVER = re.compile(r"(?<![\s,])(?<!\\[,; ])(?!(?<=\\)[ ,;])(?:\s|\\[,; ]|\\$|,)+$")


def without_unbacked_senses(text: str) -> str:
    """Each unchecked moment card without the sense of turning it claims. No solver read
    the picture, so whether it turns clockwise is the model's guess, and it guessed wrong
    in three of four (textbook round, 2026-11-26: two downward forces left of Q, carded
    "2.05 N·m (clockwise)"). The working above says why it turns as it does; the card
    claims only the size the arithmetic gives."""
    for answer in reversed(list(answer_cards(text))):
        body = answer.body(text)
        headers, value = answer_header_and_value(body)
        if VERIFIED_ANSWER_MARKER in headers or not _MOMENT_UNIT.search(value):
            continue
        bare = _LEFT_OVER.sub("", _SENSE.sub("", _SENSE_GROUP.sub("", value)))
        if bare != value and any(character.isdigit() for character in bare):
            at = answer.fence.body_start + body.rfind(value)
            text = f"{text[:at]}{bare}{text[at + len(value) :]}"
    return text


# A card's words or marks naming a value the size of a vector: "|v| =", "\\lvert", "magnitude".
_SIZE_NAMED = re.compile(
    r"\||\\[lr]?vert|\\[lr]Vert|\b(?:magnitude|size|speed|resultant|modulus)\b", re.IGNORECASE
)
# A vector written whole on the card: "î", "\\hat{i}", a column.
_VECTOR_FORM = re.compile(r"\\hat|[îĵ]|k\u0302|\\begin\{[pb]matrix\}")


def _states_the_size(value: str, start: int, end: int) -> bool:
    """The number at ``start`` is the vector's size: named so ("|v| = ", "magnitude"), or the
    one scalar after components the card writes as bare numbers ("-9.04 m/s, 8.70 m/s,
    12.30 m/s"). After a vector written whole, a number with no such name may be another
    quantity: "(3î + 4ĵ) m, 7 m" walked 7 m and moved 5 (review of #2604)."""
    if _SIZE_NAMED.search(value, end, start) is not None:
        return True
    return _VECTOR_FORM.search(value) is None


def _said_again_with_unit(closing: str, shown: str, said: str, unit: str) -> str:
    """The closing lines with the wrong size said as the right one, only where its unit follows
    it: "after 7 s" is no 7 m (review of #2604)."""
    spellings = {shown, shown.rstrip("0").rstrip(".") if "." in shown else shown}
    digits = "|".join(re.escape(number) for number in sorted(spellings, key=len, reverse=True))
    letters = re.escape(unit)
    pattern = re.compile(
        rf"(?<![\d.,])(?:{digits})(?![\d]|[.,]\d)(?=\s*(?:\$|\\[,; ])?\s*(?:\\(?:mathrm|text)\s*\{{)?\s*{letters})"
    )
    return pattern.sub(said, closing)


def held_vector_sizes(text: str) -> str:
    """Each unchecked card that lists a vector's components, as the working reached them,
    then its size, with the size the components give: "−9.04 m/s, 8.70 m/s, 12.30 m/s"
    under a working of −9.0435 î + 8.6957 ĵ is 12.55 m/s (textbook round, 2026-11-26: no
    working line wrote the size, so no check read it). Only a number the card states as the
    size (``_states_the_size``); said again after the card with its unit, it follows."""
    for answer in reversed(list(answer_cards(text))):
        body = answer.body(text)
        headers, value = answer_header_and_value(body)
        components = _last_vector(text[answer.since_card : answer.fence.start])
        if VERIFIED_ANSWER_MARKER in headers or not value or components is None:
            continue
        plain = _unscripted(value)
        numbers = [match for match in _CARD_NUMBER.finditer(plain) if not match["angle"]]
        count = len(components)
        listed = zip(components, numbers, strict=False)
        # By size: the card writes each component's sign apart from its digits, and a size
        # is the same whatever the signs.
        if len(numbers) != count + 1 or not all(
            rounds_to(abs(c), m["number"], noise=_NOISE) for c, m in listed
        ):
            continue
        # The size carries the components' unit: "12.30 m/s" after "-9.04 m/s, 8.70 m/s",
        # or after "(-9.04 î + 8.70 ĵ) m/s"; a number with no unit of theirs is no size.
        size_unit = _unit_at(plain, numbers[count].end())
        units = [unit for m in numbers[:count] if (unit := _unit_at(plain, m.end()))]
        their = (
            units[-1] if units else _unit_at(plain, plain.find(")", numbers[count - 1].end()) + 1)
        )
        if size_unit is None or size_unit != their:
            continue
        if not _states_the_size(plain, numbers[count].start(), numbers[count - 1].end()):
            continue
        size = math.sqrt(sum(component**2 for component in components))
        shown = numbers[count]["number"]
        # Within the card's rounding of the size: 12.60 for 12.546 is a slip, not a rounding
        # (u4-11 again, round 2 of #2604: a 0.5% allowance let it stand).
        if rounds_to(size, shown, noise=_NOISE):  # a size, never negative
            continue
        at = answer.fence.body_start + body.rfind(value) + numbers[count].start()
        if text[at : at + len(shown)] != shown:
            continue
        said = shown_like(size, shown)
        closing = closing_end(text, answer.fence.body_end)
        tail = _said_again_with_unit(text[answer.fence.body_end : closing], shown, said, size_unit)
        text = f"{text[:at]}{said}{text[at + len(shown) : answer.fence.body_end]}{tail}{text[closing:]}"
    return text
