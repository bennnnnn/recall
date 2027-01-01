# ruff: noqa: RUF001 -- questions write curly apostrophes, rho and thin spaces.
"""The value a question states for a setting a law would otherwise fill on its own.

A law that needs g, the speed of sound, water's density or specific heat or the atmosphere's
pressure fills it from a table when the question gives none. When the question does state
it, by its name or its symbol, with a number, with or without a unit, that value is the one
the solve works with: "an ambulance siren at 700 Hz approaches you at 30 m/s … speed of sound
340" was solved at 343 m/s and checked, 767.09 Hz for 767.74 Hz (physics round, 2026-12-17).

One reader reads every such statement, in the shapes g's reader always read ("g = 10",
"take g as 10 m/s²", "gravity is 9.8", "use 10 N/kg for g"), each setting by its own names
(``Setting``): its symbol needs a joiner ("g = 10", "g is 10"); its words may take a place or a
temperature, which is never the value ("the speed of sound in air at 20 °C is 343 m/s"), and a
joiner, or none when the value's unit or the clause's end follows ("speed of sound 340"); a
value comes first only after a verb that sets it or a bracket ("take 340 m/s for the speed of
sound", "(10 N/kg for g)"). A value is read whole and never before a ratio ("the speed of
sound in water is 4.3 times greater", "gravity on Mars is 0.38 times that on Earth"), and one
its name stands apart from is read only when its unit or the clause's end follows; the speed
of sound may stand a few words from its name ("is roughly 340 m/s", "be 340 m/s"). A unit
after the value is read by the shared table as the setting's kind; one of another kind is
another quantity ("gravity of 5 kg" is a mass), and one nothing reads is a statement left
unread (``unread``), which declines a law that filled the default in its place
(``stated_defaults.fills_a_default``).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from app.modules.physics.bodies import (
    SCHOOL_GRAVITY,
    SEA_LEVEL_PRESSURE,
    WATER_SPECIFIC_HEAT,
)
from app.modules.physics.bodies import WATER_DENSITY as WATER_DENSITY_DEFAULT
from app.modules.physics.extractors.unit_patterns import VELOCITY_UNIT_PATTERN
from app.modules.physics.extractors.written_unit import written_unit
from app.services.solving import SolveServiceError

_BARE_NUMBER = r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
_NUMBER = rf"({_BARE_NUMBER})"
# How a stated value is joined to its name: "is", "equals", "is equal to", "of", "=". "the
# acceleration due to gravity is equal to 1.63 m/s2" was read as no g (g7-047, #2491).
_IS = r"(?:of|=|equals?|equal\s+to|(?:is|was)(?:\s+(?:equal\s+to|taken\s+as|about|approximately))?)"
# A joiner a symbol needs: "g = 10", "g ≈ 9.8", "g: 9.81", "g as 10", "g to be 10" (Claude on
# #2491: "Take g as 10 m/s²" was dropped, 19.6 N for 20 N).
_SYMBOL_JOINER = rf"(?:{_IS}|≈|~|:|\bas\b|\bto\s+be\b)"
# Where or when the words say the setting holds, never its value: a place ("in air", "on the
# Moon", "in the tank"), one or two words, neither a joiner nor another preposition, or a
# temperature ("at 20 °C", "at 4 degrees Celsius"). "The speed of sound in air at 20 °C is 343
# m/s" states 343, never 20 (review of #3118).
_NOT_A_PLACE = r"(?!(?:in|on|at|through|near|for|of|is|was|are|equals?|as|to)\b)"
_CONDITION = (
    r"\s+(?:in|on|at|through|near|inside|within)\s+(?:the\s+|a\s+)?"
    r"(?:-?\d+(?:\.\d+)?\s*(?:°\s*[CFK]?|K\b|degrees?(?:\s+(?:celsius|fahrenheit|C|F)\b)?)"
    rf"|{_NOT_A_PLACE}[a-z]+(?:\s+{_NOT_A_PLACE}[a-z]+)?\b)"
)
# A value written first must follow a verb that sets it, or a bracket: "take 10 m/s² for g",
# "using 340 m/s as the speed of sound", "(10 N/kg for g)". "walks toward it at 2 m/s as the
# speed of sound is 340 m/s" is the walker's speed (review of #3118).
_SETS = r"(?:\b(?:take|taking|use|using|assume|assuming)\s+(?:a\s+value\s+of\s+)?|\(\s*)"
_SETTING_WORD = re.compile(_SETS, re.IGNORECASE)
# A number read whole: never "4" of "4.3", "6.63" of "6.63e-34", "34" of "340".
_WHOLE = r"(?!\.?\d|[eE][-+]?\d)"
# Where a clause or sentence ends after a value: a mark, the end, or a word opening the next.
_CLAUSE_END = (
    r"\s*(?:[,;:?!)\]]|\.(?!\d)|$"
    r"|\b(?:and|but|so|then|when|while|where|if|find|what|how|calculate|determine)\b)"
)
# A ratio or comparison after a number: "4.3 times greater", "0.38 times that on Earth",
# "5 times that of sand", "20 % more" state no value of the setting (review of #3118).
_RATIO = (
    r"\s*(?:times\b|x\b|×|-?fold\b|%|/|per\s*cent\b|percent\b|of\s+that\b"
    r"|(?:greater|less|more|smaller|larger|higher|lower|bigger)\b)"
)


# A unit written after a value that the table did not take whole: a run with a slash, a dot
# or a power in it ("kJ/(kg·K)"), never a word ("340 and").
_UNIT_RUN = r"[ \t]*[A-Za-z\u00b5\u03bc\u03a9\u00b0][^\s,;?!]*[/\u00b7^]"
_UNIT_LIKE = re.compile(_UNIT_RUN)
# After a value joined to its name ("is", "="): anything but a ratio. A unit of another kind
# or one nothing reads is still read, to be set aside or declined (``statements``, ``unread``).
_JOINED_END = rf"{_WHOLE}(?!{_RATIO})"


def _ends(unit: str) -> str:
    """What follows a value its name stands apart from (no joiner, or a few words between):
    its unit, a unit nothing reads (for ``unread``) or the clause's end, never a ratio."""
    if unit:
        return rf"{_WHOLE}(?!{_RATIO})(?=\s*(?:{unit})(?![A-Za-z])|{_UNIT_RUN}|{_CLAUSE_END})"
    return rf"{_WHOLE}(?!{_RATIO})(?={_CLAUSE_END})"


