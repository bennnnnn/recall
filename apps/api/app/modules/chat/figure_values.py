# ruff: noqa: RUF001, RUF003 -- replies write × in their working.
"""Whether a figure's labelled values are the ones the reply works with.

A figure is drawn from the conversation's problem as the user wrote it (``figure_turn``),
beside the reply. After a follow-up changes the problem, the reply works with the new values
and the figure can still show the old ones: a triangle labelled 3 cm and 4 cm under a
Pythagoras check of the doubled 6 cm and 8 cm legs, a projectile landing at R = 3 m under an
explanation of the range doubled to 6 m, a 2.02 s fall at g = 9.81 under a reply's 2 s at
g = 10 (QA, 2026-12-17). A picture that contradicts the words beside it teaches the wrong
problem; no picture is better.

So the values a figure labels with a unit ("3 cm", "R = 3 m") are held to the values this
reply states (outside its pictures), each compared at the coarser of the two roundings (half
its last place: 2.02 s is the reply's "2.0 s"):

- of a unit the reply states, at least one of the figure's must be one of the reply's values
  of that unit, or the user's own line's: a figure may add a value the reply never wrote (a
  resultant's 4 m beside 6 m and 2 m), never show only others;
- a value the figure names ("R = 3 m") must be the value this reply gives that name, when it
  gives one;
- a value within a few percent of one the reply states, and equal to none, is the same
  quantity read another way (10.4 m at g = 9.81 for the reply's 10.0 m at g = 10).

A reply that states no value of a figure's unit holds that figure to nothing: a new problem
written in words, or an explanation, keeps its picture. A follow-up that changes the problem
is held by ``figure_turn`` (only the rewritten problem is drawn). Labels without a unit (a
vertex's "A", an angle's "θ") hold nothing. Pure: no IO; every pattern reads its text once.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator, Sequence
from typing import Any

from app.services.law_binding.units import SI_PREFIXES
from app.services.stem.latex_markup import GREEK_LETTERS
from app.services.text.md_fence_scan import iter_fences

# The keys whose strings label a picture (``figure_turn`` reads them too).
_LABEL_KEYS = frozenset({"label", "labels"})
# A value and its unit, as a label or a reply writes it once its TeX is plain: "3 cm",
# "R = 6 × 1 = 6 m", "d_o = 30 cm", "10.10 m". A name, when written, is the one before the
# chain's first "="; the value is the chain's last number.
_UNIT = r"(?:[A-Za-zµΩ°][A-Za-z/µΩ°²³]*(?:\^?-?\d)?(?:/[A-Za-z]+(?:\^?\d)?)?)"
# A number as a reply writes it: "3.5", a decimal comma "3,5" (fr, es, pt, ru, tr), and a
# thousands group "1,000", which a decimal comma never is (three digits after it).
_NUMBER = r"-?(?:\d{1,3}(?:,\d{3})+(?![\d,])|\d+(?:[.,]\d+)?)"
_THOUSANDS = re.compile(r"-?\d{1,3}(?:,\d{3})+")
_VALUE = re.compile(rf"(?<![\w.,])({_NUMBER})[ \t]*({_UNIT})(?![\w])")
_NAME = r"[A-Za-z](?:_\{?\w+\}?|[\u2080-\u209c\u1d62-\u1d6a])?"
# "name =": where a statement's chain starts. Its value is the number with a unit that
# follows the "=" or one of the chain's later ones on the same line (``_statements``).
_NAME_EQUALS = re.compile(rf"(?<![A-Za-z0-9])(?P<name>{_NAME})[ \t]*=")
_VALUE_HERE = re.compile(rf"[ \t]*(?P<value>{_NUMBER})[ \t]*(?P<unit>{_UNIT})(?![\w])")
_CHAIN_END = re.compile(r"[\n$]")
# A name that opens another statement, not a term of this chain's working: one written after
# words or a comma ("… with F_1 = 3 N"), never after an operator or a bracket ("= F_1 + F_2 =
# 5 N" is still R's chain).
_OPERATORS = frozenset("-+−×*/^·√=([{")
# TeX made plain: "\mathrm{cm}" is "cm", "\," a space, "\times" a times; "$" dropped.
_TEX_LETTER = re.compile(r"\\([A-Za-z]+)")
_TEX_WORD = re.compile(r"\\(?:mathrm|text|operatorname|textrm)\s*\{([^{}]*)\}")
_TEX_SPACE = re.compile(r"\\[,;:! ]|~")
# A unit spelled out is its symbol: "20 metres" is "20 m".
_UNIT_WORDS = {
    "metres": "m",
    "metre": "m",
    "meters": "m",
    "meter": "m",
    "centimetres": "cm",
    "centimetre": "cm",
    "centimeters": "cm",
    "centimeter": "cm",
    "seconds": "s",
    "second": "s",
    "kilograms": "kg",
    "kilogram": "kg",
}
_UNIT_WORD = re.compile(rf"(?<=\d)[ \t]*({'|'.join(_UNIT_WORDS)})\b", re.IGNORECASE)
_SUBSCRIPTS = str.maketrans(
    {"ₒ": "o", "ᵢ": "i", "ₐ": "a", "ₑ": "e", "ₓ": "x", "₀": "0", "₁": "1", "₂": "2"}
)


Value = tuple[float, float, str]  # the value, half its last place, its unit


# Keep the written precision when comparing the same dimension at different
# scales. A closed set avoids interpreting arbitrary prose as unit symbols.
_SCALED = {
    prefix + symbol + suffix: (symbol + suffix, 10.0 ** (power * exponent))
    for prefix, (_, power) in SI_PREFIXES.items()
    for symbol in ("m", "s", "g", "L", "A", "V", "Ω", "W", "J", "N", "C", "F", "Hz", "Pa", "T")
    for suffix, exponent in (("", 1), ("²", 2), ("³", 3))
    if not suffix or symbol == "m"
}


def _scaled(value: float, place: float, unit: str) -> Value:
    symbol, scale = _SCALED.get(unit, (unit, 1.0))
    return value * scale, place * scale, symbol


def contradicts_the_reply(fence: str, reply: str, line: str) -> bool:
    """The figure ``fence`` labels values the reply works without (the module docstring)."""
    labels = [
        value for label in fence_labels(fence_spec(fence)) for value in _label_values(_plain(label))
    ]
    if not labels:
        return False
    said = _plain(_words(reply))
    stated, own = _values(said), _values(_plain(line))
    named = {(name, unit): (value, place) for name, value, place, unit in _statements(said)}
    labels = [(name, *_scaled(value, place, unit)) for name, value, place, unit in labels]
    stated = [_scaled(*v) for v in stated]
    own = [_scaled(*v) for v in own]
    named = {
        (name, symbol): (v, p)
        for (name, unit), pair in named.items()
        for v, p, symbol in [_scaled(*pair, unit)]
    }
    for unit in {unit for _name, _value, _place, unit in labels}:
        drawn = [(value, place) for _name, value, place, kind in labels if kind == unit]
        others = [value for value in stated if value[2] == unit]
        known = others + [value for value in own if value[2] == unit]
        if others and not any(_same(label, value) for label in drawn for value in known):
            return True  # none of the figure's values of this unit is one the reply works with
    for name, value, place, unit in labels:
        given = named.get((name, unit)) if name else None
        if given is not None and not _same((value, place), given):
            return True  # the reply gives the name another value
        mine = [number for number in stated if number[2] == unit]
        if any(_near(value, number[0]) for number in mine) and not any(
            _same((value, place), number) for number in mine
        ):
            return True  # another reading of a value the reply states: 10.4 m for 10.0 m
    return False


def _number(text: str) -> tuple[float, float]:
    """A written number and half its last place: "2.0" is 2 give or take 0.05, "3,5" is 3.5."""
    text = text.replace(",", "") if _THOUSANDS.fullmatch(text) else text.replace(",", ".")
    decimals = len(text.split(".", 1)[1]) if "." in text else 0
    return float(text), 0.5 * 10.0**-decimals


def _statements(text: str) -> Iterator[tuple[str, float, float, str]]:
    """Each "name = … = value unit" chain: its name and the first number with a unit that
    opens one of its "=" before the chain ends, at its line's end or at the next statement's
    name (``_next_statement``): "R = √(F_1² + F_2²) with F_1 = 3 N" gives R no value, never
    F_1's 3 N."""
    at = 0
    while (start := _NAME_EQUALS.search(text, at)) is not None:
        stop = _CHAIN_END.search(text, start.end())
        end = _next_statement(text, start.end(), stop.start() if stop else len(text))
        here = start.end()
        found = None
        while found is None:
            found = _VALUE_HERE.match(text, here, end)
            if found is None:
                here = text.find("=", here, end) + 1
                if here == 0:
                    break
        if found is None:
            at = end
            continue
        value, place = _number(found["value"])
        yield _key(start["name"]), value, place, found["unit"]
        at = found.end()


