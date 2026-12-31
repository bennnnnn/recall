"""A single isobar on a pressure\u2013volume plot. Work is its signed area."""

from __future__ import annotations

import math
import re

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.display import given_number
from app.modules.physics.scene_drawing.describe import conditional_setup
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.turn_reading.see_request import asks_for_a_drawing, asks_to_see
from app.services.law_binding.ask import ASK_VERBS

_PV = re.compile(
    r"\b(?:p\s*[-\u2013\u2212]?\s*v|pressure\s*(?:[-\u2013]|vs\.?|versus|against)\s*volume)\b", re.I
)
_ISOBAR = re.compile(
    r"\b(?:isobaric(?:ally)?|(?:constant|fixed|uniform) pressure"
    r"|pressure (?:is |remains |held )?constant)\b",
    re.I,
)
_OTHER_PATH = re.compile(
    r"\b(?:cycle|isothermal\w*|adiabatic\w*|isochoric\w*|stages?|variable|varying)\b", re.I
)
_NEGATED_CONSTRAINT = re.compile(
    r"(?:\b(?:non|not|never|no|without)\b|n['\u2019]t\b)"
    r"[\s\-\u2010-\u2014]*(?:\w+\s+){0,4}(?:constant|fixed|uniform|isobaric\w*)\b",
    re.I,
)
_SEQUENCE = re.compile(r"\b(?:then|subsequently|afterwards?)\b[,\s]*", re.I)


def _single_isobar(question: str) -> bool:
    """Require an affirmative constraint. Separate ordered tasks from ordered states."""
    if (
        not _ISOBAR.search(question)
        or _OTHER_PATH.search(question)
        or _NEGATED_CONSTRAINT.search(question)
    ):
        return False
    for clause in _SEQUENCE.split(question)[1:]:
        if not (ASK_VERBS.match(clause) or asks_for_a_drawing(clause) or asks_to_see(clause)):
            return False
    return True


def pressure_volume_path(question: str) -> GraphBlockSpec | None:
    """An ordered pair of volumes at one pressure. A heat transfer does
    not affect the P-V path. No inference from two unordered states."""
    if not _PV.search(question) or not _single_isobar(question):
        return None
    if conditional_setup(question):
        return None
    stated = Stated.of(question)
    volumes = [v for v in stated.left if v.dimension == dimension_of("m^3")]
    pressures = [p for p in stated.left if p.dimension == dimension_of("Pa")]
    rest = [g for g in stated.left if g not in pressures + volumes]
    if len(volumes) != 2 or len(pressures) != 1:
        return None
    if rest and (len(rest) != 1 or rest[0].dimension != dimension_of("J")):
        return None
    start, end = volumes
    before = stated.text[: start.start]
    between = stated.text[stated.after_at(start) : end.start]
    if not re.search(r"\bfrom\s*$", before, re.I) or not re.fullmatch(r"\s*to\s*", between, re.I):
        return None
    p, v1, v2 = pressures[0].si, start.si, end.si
    if p is None or v1 is None or v2 is None or min(p, v1, v2) <= 0 or v1 == v2:
        return None
    # kPa times litres gives joules. Playback follows the actual process direction.
    work = p * (v2 - v1)
    if not all(math.isfinite(x) for x in (work, v1 * 1000, v2 * 1000)):
        return None
    points = [[(v1 + (v2 - v1) * i / 40) * 1000, p / 1000] for i in range(41)]
    return GraphBlockSpec(
        type="trajectory",
        variable="V",
        expr="P(V)",
        points=points,
        x_min=min(v1, v2) * 1000,
        x_max=max(v1, v2) * 1000,
        x_label="V (L)",
        y_label="P (kPa)",
        shade_to_zero=True,
        title=f"Work by gas = {given_number(work)} J",
    )