@dataclass(frozen=True)
class Setting:
    """A value a law fills when the question states none.

    ``key`` is its slot in the shared unit table (``solvers.si.to_si``), whose kind a unit
    after its value must be; ``symbol`` the symbol it is written with; ``words`` its names
    before a value; ``labels`` its names after one ("10 m/s² for g"); ``unit`` the units it
    is written in, read between a value and its label; ``default`` its value, in SI, when
    the question states none."""

    key: str
    symbol: str
    words: str
    labels: str
    unit: str
    default: float
    # Its words also name other things ("the potential energy due to gravity of 5 kg"), so a
    # value in a unit of another kind is another quantity's. For any other setting it is the
    # setting's, in a unit misread ("specific heat of water 4.2 kJ/kg K"): unread.
    homonym: bool = False
    # The catalog fallbacks that fill it: the inputs a law fills it into, besides ``key``
    # (``stated_defaults``).
    fallbacks: tuple[str, ...] = ()
    # Its words may stand apart from the value by a few words of any kind ("the speed of
    # sound is roughly 340 m/s", "let the speed of sound be 340 m/s", "speed of sound ~ 330
    # m/s"), as the Doppler reader always read it; its unit or the clause's end still follows.
    reach: bool = False

    @property
    def patterns(self) -> tuple[re.Pattern[str], ...]:
        return _patterns(self)


