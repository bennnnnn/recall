# ruff: noqa: RUF001, RUF002 -- the module reads the fractions, powers and signs as cards write them.
"""A practice card's own working, held: every step of its arithmetic right, and a sum's
key the value that working reaches.

The STEM chat (2026-12-03/04) showed practice cards whose key no solver confirmed, each
explained by working whose arithmetic was wrong: "R = 25^2 × sin 80° ÷ 9.81 = 61.3 m"
(62.74; p-a#9), "9.81(0.6428 - 0.1149) = 5.35 m/s²" (5.18; p-a#32), "√392 ≈ 19.6 m/s"
(19.80; p-a#58), "P(2) = 2^3 - 4(2^2) + 2(2) + 7 = 7" (3; m-a#41), "s = ut + ½at² = 0 +
½(2)(5²) = 50 m" (25; p-a#91). The learner who worked each one out correctly was marked
wrong. So the explanation is read by the reply's own step checker (``working_check``): its
maths, and each equation it writes in plain words, set as maths for it, "½" as a half.

A card whose question asks for a value (its words hold numbers, its options are values) and
whose key the server did not confirm stands only on working that reaches the key; a card
the server answered another way stands only when its last line of arithmetic, checked,
comes to its key (two readings of the question, the card's own worked through). Options a
model lettered itself ("A) 918 J") are read, and shown, without the letters: the phone
letters none.
"""

from __future__ import annotations

import re
from typing import Any

from app.modules.chat.quiz_arithmetic import last_arithmetic
from app.modules.chat.quiz_values import Value, reached_option, read_value
from app.modules.chat.worked.tex_arithmetic import evaluate, plain_arithmetic
from app.modules.chat.worked.working_check import wrong_steps
from app.modules.chat.worked.working_numbers import rounds_to

_VULGAR = {
    "½": "\\frac{1}{2}",
    "⅓": "\\frac{1}{3}",
    "⅔": "\\frac{2}{3}",
    "¼": "\\frac{1}{4}",
    "¾": "\\frac{3}{4}",
    "⅕": "\\frac{1}{5}",
    "⅛": "\\frac{1}{8}",
}
_POWERS = {"²": "^2", "³": "^3", "π": "\\pi "}
# A plain equation's unit after its last number ("= 50 m"): set after the maths, as a
# card's working writes it, so the number reads alone.
_TRAILING_UNIT = re.compile(r"(?<=\d)(\s+[A-Za-zµΩ°%][\w/°^·()-]*)$")
_INLINE_MATHS = re.compile(r"(\$[^$]*\$)")
# Where an equation written in plain words ends: a line, a clause, a sentence.
_PIECE_END = re.compile(r"(\n|;|(?<=[.!?])\s+(?=[A-Z])|(?<=\d)\.\s+|,\s+(?=[A-Za-z])|:\s+)")
_DIGIT = re.compile(r"\d")
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?!\w)")
_DECIMAL = re.compile(r"[-+]?\d+\.\d+")
# A whole-number option this long may be a working's value rounded ("Round to the nearest
# dollar": $18,063 for 18,062.5); a shorter one is exact.
_WHOLE_FIGURES = 3
# A thousands separator inside a number: "15,400", "54 000", "18\\,000".
_GROUPED = re.compile(r"(?<=\d)(?:,|\\,|\{,\}| )(?=\d{3}(?!\d))")
# An option named by its letter as the pick: "so option C", "the answer is (B)", "Answer: D",
# "the correct option is C".
_PICKED = re.compile(
    r"(?:\b(?i:so|hence|thus|therefore),?\s++(?i:option|choice)\s*+"
    r"|\b(?i:answer|correct option|right option|correct choice)\s*+(?:(?i:is)\s*+)?"
    r"(?::\s*+)?(?:(?i:option)\s*+)?)\(?([A-H])\)?(?![\w'])"
)
_WHOLE = re.compile(r"[-+]?\d+")
# A unit's power, no value of the working's: "\\text{cm}^3", "m^{2}".
_UNIT_POWER = re.compile(r"(?<=[A-Za-z}])\^\{?-?\d+\}?")
_NUMBER_WHOLE = re.compile(r"-?\d+(?:\.\d+)?")
# A working's last value names an option that rounds to it when it shows this many figures.
_COARSE_FIGURES = 3
# A whole number this small in a line of arithmetic is a formula's own (2 in 2π, ½'s 2).
_CONSTANT = 12
# An option's own letter before it, as a model writes it: "A) ", "(B) ", "C. ", "D: ".
_OWN_LETTER = re.compile(r"^\s*\(?([A-H])[).:]\s+")


