"""Does the model's prose state the verified answer, a different one, or none?

The post-stream fence passes used to ask "is the verified text somewhere in the
reply?" with a substring test, so ``12.75`` was found inside ``112.75`` and
``12.755``, and a reply stating ``x = 7`` beside a verified ``x = 6`` hid the
verified card. This reads the values as numbers instead:

- ``same``: the reply's final value is the verified one (to the precision the
  verified answer was written at; ``x = 6.0`` and ``R = 35.31 m`` against
  ``35.3 m`` count).
- ``rounded``: the reply gives a coarser rounding of it (``12.8`` for ``12.75``; a
  measure to the precision it is written at, ``20 m/s`` for ``19.8 m/s``, while a bare
  whole number for 7/2 is another answer). The card is still shown; nothing is corrected.
- ``conflict``: the reply's final value is a different number, a different set
  of roots, or only some of them. The card is shown with a correction line.
- ``absent``: the reply states no final value at all.
- ``unknown``: the verified answer is not a plain number (an expression, an
  interval, a system); the callers keep their string checks for those.

Question sentences ("Want the maximum height too?") never count as a statement.
Pure text work: no SymPy, so it is safe after a solver timeout.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Literal

from app.services.stem.answer_fence import CHEMISTRY_NOTATION_LINE, answer_header_and_value
from app.services.stem.latex_markup import without_markup
from app.services.stem.school_rounding import round_places
from app.services.stem.workout import names_a_formula
from app.services.text.glyphs import SUBSCRIPT_DIGITS, SUPERSCRIPT_SIGNED
from app.services.text.md_fence_scan import Fence, map_fence_blocks

Verdict = Literal["same", "rounded", "conflict", "absent", "unknown"]


@dataclass(frozen=True)
class Number:
    value: Fraction
    places: int | None  # decimal places as written; None for an exact fraction
    unit: str = ""  # as written after the number, spacing removed ("kJ/mol", "m/s^2")


@dataclass(frozen=True)
class VerifiedValue:
    label: str | None
    numbers: tuple[Number, ...]


# --- Cleaning ------------------------------------------------------------------------------

_SUPERSCRIPTS = SUPERSCRIPT_SIGNED
_SUBSCRIPTS = SUBSCRIPT_DIGITS
_SUPERSCRIPT_RUN = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+")
# An ellipsis right after a number's digits, as plain text or LaTeX writes it.
TRAILING_DOTS = re.compile(r"(?<=\d)[ \t]*(?:…|\.\.\.|\\[lc]?dots(?![A-Za-z]))")


def _clean(text: str) -> str:
    """Prose or a TeX answer as plain text a number scanner can read.

    The TeX is written plain by the one converter subjects read questions with
    (``latex_markup.without_markup``), a line at a time so a long reply is read whole; this
    adds only what a number scanner needs beyond it (Unicode scripts and spaces, emphasis)."""
    out = text.replace("\r\n", "\n").replace("\u2212", "-").replace("\u2009", " ")
    out = out.replace("\u00a0", " ").replace("\u202f", " ")
    out = "\n".join(without_markup(line) for line in out.split("\n"))
    # "0.357142857…": the digits shown are the value; the dots only say it goes on.
    out = TRAILING_DOTS.sub("", out)
    out = _SUPERSCRIPT_RUN.sub(lambda match: "^" + match.group(0).translate(_SUPERSCRIPTS), out)
    out = out.translate(_SUBSCRIPTS)
    # Math delimiters and emphasis are presentation only.
    out = out.replace("$", " ").replace("**", " ").replace("__", " ").replace("`", " ")
    return out


# --- Reading numbers -------------------------------------------------------------------------

_NUMBER = re.compile(
    r"(?P<mant>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+|\.\d+)"
    r"(?:\s*(?:\u00d7|x|\*|·)\s*10\s*\^\s*\{?\s*(?P<exp>[-+]?\d+)\s*\}?|[eE](?P<eexp>[-+]?\d+))?"
)
_FILLER = re.compile(
    r"^(?:about|approximately|approx\.?|roughly|around|exactly|just|only|nearly|"
    r"almost|so|then|therefore|thus|hence)\s+",
    re.IGNORECASE,
)
# Units written as one letter (m, s, N, K, ...); any other lone letter is a variable.
_UNIT_LETTERS = frozenset("msghLNJWVAKCFTHMΩ")
# What may follow a final value (a unit, °, %, a closing mark); one letter per repeat, not 2^n.
_UNIT_TAIL = re.compile(r"(?:[A-Za-zµμΩ°%](?:\^-?\d+)?|[/·*]|\s|[()])*")
# A note in brackets after an Answer line's value ("(in the direction of the push)"), no number.
_TRAILING_NOTE = re.compile(r"(?<![ \t])[ \t]*\([^()\d\n]*\)[ \t]*$", re.MULTILINE)
# A value ends at punctuation or a joining word ("pH = 2 for a strong acid"); 1,500 is one.
# Its blanks open where their run does, or a separator a match's own blanks led to: a search
# from each blank of a long run read the rest of it again (quadratic, the regex scan of
# 2026-12-14).
VALUE_SEPARATORS = re.compile(
    r"(?:(?<!\s)\s*|(?<=\s))(?:,(?!\d{3}(?!\d))|;|\b(?:or|and|but|which|because|since|so|for|in|at|with|when|"
    r"if|as|from|after|before|on)\b)\s*"
)


def _to_number(mant: str, exp: str | None) -> Number:
    digits = mant.replace(",", "")
    decimal = Decimal(digits)
    if exp:
        decimal = decimal.scaleb(int(exp))
    exponent = decimal.as_tuple().exponent
    places = -exponent if isinstance(exponent, int) else 0
    return Number(Fraction(decimal), places)


def read_value(segment: str) -> list[Number] | None:
    """A segment that is one final value (``-2``, ``±3``, ``35.3 m``, ``12/2``), else None.

    An expression (``2x + 3``, ``0.15 * 85``, ``20^2``) is working, not a value.
    """
    text = segment.strip()
    for _ in range(3):
        text = _FILLER.sub("", text).strip()
    sign = 1
    both = False
    # "" is in every string: a segment that ends on "is:" or "$R =$" holds no value.
    if text and text[0] in "+-±":
        both = text[0] == "±"
        sign = -1 if text[0] == "-" else 1
        text = text[1:].lstrip()
    match = _NUMBER.match(text)
    if match is None:
        return None
    number = _to_number(match.group("mant"), match.group("exp") or match.group("eexp"))
    rest = text[match.end() :]
    fraction = re.match(r"\s*/\s*(\d+)(?![\d.])", rest)
    if fraction is not None and "." not in match.group("mant") and not match.group("exp"):
        denominator = int(fraction.group(1))
        if denominator == 0:
            return None
        number = Number(number.value / denominator, None)
        rest = rest[fraction.end() :]
    if rest[:1].isalpha() and not re.match(r"[A-Za-zµμΩ°%]{1,6}\b|[A-Za-z]+/", rest):
        return None  # 2x, 3pi: a coefficient, not a value
    tail = _UNIT_TAIL.match(rest)
    if tail is None or tail.end() != len(rest) or len(rest.split()) > 2:
        return None  # an expression, or words ("2 D elastic collision"), not a unit
    if re.search(r"[A-Za-z]\s*\^|\^\s*\(", rest) and not re.fullmatch(
        r"[\sA-Za-zµμΩ°%/·*()]*(?:\^-?\d+[\sA-Za-zµμΩ°%/·*()]*)*", rest
    ):
        return None
    variables = [w for w in rest.split() if len(w) == 1 and w.isalpha() and w not in _UNIT_LETTERS]
    if variables:
        return None  # "6 x", "55555 K a": a product with a variable, not a unit
    value = number.value * sign
    unit = _unit(rest)
    numbers = [Number(value, number.places, unit)]
    if both:
        numbers.append(Number(-value, number.places, unit))
    return numbers


def _unit(rest: str) -> str:
    unit = re.sub(r"\s+", "", rest).replace("·", "*").replace("µ", "u").replace("μ", "u")
    return unit.strip("()") if unit.count("(") != unit.count(")") else unit


# --- The verified answer -------------------------------------------------------------------

# A name for the value: x, pH, M(H2O), or one of a few Greek letters.
_GREEK = "\u0394\u03b8\u03bb\u03bc\u03c1\u03c3\u03c9\u03b1\u03b2\u03b3\u03c4\u03b7\u03c6\u03b5"
_LABEL = re.compile(rf"[A-Za-z{_GREEK}][A-Za-z0-9_{{}}()\[\]+\-]*")


def _normalize_label(label: str) -> str:
    """Spacing and TeX grouping go; case stays (M is molar mass, m is mass)."""
    return re.sub(r"[\s{}_\\]", "", label)


def read_verified_value(answer_body: str) -> VerifiedValue | None:
    """The verified answer as numbers, or None when it is not a plain value."""
    _headers, value = answer_header_and_value(answer_body)
    if not value or "\n" in value:
        return None
    text = _clean(value).replace("\u2248", "=")  # x ≈ 1.41421 is Newton's x = 1.41421
    # "≈ 53.1°, ≈ 59.5°": a value set to nothing is that value, rounded.
    parts = [part for part in _VALUE_PARTS.split(text) if part]
    label: str | None = None
    numbers: list[Number] = []
    for part in parts:
        right = part
        if "=" in part:
            left, _sep, right = part.partition("=")
            right = right.rsplit("=", 1)[-1]
            left = left.strip()
        if "=" in part and left:
            if not _LABEL.fullmatch(left.replace(" ", "")):
                return None
            this_label = _normalize_label(left)
            if label is not None and this_label != label:
                return None  # x = 2, y = 3: a system, not one value
            label = this_label
        read = read_value(right)
        if read is None:
            return None
        numbers.extend(read)
    if not numbers:
        return None
    return VerifiedValue(label, tuple(numbers))


# --- The prose -----------------------------------------------------------------------------

_MARKDOWN_HEADING = re.compile(r"^[ \t>]*#{1,6}[ \t]+(?P<title>.+?)[ \t#]*$")
_BOLD_HEADING = re.compile(
    r"^[ \t>]*(?:\*\*|__)(?P<title>[^*_\n]+?)(?:\*\*|__)[ \t]*:?[ \t]*(?P<rest>.*)$"
)
_PLAIN_HEADING = re.compile(
    r"^[ \t>]*(?P<title>given|required|find|formula|answer|final answer)[ \t]*:[ \t]*(?P<rest>.*)$",
    re.IGNORECASE,
)
# A heading is words ("Given", "Final answer") or a numbered step label; "**x = 7**" is not.
_HEADING_TITLE = re.compile(r"[A-Za-z][A-Za-z .()'\u2019-]{0,40}|\d+[.)][ \t]+[^=\n]{1,80}")
# Sections that hold the problem's inputs, never the reply's result (Find: an older Required).
_INPUT_TITLES = frozenset("given givens required find formula formulas known knowns".split())
_ANSWER_TITLES = frozenset({"answer", "final answer", "the answer", "result", "final result"})
_CONNECTIVE = re.compile(
    r"=|≈|~|\bis\b|\bare\b|\bequals\b|\bequal\s+to\b|\bgives\b|\byields\b|\bcomes\s+to\b|"
    r"\bworks\s+out\s+to\b|\bof\s+about\b|\bto\s+get\b|\bget\b|:",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?<!\d)[.!?](?=\s|$)|(?<=\d)[.!?](?=\s|$)|\n")
# A result without "=": the first number after its verb ("lands 70.6 m out", not "falls from 20 m").
_RESULT_STATEMENT = re.compile(
    r"\b(?:lands?|landed|travels?|travel(?:l)?ed|goes|went|reaches|reached|hits?|covers?|"
    r"covered|rises?|rose|takes?|took|lasts?|stops?|stopped|flies|flew|ends up|"
    r"comes to rest)\b(?P<between>[^.!?\n\d]{0,40}?)"
    r"(?P<value>[-+]?(?:\d+\.\d+|\d+))\s*(?P<unit>[A-Za-zµμΩ°%][A-Za-zµμΩ°%/^·*\d-]*)",
    re.IGNORECASE,
)


# Fences a client shows as ordinary text or math: what they say is prose too.
_READABLE_FENCE_LANGS = frozenset({"", "copy", "text", "plain", "math", "latex", "tex"})


def _without_fences(prose: str) -> str:
    """Drop data fences (graph JSON, cards); keep the body of a text or math fence."""

    def readable(fence: Fence, body: str) -> str:
        if fence.lang not in _READABLE_FENCE_LANGS:
            return "\n"
        return "\n" + body.rstrip("\n") + "\n"

    return map_fence_blocks(prose, readable)


def _pieces(text: str) -> list[str]:
    """Sentences and the line breaks between them, in order; joined they are ``text``."""
    out: list[str] = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        end = match.end()
        out.append(text[start:end])
        start = end
    out.append(text[start:])
    return out


def sentences(text: str) -> list[str]:
    """Sentences in order; a decimal point never ends one."""
    return [sentence for sentence in _pieces(text) if sentence.strip()]


def _asks(sentence: str) -> bool:
    text = sentence.rstrip(" \t\n*_~`$")
    # "Required: x = ?" names the unknown; it asks the reader nothing.
    return text.endswith("?") and re.search(r"=\s*\?$", text) is None


def plain_text(text: str) -> str:
    """``text`` (a card's value, a line of working) as plain text a number scanner reads."""
    return _clean(text)


def statement_text(prose: str) -> str:
    """The reply without fences and without its question sentences."""
    kept = [s for s in _pieces(_clean(_without_fences(prose))) if not _asks(s)]
    return "".join(kept)


def has_question(prose: str) -> bool:
    return any(_asks(s) for s in sentences(_clean(_without_fences(prose))))


def _segments_after(sentence: str, pattern: re.Pattern[str]) -> list[str]:
    """Text after each match up to the next connective or the sentence's end."""
    out: list[str] = []
    for match in pattern.finditer(sentence):
        rest = sentence[match.end() :]
        stop = _CONNECTIVE.search(rest)
        if stop is not None:
            rest = rest[: stop.start()]
        rest = re.split(r"[.!?](?=\s|$)", rest, maxsplit=1)[0]
        out.append(rest)
    return out


# The joins of a list of values: "53.1°, 59.5°, and 67.4°", "2 or 3"; 1,500 is one value.
# Where one of several values a line gives ends: "or", "and", ";", a comma before the next
# name. Blanks from where their run opens (quadratic from each of a long run, the regex scan of
# 2026-12-14).
_VALUE_PARTS = re.compile(r"(?<!\s)\s+or\s+|(?<!\s)\s+and\s+|;|,\s*(?=[A-Za-z]\s*=|=)")
# Where the next value of a chain opens: "x = 2 or y = 3", "x = 2, y = 3", "x = 2; …". Blanks
# from where their run opens (quadratic from each of a long run, the regex scan of 2026-12-14).
_NEXT_VALUE = re.compile(r"(?<!\s)\s+(?:or|and)\s+[A-Za-z]\s*=|,\s*[A-Za-z]\s*=|[;]")
_LIST_JOIN = re.compile(
    r"(?:(?<!\s)\s*|(?<=\s)),(?!\d{3}(?!\d))\s*(?:(?:and|or)\s+)?|(?<!\s)\s+(?:and|or)\s+"
)


def _listed_values(segment: str) -> list[Number]:
    """The value a statement sets and each value it goes on to list ("The angles are 53.1°,
    59.5°, and 67.4°"), up to the first item that is no value or ends the value ("2 cm for
    the base"). A list read only to its first item held a correct three-angle Answer to
    one of the card's three (review, #2523)."""
    values: list[Number] = []
    for item in _LIST_JOIN.split(segment):
        piece, *after = VALUE_SEPARATORS.split(item, maxsplit=1)
        read = read_value(piece)
        if not read:
            break
        values.extend(read)
        if after:
            break
    return values


def _label_values(sentence: str, label: str) -> list[Number]:
    """Values stated for ``label`` in one sentence: ``x = 2 or x = 3``, ``pH is 1.00``."""
    found: list[Number] = []
    pattern = re.compile(
        r"(?<![A-Za-z0-9_.^])" + r"\s*".join(map(re.escape, label)) + r"(?![A-Za-z0-9_])\s*"
        r"(?:=|≈|(?i:\bis\b|\bequals\b|\bof\b))"
    )
    for match in pattern.finditer(_label_comparable(sentence)):
        before = sentence[: match.start()].rstrip()
        if before and (before[-1].isdigit() or before[-1] in ")}]^*/·\u00d7"):
            continue  # "0.4 x = 0.8": a multiple of x, not a value for x
        rest = sentence[match.end() :]
        chain = _NEXT_VALUE.split(rest, maxsplit=1)[0]
        last = chain.rsplit("=", 1)[-1] if "=" in chain else chain
        value_text = VALUE_SEPARATORS.split(last, maxsplit=1)[0]
        value_text = re.split(r"[.!?](?=\s|$)", value_text, maxsplit=1)[0]
        read = read_value(value_text)
        if read is None:
            continue
        found.extend(read)
        # "x = 2 or 3": bare values that continue the same statement.
        tail = last[len(value_text) :]
        for extra in re.finditer(
            r"^\s*(?:,|\bor\b|\band\b)\s*([-+±]?\s*\d+(?:\.\d+)?)(?![\d.]*\s*=)", tail
        ):
            more = read_value(extra.group(1))
            if more:
                found.extend(more)
    return found


def _label_comparable(sentence: str) -> str:
    """Same length as ``sentence``: braces and subscript marks blanked for label matching."""
    return re.sub(r"[{}_\\]", " ", sentence)


def _connective_values(text: str) -> list[list[Number]]:
    """The values each connective in ``text`` sets, one list per statement, in order."""
    groups = [_listed_values(segment) for segment in _segments_after(text, _CONNECTIVE)]
    return [group for group in groups if group]


def _whole_list(line: str) -> list[Number]:
    """A line that is one value or a list of values ("53.1°, 59.5°, 67.4°"), else empty."""
    values: list[Number] = []
    for item in _LIST_JOIN.split(line):
        read = read_value(item)
        if not read:
            return []
        values.extend(read)
    return values


def _first_bare_value(region: str) -> list[Number]:
    for line in region.split("\n"):
        stripped = line.strip(" \t*_-•")
        if not stripped:
            continue
        listed = _whole_list(stripped)
        if listed:
            return listed
        # "R = 20.4 m" on the Answer line: the value after its last equals sign.
        if "=" in stripped:
            return read_value(stripped.rsplit("=", 1)[-1]) or []
        return []
    return []


def _heading(line: str) -> tuple[str, str] | None:
    """``(title, text after it on the line)`` when the line opens a section."""
    match = _MARKDOWN_HEADING.match(line) or _BOLD_HEADING.match(line) or _PLAIN_HEADING.match(line)
    if match is None:
        return None
    title = match.group("title").strip().rstrip(":").strip()
    if not _HEADING_TITLE.fullmatch(title) and not names_a_formula(title):
        return None
    return title.lower(), (match.groupdict().get("rest") or "").strip()


def answer_sections(prose: str) -> tuple[str, str | None]:
    """The reply without its input sections, and its last Answer section (None if none).

    Given / Required / Formula lines (or a formula's own heading) restate the problem
    (``v = 3 m/s``), never the reply's result. Text after a heading on its line stays.
    """
    body: list[str] = []
    region: list[str] | None = None
    in_answer = False
    skipping = False
    for line in _without_fences(prose).split("\n"):
        heading = _heading(line)
        if heading is None:
            if in_answer and region is not None:
                region.append(line)
            elif skipping and not line.strip():
                skipping = False  # a section's lines end at the blank line after them
            elif not skipping:
                body.append(line)
            continue
        title, rest = heading
        in_answer = title in _ANSWER_TITLES
        skipping = title in _INPUT_TITLES or names_a_formula(title)
        if in_answer:
            region = [rest] if rest else []
        elif rest:
            body.append(rest)
    return "\n".join(body), None if region is None else "\n".join(region)


def _labelled(text: str, label: str) -> tuple[list[Number], list[Number]]:
    per_sentence = [_label_values(sentence, label) for sentence in sentences(text)]
    stated = [values for values in per_sentence if values]
    if not stated:
        return [], []
    return stated[-1], [number for values in stated for number in values]


def _stated_values(prose: str, verified: VerifiedValue) -> tuple[list[Number], list[Number]]:
    """(final statement's values, every stated value) — empty when nothing is stated."""
    raw_body, raw_region = answer_sections(prose)
    body = statement_text(raw_body)
    region = statement_text(raw_region).strip() if raw_region is not None else None
    if region:
        region = _TRAILING_NOTE.sub("", region)
        if verified.label is not None:
            final, every = _labelled(region, verified.label)
            if final:
                return final, every
        connective = _connective_values(region.split("\n\n")[0])
        if connective:
            return connective[-1], [number for group in connective for number in group]
        bare = _first_bare_value(region)
        if bare:
            return bare, bare
    if verified.label is not None:
        # x = 6 in the working above an Answer heading the card itself follows.
        final, every = _labelled(body, verified.label)
        if final or region is not None:
            return final, every
        result = _result_statement(body, verified)
        return result, result
    if region is not None:
        return [], []  # an Answer heading that states nothing: nothing to compare
    for sentence in reversed(sentences(body)):
        groups = _connective_values(sentence)
        if groups:
            return groups[-1], [number for group in groups for number in group]
    result = _result_statement(body, verified)
    return (result, result) if result else ([], [])


def _result_statement(body: str, verified: VerifiedValue) -> list[Number]:
    """The last "lands about 70.6 m" in the reply, in a unit the verified answer uses."""
    units = {number.unit for number in verified.numbers if number.unit}
    if not units:
        return []  # a bare number in prose is too easy to misread as the result
    for sentence in reversed(sentences(body)):
        for match in reversed(list(_RESULT_STATEMENT.finditer(sentence))):
            if re.search(r"\bfrom\b", match.group("between"), re.IGNORECASE):
                continue
            read = read_value(f"{match.group('value')} {match.group('unit')}")
            if read and any(_in_one_unit(read[0], target) for target in verified.numbers):
                return read
    return []


# --- Comparing -----------------------------------------------------------------------------


Closeness = Literal["same", "rounded", "different", "incomparable"]
_GRADES: tuple[Closeness, ...] = ("same", "rounded", "different", "incomparable")
_PREFIXES = {"k": 3, "M": 6, "G": 9, "c": -2, "m": -3, "u": -6, "n": -9, "p": -12}


def _scaled(number: Number, power: int) -> Number:
    places = None if number.places is None else number.places - power
    return Number(number.value * Fraction(10) ** power, places, number.unit)


def _in_one_unit(stated: Number, verified: Number) -> tuple[Number, Number] | None:
    """Both values in one unit (55 kJ/mol against 5.5e4 J/mol), or None.

    A missing unit compares as written; units that differ by more than one SI
    prefix (cm^2 against m^2, °C against K) are not compared at all.
    """
    if not stated.unit or not verified.unit or stated.unit == verified.unit:
        return stated, verified
    for prefix, power in _PREFIXES.items():
        if "^" in stated.unit or "^" in verified.unit:
            break
        if stated.unit == prefix + verified.unit:
            return _scaled(stated, power), verified
        if verified.unit == prefix + stated.unit:
            return stated, _scaled(verified, power)
    return None


def _agree(a: Fraction, b: Fraction, places: int) -> bool:
    return round_places(a, places) == round_places(b, places)


def _closeness(stated: Number, verified: Number) -> Closeness:
    converted = _in_one_unit(stated, verified)
    if converted is None:
        return "incomparable"
    stated, verified = converted
    if stated.value == verified.value:
        return "same"
    if stated.places is None:
        # An exact fraction stated: the same only when the verified decimal is its rounding.
        if verified.places is None:
            return "different"
        return "same" if _agree(stated.value, verified.value, verified.places) else "different"
    if verified.places is not None and stated.places >= verified.places:
        # As precise as the verified answer (35.31 for 35.3): the same if it rounds to it.
        return "same" if _agree(stated.value, verified.value, verified.places) else "different"
    # Coarser is rounded (12.8 for 12.75, 0.33 for 1/3, 20 m/s for 19.8 m/s): a bare whole
    # number for 7/2 is another answer, a measure to the metre is that measure rounded.
    whole = stated.value.denominator == 1 and stated.places <= 0 and not stated.unit
    if whole and verified.value.denominator != 1:
        return "different"
    return "rounded" if _agree(stated.value, verified.value, stated.places) else "different"


def _best(number: Number, verified: tuple[Number, ...]) -> Closeness:
    return min((_closeness(number, target) for target in verified), key=_GRADES.index)


def match_values(stated: list[Number], verified: tuple[Number, ...]) -> Closeness:
    """Set equality of values, each matched within its written precision and unit."""
    if not stated:
        return "different"
    grades = [_best(number, verified) for number in stated]
    if all(grade == "incomparable" for grade in grades):
        return "incomparable"
    if "different" in grades:
        return "different"
    for target in verified:
        if all(_closeness(number, target) == "different" for number in stated):
            return "different"
    return "rounded" if "rounded" in grades else "same"


def stated_verdict(prose: str, answer_body: str) -> Verdict:
    """How the reply's own final value relates to the verified answer."""
    verified = read_verified_value(answer_body)
    if verified is None:
        return "unknown"
    final, every = _stated_values(prose, verified)
    if not final:
        return "absent"
    grade = match_values(final, verified.numbers)
    if grade == "incomparable":
        return "absent"  # 300 K against 26.85 °C: not something to correct
    if grade != "different":
        return grade
    # Only some roots in the last sentence, the rest stated just before it.
    if all(_best(number, verified.numbers) != "different" for number in final):
        overall = match_values(every, verified.numbers)
        if overall in {"same", "rounded"}:
            return overall
    return "conflict"


# What a value measures, by its unit: an angle, a length, an area or a volume. A length unit
# by its symbol or spelled out ("centimetres", "feet"); "in" is inches only where it ends the
# value ("12 in.", "12 in", "5 in^2", "3 in by 4 in"), never the preposition ("120 in degrees").
_LENGTH_WORDS = r"(?:milli|centi|kilo)?met(?:er|re)s?|inch(?:es)?|feet|foot|yards?|miles?|units?"
_INCHES = r"in(?=\.|\s*(?:[,;:)!?^\n]|$)|\s+(?:and|or|by|x)\b)"
# The symbols keep their case (0.5 M is a molarity); the words take any.
_LENGTHS = rf"(?:(?i:{_LENGTH_WORDS})|mm|cm|km|m|ft|yd|mi)(?![A-Za-z/])|{_INCHES}"
_MEASURED = re.compile(
    rf"(?<![\w.])\d+(?:\.\d+)?\s*(?:(?P<angle>°|(?i:degrees?)\b)|"
    rf"(?:(?P<square>(?i:square|sq)\.?)|(?P<cubic>(?i:cubic|cu)\.?))?\s*(?P<unit>{_LENGTHS})"
    rf"(?:\s*\^(?P<power>[23])|\s+(?P<named>(?i:squared|cubed))\b)?)"
)


def _measure_kind(match: re.Match[str]) -> str:
    """A length, or an area or a volume by its power: "cm^2", "square metres", "cubic cm",
    "ft squared". A volume read as a length ("125 cubic cm") faced a card of cm³ as a measure
    of another kind (review, #2523)."""
    if match["square"] or match["power"] == "2" or (match["named"] or "").lower() == "squared":
        return "area"
    if match["cubic"] or match["power"] == "3" or (match["named"] or "").lower() == "cubed":
        return "volume"
    return "length"


def _kinds(text: str) -> set[str]:
    """The kinds of measure ``text`` states values of; a temperature (°C) is none of them."""
    cleaned = _clean(text)
    found: set[str] = set()
    for match in _MEASURED.finditer(cleaned):
        if match["unit"]:
            found.add(_measure_kind(match))
        elif cleaned[match.end() : match.end() + 1] not in {"C", "F"}:
            found.add("angle")
    return found


def _outside_inputs(prose: str) -> str:
    """The reply's lines outside its Given, Required and Formula sections: its working and
    every Answer, a reply in parts' earlier ones too."""
    kept: list[str] = []
    skipping = False
    for line in _without_fences(prose).split("\n"):
        heading = _heading(line)
        if heading is not None:
            skipping = heading[0] in _INPUT_TITLES or names_a_formula(heading[0])
            if not skipping and heading[1]:
                kept.append(heading[1])
        elif skipping and not line.strip():
            # A section's lines end at the blank line after them, as in answer_sections.
            skipping = False
        elif not skipping:
            kept.append(line)
    return "\n".join(kept)


def answer_of_another_kind(prose: str, answer_body: str) -> bool:
    """The reply's Answer states values of a kind of measure the card holds none of, and the
    reply states none of the card's kind: a length under a card of angles. A card of the
    triangle's angles stood under an Answer that worked the angle bisector's length to
    3√65/2 cm (2026-11-21, Q7). A reply in parts with an Answer for each states the card's
    kind in one of them."""
    _headers, value = answer_header_and_value(answer_body)
    card = _kinds(value)
    _body, region = answer_sections(prose)
    answered = _kinds(statement_text(region)) if region is not None else set()
    stated = _kinds(statement_text(_outside_inputs(prose)))
    return bool(card) and bool(answered) and card.isdisjoint(answered | stated)


def asks_without_answering(prose: str, answer_body: str | None) -> bool | None:
    """True when the reply asks a question and states no result of its own.

    None when the verified answer is not a plain value, so the caller keeps its
    own string check for those.
    """
    if not answer_body or not has_question(prose):
        return False
    verdict = stated_verdict(prose, answer_body)
    if verdict == "unknown":
        return None
    return verdict == "absent"


def correction_line(answer_body: str) -> str:
    """One short line before the card when the prose states a different value. It names the
    answer, not the server's check: "The verified answer is" was an internal word on the
    student's screen (live, 2026-12-03)."""
    headers, value = answer_header_and_value(answer_body)
    if CHEMISTRY_NOTATION_LINE in headers:
        shown = value
    else:
        shown = f"${value}$"
    return f"The correct answer is {shown}."
