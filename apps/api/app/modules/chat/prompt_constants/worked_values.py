"""A message about the problem the last reply worked: its values, said beside it.

"explain that" after a block on a 30° slope with friction, 5 m along it, got "dropping 5 m
down a 30° slope loses mgh = 490.5 J … leaving 405.5 J of kinetic energy" (walkthrough W2,
2026-12-02): the explanation took the length along the slope for the height, and every
number after it was wrong, though the worked reply above it had them right. "I don't get why
it works" after a transformer's 1000 turns, "explain it more simply" after a wavelength: an
explanation of a worked problem is written from memory of it, and a small model's memory of
a long reply is loose.

So the message after a worked reply that brings no value of its own (an explanation, "step
2 again", "I'm in grade 9", "why", "is that realistic?"; never "what if the mass is 5 kg" or
"g = 1.62") is told that reply's values: each given with what it
is, as the reply's Given said it ("h = 5.0 m (initial height)"), and its answers as its cards
show them. Every number the reply writes about the problem is one of those or worked from
them in a step it shows. Read from the reply's structure (its **Given** section and its
answer cards), never from the message's words.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.modules.chat.follow_up_units import quantities
from app.modules.chat.worked.card_walk import answer_cards
from app.services.stem.answer_fence import answer_fence_value

# The Given section: from its bold heading to the next bold heading or rule.
_GIVEN = re.compile(
    r"^\s*\*\*Given:?\*\*:?\s*$(?P<body>.*?)(?=^\s*\*\*[^*\n]+\*\*\s*$|^---|\Z)", re.M | re.S
)
_INLINE = re.compile(r"(?<!\$)\$([^$\n]+)\$(?!\$)")
_DIGIT = re.compile(r"\d")
# "where $m$ = mass, $h$ = height", or groups: "where $m_1$, $m_2$ = masses; $d$ = distance".
# A line with a group parts at its semicolons only (``given_names.where_line``).
_GROUPED_PARTS = re.compile(r";\s*")
_WHERE_PARTS = re.compile(r",\s*(?=\$[^$\n]+\$\s*=)")
_SYMBOL = re.compile(r"\$([^$\n]+)\$")
_UNIT_WRAP = re.compile(r"\\(?:mathrm|text|textrm|rm|operatorname)\s*\{([^{}]*)\}")
_ONE_CHARACTER_GROUP = re.compile(r"(?<=[_^])\{([^{}])\}")
_SPACES = re.compile(r"\\[,;:! ]|~")
# "9th grade", "the 2nd step": an ordinal is no unit (review of #2714).
_ORDINALS = frozenset({"st", "nd", "rd", "th"})
_MOST_VALUES = 12
_MOST_CHARS = 120


def _plain(tex: str) -> str:
    """A value as a student reads it: units unwrapped, TeX spacing gone."""
    text = _SPACES.sub(" ", _UNIT_WRAP.sub(r"\1", tex))
    # Only a one-character group loses its braces (^{2}, _{0}); \frac{-3}{4} keeps them.
    text = _ONE_CHARACTER_GROUP.sub(r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _meanings(line: str) -> dict[str, str]:
    """Each symbol's meaning in a "where" line, every symbol of a group with the group's."""
    found: dict[str, str] = {}
    body = line.strip()[len("where") :]
    parts = (_GROUPED_PARTS if ";" in body else _WHERE_PARTS).split(body)
    for part in parts:
        symbols, equals, meaning = part.rpartition("=")
        if not equals or "$" in meaning:
            continue
        for symbol in _SYMBOL.findall(symbols):
            found[_plain(symbol)] = _plain(meaning).rstrip(".")
    return found


def _given(maths: str) -> tuple[str, str] | None:
    """A given's name and value: "v = 72 km/h = 20 m/s" keeps its first and last forms."""
    name, *values = (part.strip() for part in maths.split("="))
    if not values or len(name) > 24 or not all(values) or not _DIGIT.search(values[0]):
        return None
    shown = values[0] if len(values) == 1 else f"{values[0]} = {values[-1]}"
    return _plain(name), _plain(shown)


def _givens(reply: str) -> list[str]:
    """The reply's givens, each with its meaning when the reply says it."""
    found: list[str] = []
    for section in _GIVEN.finditer(reply):
        lines = section["body"].splitlines()
        wheres = [line for line in lines if line.strip().lower().startswith("where")]
        meanings = {name: meaning for line in wheres for name, meaning in _meanings(line).items()}
        for line in lines:
            if line in wheres:
                continue
            for maths in _INLINE.findall(line):
                given = _given(maths)
                if given is None:
                    continue
                meaning = meanings.get(given[0])
                found.append(f"{given[0]} = {given[1]}" + (f" ({meaning})" if meaning else ""))
    return found


def _answers(reply: str) -> list[str]:
    values = (_plain(answer_fence_value(card.body(reply))) for card in answer_cards(reply))
    return [value for value in values if value and len(value) <= _MOST_CHARS]


def _brings_a_value(query: str) -> bool:
    """The message states a value of its own: a number with its unit, or a name set to one."""
    return "=" in query or any(
        quantity.unit and quantity.unit not in _ORDINALS for quantity in quantities(query)
    )


def worked_values_hint(query: str, prior: Sequence[tuple[str, str]]) -> str | None:
    """The note for a message with no number of its own right after a worked reply: that
    reply's givens and answers (module docstring); None otherwise."""
    if not prior or prior[-1][0] != "assistant" or _brings_a_value(query):
        return None
    reply = prior[-1][1]
    answers = _answers(reply)
    givens = _givens(reply)
    if not answers or not givens:
        return None
    values = "; ".join(givens[:_MOST_VALUES])
    results = "; ".join(answers[:_MOST_VALUES])
    return (
        f"Your last reply worked a problem from these values: {values}. Its answers: "
        f"{results}. Answer this message as it asks (an explanation stays an explanation, "
        "in the words it asks for); a value it changes replaces the one above. Whenever you "
        "write a number about that problem, it is "
        "one of these, or worked from them in a step you show, and each value stands for "
        "what its meaning says (a length along a slope is not a height): never use a value "
        "for a quantity it does not name."
    )
