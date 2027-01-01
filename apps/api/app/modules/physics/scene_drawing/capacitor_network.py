"""Read one flat capacitor bank across a stated DC supply."""

import itertools
import math
import re

from app.modules.physics.extractors.circuits import names_another_part
from app.modules.physics.extractors.counted_parts import counted_items
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solvers.circuit_scenes import capacitor_scene

_CAP = re.compile(r"\bcapacitors?\b", re.I)
_CAPACITY = re.compile(r"\bcapacit(?:ors?|ances?)\b", re.I)
_WIRING = re.compile(r"\b(series|parallel)\b", re.I)
_SOURCE = re.compile(r"\s*(?:dc\s+)?(?:battery|source|supply|cell)\b", re.I)
_FEED = re.compile(r"\b(?:across|(?:supply|battery|source)(?: voltage)?(?: of| is| =)?)\s*$", re.I)
_LINK = re.compile(
    r"\s*(?:capacitor\s*)?(?:,\s*(?:and\s+)?|and\s+"
    r"|(?:(?:is|are)\s+)?(?:(?:connected|wired|placed|joined)\s+)?in\s+(?:series|parallel)\s+with\s+)"
    r"(?:a\s+)?",
    re.I,
)
# "1, 2 and 3 µF": a size in the list that carries no unit was not read.
_UNREAD_SIZE = re.compile(r"(?<![\w.])\d[\d.]*\s*(?:,|and\b)", re.I)
_OTHER = re.compile(
    r"\b(?:resist\w*|induct\w*|coil\w*|ac|rms|alternating|sinusoidal|batteries|cells|sources|supplies|"
    r"or|not|instead|then|another|extra|additional|equivalent of|"
    r"short(?:s|ed|ing)?|short[- ]circuit\w*|bypass\w*|remov\w*|replac\w*|insert\w*|dielectric)\b",
    re.I,
)


# "Across the first capacitor", "across the 3 µF capacitor": a supply on part of the bank.
_ACROSS_ONE = re.compile(
    r"\bacross\s+(?:only\s+)?(?:the\s+)?(?:first|second|third|fourth|last|one|either|single"
    r"|smaller|larger|\d[\d.]*\s*[a-z\u00b5\u03bc]*f\s+capacitor)\b",
    re.I,
)


def capacitor_network(stated: Stated) -> SimulationBlockSpec | None:
    text = stated.text
    if not _CAP.search(text) or _OTHER.search(text) or names_another_part(_CAPACITY.sub("", text)):
        return None
    if _ACROSS_ONE.search(text):
        return None
    wiring = _WIRING.findall(text.lower())
    if len(wiring) != 1:
        return None
    series = wiring[0] == "series"
    caps = [g for g in stated.left if g.dimension == dimension_of("F")]
    volts = [g for g in stated.left if g.dimension == dimension_of("V")]
    if len(volts) != 1 or len(caps) + 1 != len(stated.left):
        return None
    unread = list(text)
    for given in stated.left:
        unread[given.start : stated.after_at(given)] = " " * (stated.after_at(given) - given.start)
    if _UNREAD_SIZE.search("".join(unread)):
        return None
    supply = volts[0]
    if not _SOURCE.match(text[stated.after_at(supply) :]) and not _FEED.search(
        text[: supply.start]
    ):
        return None
    voltage = supply.si
    if not voltage or not math.isfinite(voltage) or voltage < 0:
        return None
    values = [g.si for g in caps if g.si and g.si > 0 and math.isfinite(g.si)]
    if not values or len(values) != len(caps):
        return None
    # Each part needs its own value, or a stated multiplicity applying to one value.
    counts = [item for item in counted_items(text) if item.noun == "capacitors"]
    if len(counts) > 1 or len(_CAP.findall(text)) > len(values):
        return None
    if counts and (count := counts[0].count):
        if (
            len(values) == 1
            and len(counts[0].each) == 1
            and counts[0].each[0].dimension == dimension_of("F")
            and count <= 6
        ):
            values *= count
        elif count != len(values) or counts[0].each:
            return None
    if not 2 <= len(values) <= (6 if series else 4):
        return None
    for left, right in itertools.pairwise(caps):
        if not _LINK.fullmatch(text[stated.after_at(left) : right.start]):
            return None
    try:
        return capacitor_scene(values, voltage, series)
    except ValueError:
        return None
