# ruff: noqa: RUF001, RUF003 -- replies write × in their working.
"""Whether a figure's labelled values are the ones the reply works with.

A figure is drawn from the conversation's problem as the user wrote it (``figure_turn``),
beside the reply. After a follow-up changes the problem, the reply works with the new values
and the figure can still show the old ones: a triangle labelled 3 cm and 4 cm under a
Pythagoras check of the doubled 6 cm and 8 cm legs, a projectile landing at R = 3 m under an
explanation of the range doubled to 6 m, a 2.02 s fall at g = 9.81 under a reply's 2 s at
g = 10 (QA, 2026-12-17). A picture that contradicts the words beside it teaches the wrong
problem; no picture is better.

So the values a figure labels with a unit ("3 cm", "R = 3 m") are held to the reply:

- of a unit the reply also states (outside its pictures), at least one must be one of the
  reply's values of that unit, or the user's own line's: a figure may add a value the reply
  never wrote (a resultant's 4 m beside 6 m and 2 m), never show only others;
- a value the figure names ("R = 3 m") must be the value the reply gives that name, or, when
  the reply names no such value, the value the reply before it gave ("R = 6 m" there): an
  explanation with no numbers under a changed problem shows the changed problem or nothing;
- a value within a few percent of one the reply or the reply before it states, and equal to
  none, is the same quantity read another way (10.10 m at g = 9.81 for the reply's 10 m).

Labels without a unit (a vertex's "A", an angle's "θ") and values the replies never state
hold nothing. Pure: no IO.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator, Sequence
from typing import Any

from app.services.text.md_fence_scan import iter_fences

_LABEL_KEYS = frozenset({"label", "labels"})
# A value and its unit, as a label or a reply writes it once its TeX is plain: "3 cm",
# "R = 6 × 1 = 6 m", "d_o = 30 cm", "10.10 m". A name, when written, is the one before the
# chain's first "="; the value is the chain's last number.
_UNIT = r"(?:[A-Za-zµΩ°][A-Za-z/µΩ°²³]*(?:\^?-?\d)?(?:/[A-Za-z]+(?:\^?\d)?)?)"
_VALUE = re.compile(rf"(?<![\w.])(-?\d+(?:\.\d+)?)[ \t]*({_UNIT})(?![\w])")
_STATEMENT = re.compile(
    rf"(?P<name>[A-Za-z](?:_\{{?\w+\}}?|[\u2080-\u209c\u1d62-\u1d6a])?)\s*=\s*"
    rf"(?:[^=\n$]*=\s*)*?(?P<value>-?\d+(?:\.\d+)?)[ \t]*(?P<unit>{_UNIT})(?![\w])"
)
# TeX made plain: "\mathrm{cm}" is "cm", "\," a space, "\times" a times; "$" dropped.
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


def contradicts_the_reply(fence: str, reply: str, last_reply: str | None, line: str) -> bool:
    """The figure ``fence`` labels values the reply works without (the module docstring)."""
    labels = [value for label in _labels(_spec(fence)) for value in _label_values(_plain(label))]
    if not labels:
        return False
    said = _plain(_words(reply))
    before = _plain(_words(last_reply or ""))
    stated, own = _values(said), _values(_plain(line))
    earlier = stated + own + _values(before)
    named_now, named_before = _named(said), _named(before)
    for unit in {unit for _name, _value, unit in labels}:
        drawn = [value for _name, value, kind in labels if kind == unit]
        others = [number for number, kind in stated if kind == unit]
        known = others + [number for number, kind in own if kind == unit]
        if others and not any(_same(value, number) for value in drawn for number in known):
            return True  # none of the figure's lengths is one the reply works with
    for name, value, unit in labels:
        given = named_now.get((name, unit)) or named_before.get((name, unit))
        if name and given is not None and not _same(value, given):
            return True  # the reply gives the name another value
        near = [number for number, kind in earlier if kind == unit and _near(value, number)]
        if near and not any(_same(value, number) for number, kind in earlier if kind == unit):
            return True  # another reading of a value the replies state: 2.02 s for 2 s
    return False


def _label_values(label: str) -> Iterator[tuple[str, float, str]]:
    named = [(m["name"], float(m["value"]), m["unit"]) for m in _STATEMENT.finditer(label)]
    if named:
        yield from ((_key(name), value, unit) for name, value, unit in named)
        return
    yield from (("", float(number), unit) for number, unit in _VALUE.findall(label))


def _named(text: str) -> dict[tuple[str, str], float]:
    """Each name's value as the text last gives it, by name and unit."""
    return {
        (_key(match["name"]), match["unit"]): float(match["value"])
        for match in _STATEMENT.finditer(text)
    }


def _values(text: str) -> list[tuple[float, str]]:
    return [(float(number), unit) for number, unit in _VALUE.findall(text)]


def _same(first: float, second: float) -> bool:
    """One value, as a label and a reply may round it (10.10 and 10.1), and a label's size
    of a signed value ("4 m/s" for v = -4 m/s, left positive)."""
    return math.isclose(abs(first), abs(second), rel_tol=5e-3, abs_tol=1e-9)


def _near(first: float, second: float) -> bool:
    """Within a few percent: the same quantity read with another constant (g 9.81 or 10)."""
    return math.isclose(abs(first), abs(second), rel_tol=0.03)


def _key(name: str) -> str:
    """A name as one key, however its subscript is written: d_o, d_{o}, dₒ."""
    return name.translate(_SUBSCRIPTS).replace("_", "").replace("{", "").replace("}", "")


def _plain(text: str) -> str:
    text = _TEX_WORD.sub(r"\1", text)
    text = _TEX_SPACE.sub(" ", text).replace("$", " ").replace("\\times", "×")
    return _UNIT_WORD.sub(lambda m: _UNIT_WORDS[m[1].lower()], text)


def _words(reply: str) -> str:
    """The reply without its pictures; an answer card's value is the reply's own."""
    for fence in reversed([f for f in iter_fences(reply) if f.closed and f.lang != "answer"]):
        reply = reply[: fence.start] + reply[fence.end :]
    return reply


def _spec(fence: str) -> Any:
    body = fence.split("\n", 1)[1] if "\n" in fence else ""
    try:
        return json.loads(body.rsplit("```", 1)[0])
    except ValueError:
        return None


def _labels(value: Any, *, inside: bool = False) -> Iterator[str]:
    """Every label's text: a part's "label", and the strings of a "labels" table."""
    if isinstance(value, str):
        if inside:
            yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _labels(item, inside=inside or key in _LABEL_KEYS)
    elif isinstance(value, Sequence):
        for item in value:
            yield from _labels(item, inside=inside)