def _next_statement(text: str, at: int, end: int) -> int:
    """Where the next statement's "name =" starts before ``end``, else ``end``."""
    for name in _NAME_EQUALS.finditer(text, at, end):
        before = text[max(at, name.start() - 16) : name.start()].rstrip(" \t")
        if before and before[-1] not in _OPERATORS:
            return name.start()
    return end


def _label_values(label: str) -> Iterator[tuple[str, float, float, str]]:
    named = list(_statements(label))
    if named:
        yield from named
        return
    for number, unit in _VALUE.findall(label):
        yield ("", *_number(number), unit)


def _values(text: str) -> list[Value]:
    return [(*_number(number), unit) for number, unit in _VALUE.findall(text)]


def _same(first: tuple[float, float], second: tuple[float, float] | Value) -> bool:
    """One value at the coarser of two roundings (2.02 and the reply's "2.0"), and a label's
    size of a signed value ("4 m/s" for v = -4 m/s, left positive)."""
    return abs(abs(first[0]) - abs(second[0])) <= max(first[1], second[1]) * (1 + 1e-9)


def _near(first: float, second: float) -> bool:
    """Within a few percent: the same quantity read with another constant (g 9.81 or 10)."""
    return math.isclose(abs(first), abs(second), rel_tol=0.03)