def _roots(maths: str) -> str:
    """A root sign as TeX's: "√392" is \\sqrt{392}, "√(2.0/50)" is \\sqrt{2.0/50}."""
    out, at = [], 0
    while (sign := maths.find("√", at)) >= 0:
        out.append(maths[at:sign])
        rest = maths[sign + 1 :]
        if rest.startswith("("):
            depth, end = 0, None
            for index, char in enumerate(rest):
                depth += {"(": 1, ")": -1}.get(char, 0)
                if depth == 0:
                    end = index
                    break
            if end is None:
                out.append("√")
                at = sign + 1
                continue
            out.append(f"\\sqrt{{{rest[1:end]}}}")
            at = sign + 2 + end
        else:
            number = re.match(r"\d+(?:\.\d+)?", rest)
            out.append(f"\\sqrt{{{number[0]}}}" if number else "√")
            at = sign + 1 + (number.end() if number else 0)
    out.append(maths[at:])
    return "".join(out)


def checkable(explanation: str) -> str:
    """The explanation as the step checker reads working: its fractions as numbers and each
    plain equation with numbers set as maths."""
    for glyph, fraction in _VULGAR.items():
        explanation = explanation.replace(glyph, fraction)
    explanation = _GROUPED.sub("", explanation)  # "15,400 J" is one number
    out: list[str] = []
    for chunk in _INLINE_MATHS.split(explanation):
        if chunk.startswith("$") or "=" not in chunk:
            out.append(chunk)
            continue
        for piece in _PIECE_END.split(chunk):
            body = piece.strip().rstrip(".")
            if "=" in body and _DIGIT.search(body) and not _PIECE_END.fullmatch(piece):
                lead = piece[: len(piece) - len(piece.lstrip())]
                trail = piece[len(lead) + len(body) :]
                unit = _TRAILING_UNIT.search(body)
                maths = body[: unit.start()] if unit else body
                for glyph, power in _POWERS.items():
                    maths = maths.replace(glyph, power)
                maths = _roots(maths)
                out.append(f"{lead}${maths}${unit[1] if unit else ''}{trail}")
            else:
                out.append(piece)
    return "".join(out)


def wrong_working(card: dict[str, Any]) -> bool:
    """A step of the card's explanation does not hold (``working_check``); the question's
    numbers are its givens, exact as written."""
    explanation, question = card.get("explanation"), card.get("question")
    if not isinstance(explanation, str):
        return False
    return bool(wrong_steps(checkable(explanation), question if isinstance(question, str) else ""))


def asks_a_value(card: dict[str, Any]) -> bool:
    """The card asks for a value worked out: its question holds numbers and each option is a
    value (``quiz_values.read_value``). A year asked of history, with no numbers in the
    question, is no sum to work."""
    question, options = card.get("question"), card.get("options")
    if not isinstance(question, str) or not _DIGIT.search(question):
        return False
    if not isinstance(options, list) or len(options) < 2:
        return False
    return all(isinstance(option, str) and read_value(option) is not None for option in options)


def _numbers(working: str) -> list[float]:
    """The numbers the working writes, in order, its thousands run together."""
    plain = _UNIT_POWER.sub("", _GROUPED.sub("", working)).replace("−", "-")
    return [float(found[0]) for found in _NUMBER.finditer(plain)]


def _ends_on(working: str, option: Value) -> bool:
    """The working's last equation ends on the option's exact value ("= \\frac{3}{4}" for
    "3/4", "= 2\\pi" for "2π"), read whole as a value."""
    tail = re.split(r"=|\\approx|≈", working.replace("$", " "))[-1]
    value = read_value(re.split(r"(?<!\d)\.(?!\d)|[;,]", tail)[0])
    return (
        value is not None
        and len(value.numbers) == len(option.numbers) == 1
        and abs(value.numbers[0] - option.numbers[0]) <= 1e-9 * max(1.0, abs(option.numbers[0]))
    )


def _writes(number: float, option: Value) -> bool:
    """``number`` is the option's one value: equal, or the option is it rounded to the places
    the option is written to ("6,078" for 6,077.5 when it has three figures or more). A
    working's coarser number names no finer option: "0.2" in "√(0.2/80)" is no rounding of
    an option of 0.157 (p-a#77), nor is 2.74 an option of 3."""
    if len(option.numbers) != 1:
        return False
    if abs(number - option.numbers[0]) <= 1e-9 * max(1.0, abs(number)):
        return True
    written = option.written[0]
    # Only a number written as one is rounded to: "3/4", "2*pi" or "sqrt(3)/2" are exact.
    whole = _WHOLE.fullmatch(written) and len(written.lstrip("-+")) >= _WHOLE_FIGURES
    if not (_DECIMAL.fullmatch(written) or whole):
        return False
    return rounds_to(number, written, noise=1e-12)


def _rounds_it(option: Value, written: str) -> bool:
    """The option's one value rounds to ``written``, a working's last value given to fewer
    places ("2π(0.2) ≈ 1.26 s" for an option of 1.257 s; "48π ≈ 151" for 150.80)."""
    if len(option.numbers) != 1 or not _NUMBER_WHOLE.fullmatch(written):
        return False
    figures = len(written.lstrip("-+").replace(".", "").lstrip("0"))
    return figures >= _COARSE_FIGURES and rounds_to(option.numbers[0], written, noise=1e-12)


