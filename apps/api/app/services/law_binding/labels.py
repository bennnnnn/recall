"""What a value is, as the words that introduce it name it: an amplitude, a period, a change.

``fit`` reads a question's values by dimension, so any length could fill any length input.
A question names some values by what they are, and such a value is that quantity alone:
"an amplitude of 0.1 m" is no distance travelled, "a period of 2 s" no time taken, and
"increases its speed by 10 m/s" no final speed. Read as v = d/t's d and t, a spring's
amplitude and period were verified as a maximum speed of 0.05 m/s for 0.314 m/s, and a
pendulum's length and period as its bob's speed (audit 2026-11-13).

A value so labelled fills only an input that is that quantity (``holds``): one the catalog
names for it or whose words name it (an oscillator's amplitude, a wave law's wavelength),
and, for a change, an input written as one (ΔT). A value no input holds leaves the law
unfilled, so the question declines rather than answer with another quantity.
"""

from __future__ import annotations

import re
from functools import lru_cache

from app.services.law_binding.spec import VariableSpec
from app.services.law_binding.words import LABEL_LINK

CHANGE = "change"

# Each quantity a value can be named as, and the words that name it, written before the
# value ("a period of 2 s") or after it ("4 s per cycle").
LABELS: dict[str, tuple[str, ...]] = {
    "amplitude": ("amplitude",),
    "period": (
        "period",
        "per cycle",
        "each cycle",
        "per oscillation",
        "each oscillation",
        "per vibration",
        "per swing",
        "each swing",
    ),
    "wavelength": ("wavelength",),
    # An average speed is no speed at either end of a change.
    "average speed": ("average speed", "average velocity", "mean speed", "mean velocity"),
    # A diameter is no radius, nor any other length: "a wheel of diameter 40 cm" (or "40 cm
    # in diameter") bound as the wheel's radius gave a verified effort off by two (Gemini on
    # #2495).
    "diameter": ("diameter", "in diameter"),
}
# The kind of value each quantity is (``fit.given_labels``).
LABEL_UNITS: dict[str, str] = {
    "amplitude": "meter",
    "period": "second",
    "wavelength": "meter",
    "average speed": "meter / second",
    "diameter": "meter",
}
# A stretch of time said as "a period" is a duration, not an oscillation's period: "over a
# period of 5 s", "for a short period of 10 s", "a time period of 5 s".
_DURATION = re.compile(
    r"(?:\btime|\b(?:over|during|in|for|within)\s+(?:an?|the|this|that)(?:\s+[a-z]+)?)\s+$"
)
# The label's link to its value: "of", "is", "=", a symbol assigned ("amplitude A = 0.1 m")
# or a hedge ("about").
_LINK = (
    r"(?:\s+[^\s\d.,;:?!=]{1,3}(?=\s*[=:]))?"
    rf"(?:\s*(?:of|{LABEL_LINK}|about|approximately|roughly|around))*\s*$"
)
# A value said as the size of a change: a verb, then "by" or "through" right before the value
# ("reduces its speed by 5 m/s", "is heated through 100 °C"). It is a change only beside a
# value of its kind stated before it, the one it changes (``fit.given_labels``): "heated by a
# 2 kW heater" names the heater, "8 cm by 5 cm" no verb, and "is pulled by 50 N" no force
# that 50 N changes.
_BY_OR_THROUGH = re.compile(
    r"[a-z]\w*\s+(?:by|through)\s+(?:about\s+|approximately\s+|roughly\s+)?$"
)
# A qualified amplitude is another quantity: "a peak-to-peak amplitude of 0.2 m" and "a double
# amplitude" are 2A, and read as A gave a maximum speed twice the true one (review 2026-11-13).
QUALIFIED = "qualified"
# Only the words that introduce a noun, or a mark ("1 kg, amplitude 10 cm"), may stand before it.
_PLAIN_BEFORE = re.compile(
    r"(?:^|[,;:(]|\b(?:a|an|the|its|his|her|their|this|that|with|of|and|has|have|had|is|was"
    r"|whose|same|given))\s*$"
)
_QUALIFIABLE = frozenset({"amplitude"})


@lru_cache(maxsize=64)
def _before(word: str) -> re.Pattern[str]:
    # "The diameter of the wheel is 40 cm" carries the same label as
    # "the wheel diameter is 40 cm". The owner may be a noun phrase.
    # Never cross a conjunction, another measurement or a clause boundary.
    owner = ""
    if word == "diameter":
        noun = r"(?!and\b|or\b|but\b|with\b|has\b|radius\b|diameter\b)[a-z]+(?:[-'\u2019][a-z]+)*"
        owner = rf"(?:\s+of(?:\s+{noun}){{1,5}})?"
    return re.compile(rf"(?<![\w]){re.escape(word)}{owner}{_LINK}")


@lru_cache(maxsize=64)
def _after(word: str) -> re.Pattern[str]:
    owner = ""
    if word == "diameter":
        # "A 40 cm wheel diameter": the owner may stand between. "A 40 cm pipe of diameter
        # 2 cm" and "a 40 cm wire diameter 2 mm" label the next value.
        noun = r"(?!(?:of|in|and|or|but|with|by|on|at|has|is|its|whose|radius)\b)[a-z]+(?:-[a-z]+)*"
        owner = rf"(?:{noun}\s+){{0,2}}"
        word_end = rf"(?![\w])(?!{_LINK[:-1]}\d)"
        return re.compile(rf"\s*(?:a\s+|the\s+)?{owner}{word}{word_end}")
    return re.compile(rf"\s*(?:a\s+|the\s+)?{re.escape(word)}(?![\w])")


def value_label(before: str, after: str) -> str | None:
    """The quantity the words around a value name it as, or None: ``before`` is the
    value's own words before it, ``after`` the words that still describe it."""
    for label, words in LABELS.items():
        for word in words:
            found = _before(word).search(before)
            if found is not None and not _DURATION.search(before, 0, found.start()):
                return _qualified(label, before[: found.start()])
            if _after(word).match(after):
                return label
    return None


def said_as_a_change(before: str) -> bool:
    """A verb and "by" or "through" end the words before a value (``_BY_OR_THROUGH``)."""
    return _BY_OR_THROUGH.search(before) is not None


# "Heated from 20 °C through 50 °C": "through" straight after a value of its kind reads as a
# range's end ("from 20 to 50") or as the rise ("through 50 degrees"), and either reading gave
# a verified length the other contradicts, so the value is no quantity any input holds.
_THROUGH_ALONE = re.compile(r"^\s*through\s+$")


def through_a_range(before: str) -> bool:
    """Only "through" stands between this value and the one before it."""
    return _THROUGH_ALONE.match(before) is not None


def _qualified(label: str, before_label: str) -> str:
    """``label``, or ``QUALIFIED`` when a word that is no article stands before it."""
    if label in _QUALIFIABLE and not _PLAIN_BEFORE.search(before_label):
        return QUALIFIED
    return label


def holds(variable: VariableSpec, label: str | None) -> bool:
    """This input can take a value named as ``label``: any input can take an unnamed one."""
    if variable.required_label is not None:
        return label == variable.required_label
    if label is None:
        return True
    if label == QUALIFIED:
        return False
    if label == CHANGE:
        # The catalogs write a change as Δ, or name it one (chemistry's ``delta_t``, "dT").
        return variable.symbol.startswith(("\\Delta", "Δ")) or variable.name.startswith("delta")
    return variable.name == label or any(word in variable.words for word in LABELS[label])
