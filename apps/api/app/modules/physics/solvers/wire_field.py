"""The magnetic field round a long straight wire, as its picture: circles round the wire.

"a long straight wire carries 20 A. magnetic field 10 cm away?" then "show the field lines
around the wire" drew nothing (physics round, 2026-12-17): the field picture drew only an
electric field. The textbook's picture is the wire end-on, a dot for a current out of the
page or a cross for one into it, its field's lines circles round it, farther apart farther
out (the field weakens as 1/r), each with an arrowhead the right-hand rule turns:
anticlockwise round a current out of the page, clockwise round one into it.
"""

from __future__ import annotations

import math

from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.schemas.field_lines import (
    FIELD_LABEL_MAX,
    FieldArrow,
    FieldSpec,
    FieldWire,
)

# The circles' radii in the picture's units: wider gaps farther out, as the field weakens;
# the first wide enough to leave the wire's label under it clear (review of #3126).
_RADII = (1.5, 2.0, 2.6, 3.3)
# Where each circle's arrowhead sits, so no two line up.
_ARROW_AT = (45.0, 225.0, 135.0, 315.0)
_POINTS = 73
_WIRE = 0.14
_VIEW = 3.6

# The phone's canvas (``lib/physics/optics.ts``) is at most 240 px tall with 16 px inside
# each edge, so this square picture's units draw at no fewer px than this.
_PX_PER_UNIT = (240 - 2 * 16) / (2 * _VIEW)
# Its labels (``FieldDiagram.tsx``): 12 px text, the baseline 4 px plus a line under the
# wire's edge, 3 px of descent, a 1.5 px halo; a line is 1.5 px wide.
_FONT_PX = 12.0
_LABEL_BOTTOM_PX = _WIRE * _PX_PER_UNIT + 4 + _FONT_PX + 3 + 1.5
_LABEL_HALF_WIDTH_PX = math.sqrt((_RADII[0] * _PX_PER_UNIT - 0.75) ** 2 - _LABEL_BOTTOM_PX**2) - 1.5
# A label's characters, at least as wide as the diagrams' face (Source Sans 3) draws them,
# in ems: narrow ones by name, every digit and "=" half an em, any other a wide letter's.
_NARROW_EM = {" ": 0.2, ".": 0.25, "I": 0.27}
_DIGIT_EM = 0.5
_WIDE_EM = 0.85


def _fits(label: str) -> bool:
    """The label fits under the wire inside the first circle."""
    ems = sum(
        _NARROW_EM.get(char, _DIGIT_EM if char.isdigit() or char == "=" else _WIDE_EM)
        for char in label
    )
    return len(label) <= FIELD_LABEL_MAX and ems * _FONT_PX <= 2 * _LABEL_HALF_WIDTH_PX


def _round(value: float) -> float:
    return round(value, 4)


def wire_field_scene(out_of_page: bool, current: str | None, alt: str) -> SimulationBlockSpec:
    """The wire's field picture: ``current`` labels the wire ("I = 20 A"), when given and
    it fits inside the first circle; a wider one leaves the wire unlabelled."""
    turn = 1.0 if out_of_page else -1.0
    lines = [
        [
            [
                _round(r * math.cos(2 * math.pi * i / (_POINTS - 1))),
                _round(r * math.sin(2 * math.pi * i / (_POINTS - 1))),
            ]
            for i in range(_POINTS)
        ]
        for r in _RADII
    ]
    arrows = []
    for r, degrees in zip(_RADII, _ARROW_AT, strict=True):
        angle = math.radians(degrees)
        arrows.append(
            FieldArrow(
                at=[_round(r * math.cos(angle)), _round(r * math.sin(angle))],
                dx=_round(-turn * math.sin(angle)),
                dy=_round(turn * math.cos(angle)),
            )
        )
    field = FieldSpec(
        wires=[
            FieldWire(
                at=[0.0, 0.0],
                current=1 if out_of_page else -1,
                radius=_WIRE,
                label=current if current is not None and _fits(current) else None,
            )
        ],
        lines=lines,
        arrows=arrows,
    )
    return SimulationBlockSpec(
        type="field",
        title="Magnetic Field",
        title_key="magnetic_field",
        x_min=-_VIEW,
        x_max=_VIEW,
        y_min=-_VIEW,
        y_max=_VIEW,
        field=field,
        alt=alt,
    )