def named_options(working: str, options: list[str]) -> set[int]:
    """The options whose one value the working writes; its last value names, too, the one
    option that rounds to it (``_rounds_it``)."""
    values = [read_value(option) for option in options]
    named = {
        index
        for number in _numbers(working)
        for index, value in enumerate(values)
        if value is not None and _writes(number, value)
    }
    written = _NUMBER.findall(_UNIT_POWER.sub("", _GROUPED.sub("", working)).replace("−", "-"))
    if written:
        coarse = [i for i, value in enumerate(values) if value and _rounds_it(value, written[-1])]
        if len(coarse) == 1:
            named.add(coarse[0])
    return named


def writes_option(card: dict[str, Any], working: str, index: int) -> bool:
    """The working writes option ``index``'s value; for an option of several values
    ("a₃₀ = 208, S₃₀ = 3195"), each of them, and no other option's all."""
    options = [str(option) for option in card.get("options") or []]
    if not 0 <= index < len(options):
        return False
    values = [read_value(option) for option in options]
    chosen = values[index]
    if chosen is None or len(chosen.numbers) == 1:
        named = index in named_options(working, options)
        return named or (chosen is not None and "=" in working and _ends_on(working, chosen))
    numbers = _numbers(working)
    whole = {
        i
        for i, value in enumerate(values)
        if value is not None
        and len(value.numbers) > 1
        and all(any(abs(n - v) <= 1e-9 * max(1.0, abs(v)) for n in numbers) for v in value.numbers)
    }
    return whole == {index}


def names_another(card: dict[str, Any]) -> bool:
    """The explanation names as its pick, by letter, an option that is not its key ("…=
    498.3. Recheck: the value is 498 J/(kg°C), so option C" under a card keyed A; p-b#48). A
    distractor it explains ("Option B is wrong: speed has no direction") is no pick."""
    explanation, key, options = card.get("explanation"), card.get("answer"), card.get("options")
    if not isinstance(explanation, str) or not isinstance(options, list):
        return False
    picked = {ord(found[1]) - ord("A") for found in _PICKED.finditer(explanation)}
    return any(index != key and index < len(options) for index in picked)


def checked_to(card: dict[str, Any], index: int, working: str) -> bool:
    """A line of arithmetic in the ``working``, right and from the question's own numbers or
    the working's earlier results, comes to option ``index``'s value: the key worked out, not
    restated. "T = 2π × 0.1 = 0.628 s" works from a 0.1 nothing gave (the period of 0.2 kg on
    80 N/m is 0.314 s)."""
    options, question = card.get("options"), card.get("question")
    if not isinstance(options, list) or not 0 <= index < len(options):
        return False
    text = checkable(working)
    found = last_arithmetic(text)
    option = read_value(str(options[index]))
    if found is None or option is None or len(option.numbers) != 1:
        return False
    value, stated, left, start = found
    if not rounds_to(value, stated, noise=1e-12) or not _writes(float(stated), option):
        return False
    given = _numbers(question if isinstance(question, str) else "")
    known = set(given) | set(_numbers(text[:start]))  # the lines before it
    # The sides before it on its own line: one from known numbers grounds the side after it
    # that has its value ("2π√(2/50) = 2π(0.2) = 1.257 s": 0.2 is √(2/50) worked out).
    line = text.replace("$", " ")[start:]
    sides = re.split(r"=|≈|\\approx", line[: max(line.rfind(left), 0)])
    for side in sides:
        plain = plain_arithmetic(side.strip()) if side.strip() else None
        worked = evaluate(plain) if plain is not None else None
        grounded = _grounded(side, known)
        if worked is not None and grounded:
            known |= set(_numbers(left)) if _same(worked, value) else set()
    return _grounded(left, known)


def _grounded(text: str, known: set[float]) -> bool:
    """Each number ``text`` writes is known, or a formula's own small whole number."""
    return all(n in known or (n.is_integer() and abs(n) <= _CONSTANT) for n in _numbers(text))


def _same(one: float, two: float) -> bool:
    return abs(one - two) <= 1e-9 * max(1.0, abs(one), abs(two))


def worked_to(card: dict[str, Any], index: int, working: str) -> bool:
    """The ``working`` works option ``index`` out: it holds an equation and writes the
    option's value, or, written as prose with no equation ("6 + 4 + 6 + 4 gives 20 cm",
    "one fifth of $50 is $10"), the last option value it writes is that one's. "The answer
    is 17.6 g." beside "= 13.2 g" works out none."""
    if "=" not in working:
        options = [str(option) for option in card.get("options") or []]
        return reached_option(working, options) == index
    return writes_option(card, working, index)


def unlettered(card: dict[str, Any]) -> dict[str, Any]:
    """The card with the letters a model put before its options taken off: "A) 918 J",
    "B) 1046 J", … each the letter of its place."""
    options = card.get("options")
    if not isinstance(options, list) or len(options) < 2:
        return card
    bare: list[str] = []
    for index, option in enumerate(options):
        found = _OWN_LETTER.match(option) if isinstance(option, str) else None
        if found is None or found[1] != chr(ord("A") + index) or not option[found.end() :].strip():
            return card
        bare.append(option[found.end() :])
    return {**card, "options": bare}
