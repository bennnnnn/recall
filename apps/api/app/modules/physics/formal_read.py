"""A physics question written down as maths by a model, in any wording and any language.

No catalog law and no phrase list: the model writes what the question gives (each value with
its unit and the question's own words for it), what each part asks, the equations of the
physics that join them, and the relations the values must keep (a stated balance)
(``services.formal.problem.FormalProblem``). The server checks and solves that setup
(``services.formal.solve``); the model's own answer to each part comes with it, to be
compared.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from pint.errors import PintError

from app.core.config import Settings
from app.models.routing_lanes import ROUTING
from app.modules.physics.ask import (
    ask_clause,
    asked_dimensions,
    asked_unit,
    result_reading,
)
from app.modules.physics.bodies import SCHOOL_GRAVITY
from app.modules.physics.device_ratings import without_device_ratings
from app.modules.physics.extractors.surface_gravity import names_a_gravity, stated_gravity
from app.modules.physics.set_aside import excluded_inputs, states_excluded_part
from app.services.formal.answer import FormalAnswer, FormalValue, answer_of
from app.services.formal.maths import as_quantity, unit_registry
from app.services.formal.problem import FormalProblem
from app.services.formal.reader import FormalReading, read_setup, solved_reading
from app.services.stem.question_parts import part_named, statement_before_parts

_MAX_TOKENS = 1400

PROMPT = (
    "Write this physics question down as maths, as JSON. The question may be in any "
    "language and any wording; read what it means.\n"
    "Distinguish average velocity (signed displacement divided by elapsed time) from "
    "average speed (path length divided by elapsed time). A return to the start has zero "
    "displacement. Keep the sign of work and the named force doing it: W = F*d*cos(theta), "
    "theta the angle between that force and the displacement, so a force against the motion "
    "does negative work (a rope holding a load that is lowered, friction, a brake, gravity on "
    'a rising body: W = -F*d). A direction the question takes as positive ("take up as '
    'positive", "with east positive") signs every vector along it: a value stated the '
    "other way gets a minus in the equations (4 m/s west, east positive: p = m*(-v)), and so "
    "does gravity when up is positive. An acceleration said as speeding up has the "
    "velocity's sign, one slowing it down (braking, decelerating) the opposite sign: west "
    "at 8 m/s speeding up at 0.5 m/s^2, east positive, is v0 = -8 and a = -0.5. Apply "
    "absolute value to a requested magnitude after "
    "computing the signed quantity. With no axis stated for horizontal "
    "forces, take right/east as positive and left/west as negative in the net force and "
    "acceleration.\n"
    "\n"
    "givens: each value the question states, one entry each: symbol, value (the number "
    "exactly as the question writes it, digits only), unit (in standard symbols even when "
    "the question writes them in its own language or script, e.g. km/h, m/s^2, ohm, "
    'degree, degC, kPa; "" for a pure number), quote (the question\'s own words that '
    'state it, copied exactly, in the question\'s language, e.g. "100 km/h"). A count '
    'written in words is a given too ("two resistors" -> value 2). A standard constant the '
    "question does not state (g, c, G, the Earth's mass or radius, the speed of sound, "
    "water's density or specific heat) is a given with its standard value, constant true "
    "and no quote; air's or a vacuum's refractive index in a refraction question is "
    "value 1, constant true, quoted "
    'by the medium\'s name as the question writes it ("air"). Never invent '
    "any other value; when a value the answer needs is missing, solvable is false.\n"
    "Respect the interval over which a law applies. Braking ends at rest unless the body "
    "is driven in reverse. Use the stopped state for the remaining time. Equipment ratings "
    "are limits, not operating values (a fuse rating is not the current in the circuit).\n"
    "unknowns: the quantity asked, and every other symbol the equations use that is not a "
    "given, each with its unit.\n"
    'equations: the physics that joins them, one relation per entry, "lhs = rhs" in the '
    "symbols, with * / ** and sqrt sin cos tan asin acos atan exp log pi. Put no given "
    "value into an equation as a number: use its symbol (small factors like 2 or 1/2 are "
    "fine). An angle in degrees is a given in degree, and sin, cos and tan take it as it is; "
    "an angle asked in degrees is an unknown in degree, asin, acos or atan giving it as it is: "
    "never convert with pi/180 or 180/pi, the server converts. A value the question states "
    "for the sine, cosine or tangent of an angle (sin 37° = 0.6) is a given of its own, quoted, "
    "and the equations use it in place of that function of the angle. A temperature change is in "
    "delta_degC or K, a temperature in degC or K. A mirror or a lens is real-is-positive: its "
    "focal length is its size signed by the element, + for a concave mirror or a converging lens "
    "and - for a convex mirror or a diverging lens, whatever sign the question writes (in "
    "the equation, 1/(-f) = 1/d_o + 1/d_i for a diverging one); with no kind named, a minus "
    "the question writes means diverging. A virtual image's distance comes out negative.\n"
    "asked (always): one entry per value the question asks for, in order: part (the "
    'letter of a question asked in labelled parts, a to h, else ""), symbol (the unknown '
    "asked for), unit (the unit the question asks for it in, or the usual SI unit; a "
    'percentage, an efficiency or a percent change, in "%", its equation the plain ratio '
    '(no "* 100": the unit makes it a percentage)), answer (your own numeric answer, in '
    "that unit). A part that asks for no number (a meaning, an explanation) or changes a "
    'given ("if the mass doubles") is left out.\n'
    "For a relation plan with labelled parts, list each requested target in the question's "
    "part order and set its asked.quote to the exact words in that part.\n"
    "relations: for an average speed or velocity in one dimension from stated leg lengths "
    "and elapsed durations, use kind average_motion, quantity speed or velocity, legs "
    "(one entry per leg with distance symbol and sign 1 or -1 along one consistent axis), "
    "durations (the symbols of the elapsed times, a single symbol for a stated total), "
    "result (the asked symbol), and quote (the question's exact words asking for speed or "
    "velocity). Use a given twice if the question explicitly says a distance or duration "
    "is repeated. Copy each distance quote with its direction when stated. In each leg's "
    "direction_quote, copy just the direction from that distance quote in the question's "
    "language (east, l\u2019est, norte). Use equations: [] "
    "and checks: [] if these relations cover the entire problem, and put null in "
    "asked.answer. For any other setup use relations: [] and write equations as usual.\n"
    "checks: each relation the question's values must keep that no equation already "
    "uses: a balance, an equilibrium or a constant speed the question states (a lever "
    "said to balance: load times its arm = effort times its arm), a law its stated "
    "conditions impose between stated values (a fall from rest with no air resistance "
    "from h, said to land at v: v**2 = 2*g*h), or a bound a law sets on "
    "a value the question asks or gives (a machine's mechanical advantage at most its "
    'velocity ratio). Each is relation ("lhs = rhs", or with <=, >=) in the symbols, and '
    "meaning: why it must hold, in a few words in the question's language. [] when there "
    "is none. Never write an equation the answers need as a check.\n"
    "solvable: false when the message asks no value (a concept, an explanation), asks "
    "values of unrelated setups, lacks a value the answer needs, or would rest on an "
    "assumption the question does not make or doubts. A question whose values "
    "contradict each other is still solvable: write its equations and the check they "
    "break.\n"
    "missing: only when solvable is false because the question lacks a value the answer "
    "needs, or the answer would rest on an assumption the question does not make or says "
    "may not hold: each such value or assumption as a short noun phrase in the question's "
    'language, never a sentence ("the coefficient of friction", "the launch angle", "whether '
    'the acceleration was constant"), and never one the question states; else []. '
    "A standard constant (g, c, G, the mass or radius of the Earth or the Moon, "
    "the Sun's mass) is never missing: it is a given with constant true. Nor is a textbook "
    "idealisation the question leaves unsaid (no air resistance, free fall of a thrown or "
    "dropped body, a smooth or light part, a constant acceleration its wording implies).\n"
    "\n"
    'Example: "A car speeds up from 10 m/s to 30 m/s in 4 s. How far does it go?" -> '
    '{"solvable": true, "givens": [{"symbol": "u", "value": "10", "unit": "m/s", "quote": '
    '"10 m/s"}, {"symbol": "v", "value": "30", "unit": "m/s", "quote": "30 m/s"}, '
    '{"symbol": "t", "value": "4", "unit": "s", "quote": "4 s"}], "unknowns": [{"symbol": '
    '"d", "unit": "m"}], "equations": ["d = (u + v)/2*t"], "asked": [{"part": "", '
    '"symbol": "d", "unit": "m", "answer": 80}], "checks": []}'
)


async def read_physics_setup(
    settings: Settings,
    question: str,
    *,
    model_alias: str | None = None,
    usage: dict[str, int] | None = None,
) -> FormalProblem | None:
    """The model's setup of the question, or None when there is no read."""
    return await read_setup(
        settings,
        question,
        PROMPT,
        model_alias=model_alias or ROUTING.physics_setup,
        max_tokens=_MAX_TOKENS,
        usage=usage,
        label="physics",
    )


