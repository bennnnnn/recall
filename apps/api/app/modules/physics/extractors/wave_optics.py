"""Bind optical data by physical role. Each measurement is used exactly once."""

from __future__ import annotations

import re

from app.modules.physics.ask import ask_clause
from app.modules.physics.givens import PHYSICS_UNITS
from app.modules.physics.picture_requests import without_picture_requests
from app.modules.physics.schemas import PhysicsIntent
from app.services.law_binding.fit import read_givens

_INDEX = re.compile(
    r"\b(?:n([12₁₂]?)|refractive index|index of refraction)\s*(?:=|is|of|:)?\s*$", re.I
)
_SOURCE = re.compile(r"\b(?:from|in)\b", re.I)
_DESTINATION = re.compile(r"\b(?:to|into|enters?|hits?|strikes?)\b", re.I)


# "Question 3: …", "3) …": the exercise's number is no measurement.
_EXERCISE = re.compile(
    r"^\s*(?:(?:question|problem|exercise|example|q)\.?\s*\d+[a-z]?\s*[:.)]|\d+[.)])\s+", re.I
)
# The other angles of Brewster's setup: the refracted ray's, and the one between the rays.
_ANOTHER_ANGLE = re.compile(r"\b(?:refract(?:ed|ion)|transmi\w+|between)\b", re.I)


def brewster(text: str) -> PhysicsIntent | None:
    """Numbered indices name their medium even in reverse order. Unnumbered
    indices require a directed transition between the two stated media."""
    text = _EXERCISE.sub("", text)
    if _ANOTHER_ANGLE.search(ask_clause(text) or ""):
        return None
    givens = read_givens(text, PHYSICS_UNITS)
    if len(givens) != 2 or any(g.unit or g.value <= 0 for g in givens):
        return None
    first, second = givens
    keys = []
    for g in givens:
        found = _INDEX.search(text[: g.start])
        if not found:
            return None
        keys.append((found[1] or "").translate(str.maketrans("₁₂", "12")))
    transition = bool(
        _SOURCE.search(text[: first.start]) and _DESTINATION.search(text[first.end : second.start])
    )
    if keys == ["", ""] and transition:
        keys = ["1", "2"]
    if set(keys) != {"1", "2"} or (keys[0] == "2" and transition):
        return None
    if first.value == second.value:
        return None
    params = {"n" + key: g.value for key, g in zip(keys, givens, strict=True)}
    return PhysicsIntent(
        kind="optics",
        physics_op="brewster_angle",
        physics_params=params,
        physics_units={"n1": "", "n2": ""},
        operation="solve",
    )


# Bind only adjacent labels. In particular a slit width cannot double as
# a distance to the screen, and a single slit has no slit separation.
_PREFIX = re.compile(
    r"\b(?:(?P<wavelength>wavelength)|(?P<L>screen(?: distance)?|distance to the screen)"
    r"|(?P<separation>(?:slit )?separation|slits? separated by|slits)"
    r"|(?P<width>slit width|aperture|width of (?:the )?slit))\s*(?:is|are|of|=|:)?\s*$",
    re.I,
)
_SUFFIX = re.compile(
    r"\s*(?:(?P<wavelength>light|wavelength)|(?P<L>from the (?:screen|slits?)|away)"
    r"|(?P<separation>apart|slit separation)|(?P<width>wide|slit width))\b",
    re.I,
)


# The two forward laws have length-valued outputs. Dimensions alone cannot
# distinguish a full width from a radius, or one period from several.
_CENTRAL = r"central (?:maximum|(?:bright )?(?:band|fringe|peak))"
_TARGET = {
    "diffraction_central_width": (
        rf"(?:full )?(?:central width|{_CENTRAL} width|width of (?:the )?{_CENTRAL})"
    ),
    "double_slit_fringe_spacing": (
        r"fringe (?:spacing|separation|width)|(?:spacing|distance|separation) "
        r"(?:of|between) (?:the )?(?:(?:bright|dark) )?fringes|(?:spacing|distance|separation) "
        r"(?:of|between) (?:two )?(?:adjacent|successive|consecutive) "
        r"(?:(?:bright|dark) )?(?:fringes|maxima|minima)"
    ),
}


def asks_for_slit_result(text: str, operation: str) -> bool:
    """The catalogue and the named law must agree on the whole quantity."""
    target = " ".join((ask_clause(without_picture_requests(text)) or "").split())
    match = re.fullmatch(
        rf"(?:(?:is|['\u2019]s) )?(?:the )?(?:{_TARGET[operation]})(?: in (?P<unit>[a-zµμ]+))?"
        # The setup may follow its ask: "the central width in single slit diffraction with ...".
        r"(?:,? (?:in|for|with|when|if) .*)?",
        target.rstrip(" .?!,"),
        re.I,
    )
    return match is not None and (match["unit"] is None or _is_length(match["unit"]))


def _is_length(unit: str) -> bool:
    read = read_givens(f"1 {unit}", PHYSICS_UNITS)
    return bool(read) and read[0].dimension == "[length]^1"


def separation_is_a_width(text: str, separation: float) -> bool:
    """ "The slits are 0.2 mm wide" states no distance between them, whichever reader took it."""
    return any(
        g.value == separation
        and (after := _SUFFIX.match(text[g.end :].lstrip().removeprefix(g.unit))) is not None
        and after.lastgroup == "width"
        for g in read_givens(text, PHYSICS_UNITS)
    )


def _slit(text: str, op: str, size: str) -> PhysicsIntent | None:
    text = _EXERCISE.sub("", text)
    givens = read_givens(text, PHYSICS_UNITS)
    if len(givens) != 3:
        return None
    params: dict[str, float] = {}
    units: dict[str, str] = {}
    for g in givens:
        if g.si is None or g.value <= 0 or g.dimension != "[length]^1":
            return None
        before = _PREFIX.search(text[: g.start])
        after = _SUFFIX.match(text[g.end :].lstrip().removeprefix(g.unit))
        roles = {m.lastgroup for m in (before, after) if m}
        if len(roles) != 1:
            return None
        role = roles.pop()
        key = "d" if role == size else role
        if key not in {"wavelength", "L", "d"} or key in params:
            return None
        params[key] = g.value
        units[key] = g.unit
    return PhysicsIntent(
        kind="optics", physics_op=op, physics_params=params, physics_units=units, operation="solve"
    )


def double_slit(text: str) -> PhysicsIntent | None:
    return _slit(text, "double_slit_fringe_spacing", "separation")


def single_slit(text: str) -> PhysicsIntent | None:
    return _slit(text, "diffraction_central_width", "width")
