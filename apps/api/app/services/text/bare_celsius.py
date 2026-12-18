"""A bare "C" after a number, read as degrees Celsius when the question is about temperature.

Students write "2.00 L at 25 C", "heated from 20 C to 80 C" or "at 80C". The owner's rule
(2026-12-17, replacing "a bare C is never °C" of 2026-12-03): treat it as degrees when the
question is about temperature. A bare C is also the coulomb ("a charge of 5 C", "Q = 965 C")
and carbon, so a C counts as Celsius only where it reads as a temperature:

- never one a charge is said of: a charge word or a ``Q =``/``q =`` label just before it, or
  "of charge", "flows" or "passes" just after it;
- in a question about charge (current, electrolysis, a capacitor, electrons, coulombs), only a
  C that a temperature's own words hold: "at 80 C", "T = 25 C", or "from 20 C to 80 C" beside
  a temperature word;
- elsewhere, a spaced C ("25 C") in a question with a temperature word (temperature, heat,
  cool, boil, melt, a gas, degrees Celsius, a kelvin value); a C written
  against its number ("12C") only where a temperature's own words hold it, since "12C" is also
  an isotope.

The physics and chemistry readers read the question through ``with_celsius_marked``, so the
rest of each reader sees the "°C" it already knows and never decides a bare C itself.
"""

from __future__ import annotations

import re

from app.services.text.number_text import TEXT_NUMBER

# A number, then a capital C standing alone on its line: "25 C", "25C", "-10 C", "25.0 C". Not
# "C-12", "Cl", "Ca", "C/m", "C·m", "C^2", a C read as part of a word or formula, nor an
# option's label ("B. 84 C. 100", "84 C) 100").
_BARE = re.compile(
    rf"(?<![\w.°º])(?P<number>-?{TEXT_NUMBER})(?P<space>[ \t]?)(?-i:C)"
    r"(?![\w/·*^⁻°º(-])(?![.)][ \t]*[-\d.(])"
)
# What a temperature's own words put just before it: "at 80 C", "from 20 C to 80 C", "T = 25 C",
# "T2 = 50 C". Elsewhere a spaced C holds one only in a question about temperature, since "a
# particle of 2 C" is a charge; a pressure's pair holds one too ("1 atm and 0 C"). In a
# question about charge only
# "at", a T label and a range from one C to another hold one: "charged to 0.5 C" and
# "reaches 0.02 C" are charges.
_HELD_BEFORE = re.compile(
    r"(?:\b(?i:at|from|to|between|reach(?:es|ed)?)|(?<![\w.])T(?:_?\d)?\s*="
    r"|\d\s*(?i:atm|kPa|Pa|mmHg|torr|bar)\s*(?:,|(?i:and)))\s*$"
)
_HELD_IN_CHARGE = re.compile(r"(?:\b(?i:at)|(?<![\w.])T(?:_?\d)?\s*=)\s*$")
_RANGE_START = re.compile(r"\b(?i:from)\s*$")
_RANGE_END = re.compile(rf"\b(?i:from)\s+-?{TEXT_NUMBER}[ \t]?(?:°[ \t]?)?(?-i:C)\s+(?i:to)\s*$")
_TO_A_C = re.compile(rf"^\s+(?i:to)\s+-?{TEXT_NUMBER}[ \t]?(?-i:C)\b")
# A charge said of it: "a charge of 5 C", "Q = 965 C", "carries 5 C".
_CHARGE_BEFORE = re.compile(
    r"(?:\b(?:charg(?:e|es|ed|ing)|coulombs?|carr(?:y|ies|ied)|transfer(?:s|red)?|deliver(?:s|ed)?|"
    r"stor(?:e|es|ed))\b[^.?!\n]{0,20}|\b[Qq]\s*=\s*)$",
    re.I,
)
_CHARGE_AFTER = re.compile(r"^\s*(?:of\s+charge|flows?|pass(?:es)?|through)\b", re.I)
_CHARGE_TOPIC = re.compile(
    r"\b(?:charg(?:e|es|ed|ing)|coulombs?|current|amperes?|amps?|electroly\w*|faraday|capacitors?|"
    r"electrons?|electric\w*|particles?|fields?|potential|volts?|teslas?|magnet\w*)\b|\bN/C\b|\d\s*[VT]\b",
    re.I,
)
_TEMPERATURE_TOPIC = re.compile(
    r"\b(?:temp(?:erature)?s?|heat\w*|cool\w*|warm\w*|boil\w*|melt\w*|freez\w*|frozen|"
    r"thermo\w*|celsius|kelvin|hot|cold|gas(?:es)?|ideal"
    # What is warmed or what warming is measured by: water, ice or steam, a kettle, a specific
    # heat's "c = 4200" (a small c: "C = 4 μF" is a capacitance) or its "J/kg K": "an electric
    # kettle raises water from 20 C to 100 C" is about temperature, though "electric" names a
    # charge topic (review of #3114).
    r"|water|ice|steam|kettles?)\b|(?-i:(?<![\w.])c\s*=)|J\s*/\s*\(?\s*kg"
    r"|\bdegrees?\s+(?:celsius|centigrade|C\b)|[°º]\s*[CFK]\b|\d\s*K\b",
    re.I,
)
_WINDOW = 40


def _is_temperature(text: str, match: re.Match[str], charge_topic: bool, warm: bool) -> bool:
    before = text[max(0, match.start() - _WINDOW) : match.start()]
    if _CHARGE_BEFORE.search(before) or _CHARGE_AFTER.match(text[match.end() :]):
        return False
    if charge_topic:
        # A range of C in a question about charge is a temperature's only beside a
        # temperature word: "a capacitor's charge changes from 2 C to 6 C" is two charges
        # (review of #3114).
        ranged = _RANGE_END.search(before) or (
            _RANGE_START.search(before) and _TO_A_C.match(text[match.end() :])
        )
        if _HELD_IN_CHARGE.search(before) or (ranged and warm):
            return True
    elif _HELD_BEFORE.search(before):
        return True
    # "12C" written together is also an isotope ("consists of 12C and 13C"): held only as above.
    if not match.group("space"):
        return False
    return not charge_topic and warm


def with_celsius_marked(text: str) -> str:
    """``text`` with each bare C that reads as a temperature written "°C" (module docstring);
    any other C stays as written."""
    if "C" not in text:
        return text
    charge_topic = _CHARGE_TOPIC.search(text) is not None
    warm = _TEMPERATURE_TOPIC.search(text) is not None
    parts: list[str] = []
    last = 0
    for match in _BARE.finditer(text):
        if not _is_temperature(text, match, charge_topic, warm):
            continue
        parts.append(text[last : match.start()])
        parts.append(f"{match.group('number')} °C")
        last = match.end()
    if not parts:
        return text
    parts.append(text[last:])
    return "".join(parts)