_COMPILED: dict[Setting, tuple[re.Pattern[str], ...]] = {}


def _patterns(setting: Setting) -> tuple[re.Pattern[str], ...]:
    compiled = _COMPILED.get(setting)
    if compiled is None:
        found = []
        if setting.symbol:
            found.append(symbol_value(setting.symbol))
        found.append(named_value(setting.words, setting.unit))
        found.append(value_first(setting.labels, setting.unit))
        if setting.reach:
            found.append(
                re.compile(
                    rf"\b(?:{setting.words})\b[^.\d]{{0,30}}?{_NUMBER}{_ends(setting.unit)}",
                    re.IGNORECASE,
                )
            )
        compiled = _COMPILED[setting] = tuple(found)
    return compiled


def symbol_value(symbol: str) -> re.Pattern[str]:
    """A symbol with an explicit assignment and a whole number, never a ratio."""
    return re.compile(
        rf"(?<![\w\\]){symbol}\s*{_SYMBOL_JOINER}\s*{_NUMBER}{_JOINED_END}",
        re.IGNORECASE,
    )


def named_value(words: str, unit: str = "") -> re.Pattern[str]:
    """A value stated for one of ``words``: "the speed of sound in air is 330", "Planck's
    constant = 6.63e-34", "take the gas constant as 8.3", and with no joiner only when its
    unit or the clause's end follows it ("speed of sound 340 m/s", "… speed of sound 340.").
    "Under gravity, 2 identical stones" states no g: the value is never across a comma, nor
    one that more words follow; and with a joiner too, its unit or the clause's end follows,
    never a ratio ("the speed of sound in water is 4.3 times greater") (review of #3118)."""
    return re.compile(
        rf"\b(?:{words})(?:{_CONDITION}){{0,3}}"
        rf"(?:\s*(?:{_IS}|\bas\b|\bto\s+be\b|:)\s*|\s+(?={_BARE_NUMBER}{_ends(unit)}))"
        rf"{_NUMBER}{_JOINED_END}",
        re.IGNORECASE,
    )


def value_first(labels: str, unit: str = "") -> re.Pattern[str]:
    """A value written before its name, after a verb that sets it or a bracket: "take 10 m/s²
    for g", "use 9.1e-31 for the mass of an electron". Only its own unit between the value and
    the label, and the label states nothing of its own after it: "μ = 0.5 (10 N/kg for g)" is
    10, never the 0.5 before it (Gemini on #2491), and "walks at 2 m/s as the speed of sound
    is 340" is no statement (review of #3118)."""
    between = rf"\s*(?:{unit})?" if unit else r"\s*(?:[^\s,.;?!]+\s*)?"
    return re.compile(
        rf"{_SETS}{_NUMBER}{_WHOLE}{between}\s*\b(?:as|for)\s+(?:the\s+|an?\s+)?"
        rf"(?:{labels})(?!(?:{_CONDITION}){{0,3}}\s*(?:{_IS}|:)\s*-?\d)",
        re.IGNORECASE,
    )