def _keeps_stated_gravity(setup: FormalProblem, question: str) -> bool:
    gravity = stated_gravity(question)
    if gravity is None:
        return True
    acceleration = result_reading("m/s^2")
    for given in setup.givens:
        kind = result_reading(given.unit)
        symbol = given.symbol.strip()
        names_gravity = symbol == "g" or symbol.casefold() == "gravity"
        standard_acceleration = (
            given.constant and kind and acceleration and kind[0] == acceleration[0]
        )
        if not (names_gravity or standard_acceleration):
            continue
        shown = stated_gravity(f"g = {given.value} {given.unit}")
        if shown is None or not math.isclose(shown, gravity):
            return False
    return True


# Earth's g as a setup writes it unstated, and only these: a range took Venus's 8.87 and
# Saturn's 10.4 for Earth's (review of the change).
_EARTH_G_WRITTEN = frozenset({9.8, 9.81, 9.807, 9.8067, 9.80665, 10.0})


def _school_gravity(setup: FormalProblem, question: str) -> FormalProblem:
    """g the question does not state is the one every reply takes, 9.81 m/s²
    (``reply_policy``): the setup wrote 9.8 for a skier's potential energy, so its working
    differed from the reply's "g = 9.81", the rebuild was refused (``rebuild_fits``), and the
    reply's 3600 J stood against the server's 11 760 J (live STEM check, 2026-12-18)."""
    # A g it states, or a world of its own (the Moon, Mars, another planet): its g is its own.
    if stated_gravity(question) is not None or names_a_gravity(question):
        return setup
    acceleration = result_reading("m/s^2")
    givens = []
    for given in setup.givens:
        kind = result_reading(given.unit)
        value = stated_gravity(f"g = {given.value} {given.unit}")
        earth = (
            given.constant
            and kind is not None
            and acceleration is not None
            and kind[0] == acceleration[0]
            and value is not None
            and value in _EARTH_G_WRITTEN
        )
        givens.append(
            given.model_copy(update={"value": str(SCHOOL_GRAVITY["earth"]), "unit": "m/s^2"})
            if earth
            else given
        )
    return setup.model_copy(update={"givens": givens})


