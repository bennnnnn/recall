# ruff: noqa: RUF001 -- questions write curly apostrophes, rho and thin spaces.
"""The value a question states for a setting a law would otherwise fill on its own.

A law that needs g, the speed of sound, water's density or specific heat or the atmosphere's
pressure fills it from a table when the question gives none. When the question does state
it, by its name or its symbol, with a number, with or without a unit, that value is the one
the solve works with: "an ambulance siren at 700 Hz approaches you at 30 m/s … speed of sound
340" was solved at 343 m/s and checked, 767.09 Hz for 767.74 Hz (physics round, 2026-12-17).

One reader reads every such statement, in the shapes g's reader always read ("g = 10",
"take g as 10 m/s²", "gravity is 9.8", "use 10 N/kg for g"), each setting by its own names
(``Setting``): its symbol needs a joiner ("g = 10", "g is 10"), its words may take a place
("the speed of sound in air is 330 m/s") and a joiner or none ("speed of sound 340"), and a
value may come first ("340 m/s for the speed of sound"). A unit after the value is read by
the shared table as the setting's kind; one of another kind is another quantity ("gravity of
5 kg" is a mass), and one nothing reads is a statement left unread (``unread``), which the
law declines rather than fill the default (``request.complete_physics_intent``).
"""

from __future__ import annotations

import math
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
from app.modules.physics.schemas import PhysicsIntent
from app.services.solving import SolveServiceError

_NUMBER = r"(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
# How a stated value is joined to its name: "is", "equals", "is equal to", "of", "=". "the
# acceleration due to gravity is equal to 1.63 m/s2" was read as no g (g7-047, #2491).
_IS = r"(?:of|=|equals?|equal\s+to|(?:is|was)(?:\s+(?:equal\s+to|taken\s+as|about|approximately))?)"
# A joiner a symbol needs: "g = 10", "g ≈ 9.8", "g: 9.81", "g as 10", "g to be 10" (Claude on
# #2491: "Take g as 10 m/s²" was dropped, 19.6 N for 20 N).
_SYMBOL_JOINER = rf"(?:{_IS}|≈|~|:|\bas\b|\bto\s+be\b)"
# Where the words may say the setting holds: "the speed of sound in air", "gravity on the
# Moon", "water's density at 4 °C" is no place (a number follows), so two words at most.
_PLACE = r"(?:\s+(?:in|on|at|through|near)\s+(?:the\s+)?[a-z]+(?:\s+[a-z]+)?)?"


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

    @property
    def patterns(self) -> tuple[re.Pattern[str], ...]:
        return _patterns(self)


_COMPILED: dict[Setting, tuple[re.Pattern[str], ...]] = {}


def _patterns(setting: Setting) -> tuple[re.Pattern[str], ...]:
    compiled = _COMPILED.get(setting)
    if compiled is None:
        found = []
        if setting.symbol:
            found.append(
                re.compile(
                    rf"(?<![\w\\]){setting.symbol}\s*{_SYMBOL_JOINER}\s*{_NUMBER}", re.IGNORECASE
                )
            )
        found.append(named_value(setting.words))
        # Started where a number starts, never inside one (tried from every digit of a run,
        # the search was quadratic), and only its own unit between it and the label: "μ =
        # 0.5 (10 N/kg for g)" is 10, never the 0.5 before it (Gemini on #2491).
        found.append(
            re.compile(
                rf"(?<![\d.]){_NUMBER}\s*(?:{setting.unit})?\s*\b(?:as|for)\s+(?:the\s+)?"
                rf"(?:{setting.labels})",
                re.IGNORECASE,
            )
        )
        compiled = _COMPILED[setting] = tuple(found)
    return compiled