GRAVITY = Setting(
    key="g",
    symbol="g",
    # Never the centre of gravity: "the centre of gravity is 40 cm from the end" is a place.
    words=r"(?<!centre\sof\s)(?<!center\sof\s)gravity"
    r"|(?:gravitational|free[\s-]?fall)\s+(?:acceleration|field(?:\s+strength)?)",
    labels=r"g\b|gravity\b|acceleration\s+due\s+to\s+gravity|gravitational\s+acceleration",
    homonym=True,
    fallbacks=("gravity",),
    # An acceleration's or a field strength's unit, as a g is written: m/s², m s^-2, N/kg.
    unit=r"(?:m|cm|ft)\s*/\s*s\s*(?:\^\s*\{?2\}?|²|2)?"
    r"|(?:m|ft)\s*s\s*(?:\^\s*\{?-2\}?|⁻²)"
    r"|N\s*/\s*kg|N\s*kg\s*(?:\^\s*\{?-1\}?|⁻¹)",
    default=SCHOOL_GRAVITY["earth"],
)
SOUND_SPEED = Setting(
    key="v_sound",
    symbol=r"v_\{?sound\}?",
    words=r"speed\s+of\s+sound|sound(?:['’]s)?\s+speed|velocity\s+of\s+sound"
    r"|sound\s+velocity|sound\s+travels\s+at",
    labels=r"(?:speed|velocity)\s+of\s+sound\b|sound(?:['’]s)?\s+speed\b",
    unit=VELOCITY_UNIT_PATTERN,
    default=343.0,
    reach=True,
)
WATER_DENSITY = Setting(
    key="rho",
    symbol=r"(?:ρ|rho)_\{?w(?:ater)?\}?",
    words=r"density\s+of\s+(?:the\s+)?(?:fresh\s+|pure\s+)?water|water(?:['’]s)?\s+density",
    labels=r"(?:the\s+)?density\s+of\s+(?:the\s+)?water\b|water(?:['’]s)?\s+density\b",
    unit=r"kg\s*/\s*m\s*(?:\^?\s*3|³)|g\s*/\s*(?:cm\s*(?:\^?\s*3|³)|m[lL])",
    default=WATER_DENSITY_DEFAULT,
    fallbacks=("water_density",),
)
WATER_HEAT = Setting(
    key="c_water",
    symbol=r"c_\{?w(?:ater)?\}?",
    words=r"specific\s+heat(?:\s+capacity)?\s+(?:of|for)\s+(?:the\s+)?water"
    r"|water(?:['’]s)?\s+specific\s+heat(?:\s+capacity)?",
    labels=r"(?:the\s+)?specific\s+heat(?:\s+capacity)?\s+of\s+(?:the\s+)?water\b"
    r"|water(?:['’]s)?\s+specific\s+heat\b",
    unit=r"J\s*/\s*\(?\s*kg[\s·* ]*(?:°\s*C|K|C)\)?|J\s*kg\S{0,12}",
    default=WATER_SPECIFIC_HEAT,
    fallbacks=("water_specific_heat", "calorimeter_water"),
)
ATMOSPHERE = Setting(
    key="pres_atm",
    symbol=r"P_\{?atm\}?",
    words=r"atmospheric\s+pressure|(?:the\s+)?pressure\s+of\s+the\s+atmosphere"
    r"|(?:the\s+)?atmosphere(?:['’]s)?\s+pressure",
    labels=r"(?:the\s+)?atmospheric\s+pressure\b|(?:the\s+)?pressure\s+of\s+the\s+atmosphere\b",
    unit=r"k?Pa|atm|bar|mm\s*Hg|N\s*/\s*m\s*(?:\^?\s*2|²)",
    default=SEA_LEVEL_PRESSURE,
    fallbacks=("sea_level_pressure",),
)

# Every setting a law fills when unstated, read by this one reader.
SETTINGS: tuple[Setting, ...] = (GRAVITY, SOUND_SPEED, WATER_DENSITY, WATER_HEAT, ATMOSPHERE)

# A number right before a lone symbol: the symbol is its unit ("a rocket of 500 g is 15 m/s²"
# names grams, never g).
_AFTER_A_NUMBER = re.compile(r"\d\s*$")


def _in_si(value: float, unit: str, setting: Setting) -> float | None:
    from app.modules.physics.solvers.si import to_si

    try:
        return to_si(value, unit, expected_key=setting.key)
    except SolveServiceError:
        return None


def _another_kind(unit: str, setting: Setting) -> bool:
    """``unit`` is one the shared table reads, of a kind the setting is not: "gravity of 5
    kg" is a mass. A unit nothing reads is kept, for ``unread`` to decline."""
    from app.modules.physics.solvers.si import to_si

    if not unit:
        return False
    try:
        to_si(1.0, unit)
    except SolveServiceError:
        return False
    return _in_si(1.0, unit, setting) is None