def _uses_excluded_input(setup: FormalProblem, question: str) -> bool:
    """A nonzero given is a part the question sets aside, so the setup is no check. A formal
    symbol has no catalog identity and its unit does not tell (every resistor is in ohms, as an
    internal resistance is; ignored friction may be 2 N), so the question's own words around
    the number it quotes do.
    """
    from app.modules.physics.net_force import friction_coefficients

    excluded = excluded_inputs(question)
    if not excluded:
        return False
    coefficients = (
        {value for _start, value in friction_coefficients(question)} if "mu" in excluded else set()
    )
    for given in setup.givens:
        if given.constant:
            continue
        try:
            value = float(given.value)
        except ValueError:
            value = None
        if value == 0:
            continue
        if states_excluded_part(question, given.quote or given.value) or (
            value in coefficients and not given.unit
        ):
            return True
    return False


async def formal_reading(
    question: str, settings: Settings, *, model_alias: str | None = None
) -> FormalReading | None:
    """The question written down by the model and solved by the server; None with no read."""
    question = without_device_ratings(question)
    setup = await read_physics_setup(settings, question, model_alias=model_alias)
    if (
        setup is None
        or not _keeps_stated_gravity(setup, question)
        or _uses_excluded_input(setup, question)
    ):
        return None
    return await solved_reading(
        _school_gravity(setup, question), question, settings, label="physics"
    )


async def formal_answer(
    question: str, settings: Settings, *, model_alias: str | None = None
) -> FormalAnswer | None:
    """The server's answers to the question, worked out from the setup ``model_alias`` (the
    setup lane when None) writes, and the checks its values break; None with no read or a
    setup the server refuses. A part whose setup answer is not the server's is left out:
    that reading is not to be trusted."""
    reader = model_alias or ROUTING.physics_setup
    reading = await formal_reading(question, settings, model_alias=reader)
    answer = None if reading is None else answer_of(reading.result)
    if answer is None:
        return None
    answer = replace(answer, reader=reader)
    dimensions = set(asked_dimensions(question))
    # A reading whose one value is of a kind the question does not ask read another question:
    # held to that for the values it may replace a card with and those it may check one by.
    for values in (answer.values, answer.solved):
        units = result_reading(values[0].unit) if dimensions and len(values) == 1 else None
        if units is not None and units[0] not in dimensions:
            return None
    return _in_the_asked_unit(answer, question) if answer.values else answer