def named_value(words: str) -> re.Pattern[str]:
    """A value after one of ``words``, a place between them allowed: "the speed of sound in
    air is 330", "speed of sound 340", "Planck's constant = 6.63e-34"."""
    return re.compile(
        rf"\b(?:{words}){_PLACE}\s*,?\s*(?:{_IS}|\bas\b|\bto\s+be\b|:)?\s*{_NUMBER}",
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
    r"|sound\s+velocity|sound\s+travels(?:\s+at)?",
    labels=r"(?:speed|velocity)\s+of\s+sound\b|sound(?:['’]s)?\s+speed\b",
    unit=VELOCITY_UNIT_PATTERN,
    default=343.0,
)
WATER_DENSITY = Setting(
    key="rho",
    symbol=r"(?:ρ|rho)_\{?w(?:ater)?\}?",
    words=r"density\s+of\s+(?:the\s+)?(?:fresh\s+|pure\s+)?water|water(?:['’]s)?\s+density",
    labels=r"(?:the\s+)?density\s+of\s+(?:the\s+)?water\b|water(?:['’]s)?\s+density\b",
    unit=r"kg\s*/\s*m\s*(?:\^?\s*3|³)|g\s*/\s*(?:cm\s*(?:\^?\s*3|³)|m[lL])",
    default=WATER_DENSITY_DEFAULT,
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
)
ATMOSPHERE = Setting(
    key="pres_atm",
    symbol=r"P_\{?atm\}?",
    words=r"atmospheric\s+pressure|(?:the\s+)?pressure\s+of\s+the\s+atmosphere"
    r"|(?:the\s+)?atmosphere(?:['’]s)?\s+pressure",
    labels=r"(?:the\s+)?atmospheric\s+pressure\b|(?:the\s+)?pressure\s+of\s+the\s+atmosphere\b",
    unit=r"k?Pa|atm|bar|mm\s*Hg|N\s*/\s*m\s*(?:\^?\s*2|²)",
    default=SEA_LEVEL_PRESSURE,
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


# A unit written after a value that the table did not take whole: a run with a slash, a dot
# or a power in it ("kJ/(kg·K)"), never a word ("340 and").
_UNIT_LIKE = re.compile(r"[ \t]*[A-Za-z\u00b5\u03bc\u03a9\u00b0][^\s,;?!]*[/\u00b7^]")


def _all_statements(text: str, setting: Setting) -> Iterator[tuple[re.Match[str], str]]:
    """Every value ``text`` states for ``setting``, with the unit written after it ("" when
    none is), never a value whose symbol is the unit of the number before it ("500 g")."""
    lone = re.compile(rf"{setting.symbol}\b", re.IGNORECASE) if setting.symbol else None
    for pattern in setting.patterns:
        for match in pattern.finditer(text):
            if (
                lone is not None
                and lone.match(match.group())
                and _AFTER_A_NUMBER.search(text[max(0, match.start() - 12) : match.start()])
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
        spans.setdefault(match.start(1), (match.start(), max(match.end(), unit_end)))
    return list(spans.values())


def setting_spans(text: str) -> list[tuple[int, int]]:
    """Where ``text`` states a value for any setting: a setting for whichever law needs it,
    never a given competing with the law's own (``accounting``)."""
    return [span for setting in SETTINGS for span in stated_spans(text, setting)]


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


def fills_a_default(intent: PhysicsIntent, text: str) -> bool:
    """``intent`` holds a setting's default (or a constant's own value) where ``text`` states
    another for it, or states one this reader cannot read: the one gate every reading passes
    (``request.complete_physics_intent``), so no law ever shows its default checked over the
    question's own value, whichever reader filled it."""
    from app.modules.physics.expression import stated_constant_values
    from app.modules.physics.solvers.si import PARAM_SI_DIMENSIONS, params_in_si

    try:
        si = params_in_si(intent)
    except SolveServiceError:
        return False
    kinds = {name: _kind(PARAM_SI_DIMENSIONS.get(name, "")) for name in si}
    for setting in SETTINGS:
        kind = _kind(PARAM_SI_DIMENSIONS.get(setting.key, ""))
        own = [value for name, value in si.items() if kind is not None and kinds[name] == kind]
        if not own:
            continue  # the law fills no value of the setting's kind
        if unread(text, setting):
            return True
        if _over(own, setting.default, stated_value(text, setting)):
            return True
    for default, stated, unit in stated_constant_values(text):
        kind = _kind(unit)
        own = [value for name, value in si.items() if kind is not None and kinds[name] == kind]
        if _over(own, default, stated):
            return True
    return False


def _over(own: list[float], default: float, stated: float | None) -> bool:
    """The default is among ``own`` and the stated value, another, is not."""
    if stated is None or _same(stated, default):
        return False
    return any(_same(value, default) for value in own) and not any(
        _same(value, stated) for value in own
    )


def _same(one: float, two: float) -> bool:
    return math.isclose(abs(one), abs(two), rel_tol=1e-9)


def _kind(unit: str) -> object | None:
    from app.services.units import get_unit_registry

    if not unit:
        return None
    try:
        return get_unit_registry()(unit).dimensionality
    except Exception:  # pint: a unit it cannot read has no kind to hold a default to
        return None