def follows_number(text: str, start: int) -> bool:
    """A symbol immediately after a measurement can be its unit."""
    return _AFTER_A_NUMBER.search(text[max(0, start - 12) : start]) is not None


def _all_statements(text: str, setting: Setting) -> Iterator[tuple[re.Match[str], str]]:
    """Every value ``text`` states for ``setting``, with the unit written after it ("" when
    none is), never a value whose symbol is the unit of the number before it ("500 g")."""
    lone = re.compile(rf"{setting.symbol}\b", re.IGNORECASE) if setting.symbol else None
    for pattern in setting.patterns:
        for match in pattern.finditer(text):
            if (
                lone is not None
                and lone.match(match.group())
                and follows_number(text, match.start())
            ):
                continue
            unit = written_unit(text, match.end(1), setting.key)
            if not unit and _UNIT_LIKE.match(text, match.end(1)):
                unit = text[match.end(1) :].split()[0]  # a unit the table cannot read
            yield match, unit


def statements(text: str, setting: Setting) -> Iterator[tuple[re.Match[str], str]]:
    """Every value ``text`` states for ``setting``, its match (the number its first group)
    and the unit written after it ("" when none is), in the patterns' order: never one in a
    unit of another kind."""
    for match, unit in _all_statements(text, setting):
        if not _another_kind(unit, setting):
            yield match, unit


def written(text: str, setting: Setting) -> tuple[float, str] | None:
    """The first value ``text`` states for ``setting`` and its unit as written ("" for none)."""
    for match, unit in statements(text, setting):
        return float(match.group(1)), unit
    return None


def stated_value(text: str, setting: Setting) -> float | None:
    """The value ``text`` states for ``setting``, in SI; None when it states none, or one in
    a unit nothing reads (``unread``)."""
    found = written(text, setting)
    if found is None:
        return None
    value, unit = found
    return _in_si(value, unit, setting) if unit else value


def unread(text: str, setting: Setting) -> bool:
    """``text`` states a value for ``setting`` in a unit the shared table does not read as
    its kind ("g = 10 zorb/s²", "specific heat of water 4.2 kJ/kg K"): the law declines,
    never filling its default. A unit of another kind after a homonym is another quantity."""
    found = written(text, setting)
    if found is not None and bool(found[1]) and _in_si(*found, setting) is None:
        return True
    return not setting.homonym and any(
        unit and _in_si(1.0, unit, setting) is None for _, unit in _all_statements(text, setting)
    )


def stated_spans(text: str, setting: Setting) -> list[tuple[int, int]]:
    """Where each value stated for ``setting`` is written, its label, value and unit: one per
    value, for a reader that accounts for every number a question states."""
    spans: dict[int, tuple[int, int]] = {}
    for match, unit in statements(text, setting):
        unit_end = text.find(unit, match.end(1)) + len(unit) if unit else match.end()
        # A value written first ("Use 10 m/s^2 for g") is stated from its number on.
        setting_word = _SETTING_WORD.fullmatch(text, match.start(), match.start(1))
        start = match.start(1) if setting_word else match.start()
        spans.setdefault(match.start(1), (start, max(match.end(), unit_end)))
    return list(spans.values())


def stated_at(text: str, setting: Setting, start: int, end: int) -> bool:
    """The value written at ``start:end`` is one ``text`` states for ``setting``."""
    return any(start <= match.start(1) < end for match, _ in statements(text, setting))


def value_or_default(text: str, setting: Setting) -> float | None:
    """The value a law fills for ``setting``: the stated one, else the default; None when the
    question states one this reader cannot read (the law declines)."""
    if unread(text, setting):
        return None
    stated = stated_value(text, setting)
    return setting.default if stated is None else stated