def _key(name: str) -> str:
    """A name as one key, however its subscript is written: d_o, d_{o}, dₒ."""
    return name.translate(_SUBSCRIPTS).replace("_", "").replace("{", "").replace("}", "")


def _plain(text: str) -> str:
    text = _TEX_LETTER.sub(lambda m: GREEK_LETTERS.get(m[1], m[0]), text).replace("μ", "µ")
    text = _TEX_WORD.sub(r"\1", text)
    text = _TEX_SPACE.sub(" ", text).replace("$", " ").replace("\\times", "×")
    return _UNIT_WORD.sub(lambda m: _UNIT_WORDS[m[1].lower()], text)


def _words(reply: str) -> str:
    """The reply without its pictures; an answer card's value is the reply's own."""
    for fence in reversed([f for f in iter_fences(reply) if f.closed and f.lang != "answer"]):
        reply = reply[: fence.start] + reply[fence.end :]
    return reply


def fence_spec(fence: str) -> Any:
    """A picture fence's JSON body, or None when it is not JSON."""
    body = fence.split("\n", 1)[1] if "\n" in fence else ""
    try:
        return json.loads(body.rsplit("```", 1)[0])
    except ValueError:
        return None


def fence_labels(value: Any, *, inside: bool = False) -> Iterator[str]:
    """Visible text from part labels, label tables and schematic captions."""
    if isinstance(value, str):
        if inside:
            yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "captions" and isinstance(item, list):
                for caption in item:
                    if isinstance(caption, dict) and isinstance(caption.get("text"), str):
                        yield caption["text"]
            yield from fence_labels(item, inside=inside or key in _LABEL_KEYS)
    elif isinstance(value, Sequence):
        for item in value:
            yield from fence_labels(item, inside=inside)