def _in_the_asked_unit(answer: FormalAnswer, question: str) -> FormalAnswer:
    """Each value of the asked unit's kind in that unit ("in km/h"), as a solver's card is
    (``answer_checks._in_the_asked_unit``): the setup's model may have written it in SI. A
    part's unit is the one its own words ask, else the one the question asks before its parts
    ("(a) … in m/s (b) … in km/h" are two units, review of #3114). Every conversion is the
    unit registry's own, on spellings it reads; a value it cannot convert surely stays as the
    setup wrote it (``_converted``)."""
    values = []
    for value in answer.values:
        unit = _asked_for(question, value.part)
        shown = None if unit is None else _converted(value, unit, question)
        values.append(value if shown is None else shown)
    return replace(answer, values=tuple(values))


def _converted(value: FormalValue, unit: str, question: str) -> FormalValue | None:
    """``value`` in ``unit``, or None to keep it as written: a spelling the registry does not
    read ("degrees Celsius", "kmh"), another kind, a rate of turning or cycling (Hz, rpm, rev/s
    and rad/s count one turn differently: 20 Hz is 1200 rpm, never 190.99), or a temperature
    that may be a change. A change converts with no offset (a 5 K rise is 5 °C, never
    -268.15 °C): written in a difference unit, or asked as one ("the change in temperature")."""
    if value.unit == unit:
        return None
    target, reading = result_reading(unit), result_reading(value.unit)
    if target is None or reading is None or reading[0] != target[0] or reading[0] in _TURNING:
        return None
    try:
        written, wanted = as_quantity(1.0, value.unit).units, as_quantity(1.0, unit).units
        if reading[0] == _TEMPERATURE:
            change = _a_change(value.unit, question, value.part)
            if change is None:
                return None
            if change:
                written, wanted = _difference(written), _difference(wanted)
        convert = _registry_conversion(written, wanted)
        numbers = [convert(number) for number in (value.value, value.low, value.high)]
    except (PintError, ValueError, ArithmeticError):  # a unit pint cannot read or convert
        return None
    if not all(math.isfinite(number) for number in numbers):
        return None
    return replace(value, value=numbers[0], low=numbers[1], high=numbers[2], unit=unit)


def _registry_conversion(written: Any, wanted: Any) -> Callable[[float], float]:
    registry = unit_registry()
    return lambda number: float(registry.Quantity(number, written).to(wanted).magnitude)


_TEMPERATURE = "[temperature]^1"
# A rate of turning or of cycles: pint counts a turn as 2π radians, so Hz and rpm disagree.
_TURNING = frozenset({"[time]^-1"})
_OFFSET = {"degree_Celsius": "delta_degC", "degree_Fahrenheit": "delta_degF"}


def _difference(units: Any) -> Any:
    name = _OFFSET.get(str(units))
    return units if name is None else unit_registry().Unit(name)


# The asked words say a difference: "the change in temperature", "by how much does it rise".
_CHANGE_WORDS = re.compile(
    r"\b(?:chang\w*|ris\w*|rose|drop\w*|fall\w*|fell|increas\w*|decreas\w*|differen\w*"
    r"|by\s+how\s+much|how\s+much\s+(?:hotter|warmer|cooler|colder))\b|\u0394",
    re.IGNORECASE,
)


def _a_change(unit: str, question: str, part: str) -> bool | None:
    """Whether a temperature is a difference: True for a difference unit or a change asked,
    False for a temperature asked ("its temperature in °C?"), None when what is asked is not
    found, and so not known."""
    if "delta" in unit.lower():
        return True
    words = part_named(question, part) if part else None
    clause = ask_clause(words or question)
    if clause is None:
        return None
    return _CHANGE_WORDS.search(clause) is not None


def _asked_for(question: str, part: str) -> str | None:
    """The unit the question asks ``part`` in: its own words' unit, else the one asked
    before its parts; the whole question's when the value is of no part. A part the
    question does not label as the setup did ("1." for "a") takes the stem's unit, if any."""
    if not part:
        return asked_unit(question)
    stem = statement_before_parts(question) or ""
    words = part_named(question, part)
    if words is None:
        return asked_unit(stem) if stem else None
    return asked_unit(words) or asked_unit(stem)
