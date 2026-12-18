"""A cell with its internal resistance driving one resistor, drawn from the question's values.

"A 6 V battery with internal resistance 0.5 Ω is connected to a 2.5 Ω resistor. Current
and terminal voltage?" then "draw the circuit" got "I couldn't draw this diagram." (physics
round, 2026-12-17, T11 #2): a network of resistors on one ideal supply is all the
circuit block drew, and an internal resistance makes another circuit. The textbook draws
it as the cell's own resistor r in series with the load R, so the read names it apart:

    {"kind": "circuit", "arrangement": "series", "supply": "6 V", "internal": "0.5 Ω",
     "resistors": ["2.5 Ω"]}

The supply is the emf, of one cell, never a terminal voltage or a p.d. and never asked
for. Every value must be one the question states, the internal one
where the words say "internal resistance", and every resistance and voltage the question
states one of them; the current is the server's, I = ε / (R + r). A second load, a meter or
a switch is another circuit, and draws nothing.
"""

from __future__ import annotations

import re

from app.modules.physics.display import GIVEN_FIGURES, plain_number
from app.modules.physics.extractors.circuits import names_another_part
from app.modules.physics.scene_drawing.relation_laws import si
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import (
    CircuitNode,
    CircuitSource,
    CircuitSpec,
    SimulationBlockSpec,
)
from app.services.law_binding.givens import Given

# The words that name the cell's own resistance, and how far after them its value may sit
# ("internal resistance of 0.5 Ω", "internal resistance r = 0.5 Ω").
_INTERNAL = re.compile(r"\binternal\s+resistance\b", re.IGNORECASE)
_REACH = 24
# The cell's own words, which are no other part of the circuit: its emf and its resistance.
_CELL_WORDS = re.compile(r"\binternal\s+resistance\b|\be\.?m\.?f\.?(?=\W|$)", re.IGNORECASE)
_KINDS = frozenset(kind for kind in (dimension_of("Ω"), dimension_of("V")) if kind)
# More than one cell: "two cells", "cells in series", "each of emf 6 V" (review of #3120,
# round 2: two 6 V cells in series were drawn as one, I = 2 A where 3.43 A is right).
_SEVERAL_CELLS = re.compile(r"\b(?:cells|batteries)\b|\beach\b", re.IGNORECASE)
# A voltage that is no emf: across the terminals, a p.d., a voltmeter's reading; or the emf
# itself asked for ("the p.d. across its terminals is 5 V. Find the emf" drew ε = 5 V).
_NOT_THE_EMF = re.compile(
    r"\b(?:terminals?|p\.?\s?d\b|potential\s+difference|voltmeter|across|reads?|drops?)\b",
    re.IGNORECASE,
)
_EMF_ASKED = re.compile(
    r"\b(?:find|calculate|determine|work\s+out|what\s+is|what's)\s+(?:the\s+|its\s+)?"
    r"(?:e\.?m\.?f|electromotive)",
    re.IGNORECASE,
)


def cell_circuit(
    supply: str | None, internal: str, resistors: list[str], text: str
) -> list[SimulationBlockSpec]:
    """The cell, its internal resistance and its one load, when ``text`` states each of them
    and no other resistance, voltage or part; none otherwise."""
    if supply is None or len(resistors) != 1 or _INTERNAL.search(text) is None:
        return []
    if _SEVERAL_CELLS.search(text) is not None or _EMF_ASKED.search(text) is not None:
        return []
    if names_another_part(_CELL_WORDS.sub(" ", text)):
        return []
    stated = Stated.of(text)
    own = _internal(stated, internal)
    emf = stated.take(supply, "V")
    # The supply's own clause names no terminal voltage, p.d. or meter reading.
    if emf is not None and _NOT_THE_EMF.search(text[max(0, emf.start - _REACH) : emf.start]):
        return []
    load = stated.take(resistors[0], "Ω")
    if own is None or emf is None or load is None or si(own) < 0 or si(load) <= 0:
        return []
    if any(given.dimension in _KINDS for given in stated.left if not stated.restated(given)):
        return []
    return [_drawn(si(emf), si(own), si(load))]


def _internal(stated: Stated, written: str) -> Given | None:
    """The stated resistance ``written`` names, where the words say it is the internal one:
    the first resistance after "internal resistance", never one past it ("internal
    resistance 0.5 Ω, load 2.5 Ω": the load's is no internal one, review of #3120)."""
    ohms = dimension_of("Ω")
    for given in stated.equal_to(written, "Ω"):
        start = max(0, given.start - _REACH - 20)
        found = list(_INTERNAL.finditer(stated.text[start : given.start]))
        if not found or given.start - (start + found[-1].end()) > _REACH:
            continue
        opened = start + found[-1].end()
        between = [
            other
            for other in [*stated.taken, *stated.left]
            if other.dimension == ohms and opened <= other.start < given.start
        ]
        if not between:
            stated.left.remove(given)
            stated.taken.append(given)
            return given
    return None


def _drawn(emf: float, internal: float, load: float) -> SimulationBlockSpec:
    current = emf / (internal + load)
    shown = plain_number(current)
    e_label = f"{plain_number(emf, GIVEN_FIGURES)} V"
    r_label = f"{plain_number(internal, GIVEN_FIGURES)} Ω"
    load_label = f"{plain_number(load, GIVEN_FIGURES)} Ω"
    spec = CircuitSpec(
        source=CircuitSource(label=f"ε = {e_label}"),
        load=CircuitNode(
            series=[
                CircuitNode(part="resistor", label=f"r = {r_label}"),
                CircuitNode(part="resistor", label=f"R = {load_label}"),
            ]
        ),
        current=f"I = {shown} A",
    )
    terminal = plain_number(current * load)
    alt = (
        f"A cell of emf {e_label} with internal resistance {r_label} drives {shown} A "
        f"through {load_label}; its terminal voltage is {terminal} V."
    )
    return SimulationBlockSpec(
        type="circuit", title="Circuit", title_key="circuit", circuit=spec, alt=alt
    )
