"""Bind a closed picture vocabulary to the user's measurements before drawing."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from itertools import product

from app.modules.physics.extractors.quantum import specifies_nuclear_charge
from app.modules.physics.extractors.wave_optics import double_slit
from app.modules.physics.givens import scan_givens
from app.modules.physics.numbers import normalize_physics_numbers
from app.modules.physics.scene_drawing.schematics.electric import diode, transformer
from app.modules.physics.scene_drawing.schematics.radiation import hydrogen, parallax, spectrum
from app.modules.physics.scene_drawing.schematics.transport import flow, slits, sound
from app.modules.physics.scene_drawing.values import dimension_of, plain_text
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solvers.si import params_in_si
from app.services.law_binding.givens import Given
from app.services.solving import SolveServiceError

_PIPE = {
    f"{end}_{role}": unit
    for end in ("inlet", "outlet")
    for role, unit in (("radius", "m"), ("diameter", "m"), ("area", "m²"), ("speed", "m/s"))
}
_COILS = {
    f"{side}_{role}": unit
    for side in ("primary", "secondary")
    for role, unit in (("turns", ""), ("voltage", "V"), ("current", "A"))
}
_DIODE = {"supply": "V", "drop": "V", "resistance": "Ω"}
_ROLES = {"pipe": _PIPE, "transformer": _COILS, "diode": _DIODE}
_LEVEL = re.compile(r"(?<!\w)n\s*=\s*(\d{1,3})(?!\.\d|\w)", re.I)
_LEVEL_LINK = re.compile(r"\s*(?:to|→|->|\\to|\\rightarrow)\s*", re.I)
_BINDING = re.compile(r"-(\d{1,2}(?:\.\d+)?)\s*eV\s*/\s*n(?:²|\^2)", re.I)
_TWO_SLITS = re.compile(r"\b(?:two|double|2)[ -]+slits?\b", re.I)
_ARCSECOND = re.compile(r'^\s*(?:arc[\s-]?(?:seconds?|sec)\b|[″"])', re.I)


def _bind(system: str, data: dict[str, str], question: str) -> dict[str, float] | None:
    """All quantities used once. A model cannot invent a value, prefix or dimension."""
    slots = _ROLES[system]
    left = scan_givens(question)
    if len(data) != len(left) or not data.keys() <= slots.keys():
        return None
    candidates: dict[str, list[Given]] = {}
    for role in sorted(data):
        raw = normalize_physics_numbers(plain_text(data[role]))
        if not raw:
            return None
        amounts = scan_givens(raw)
        if len(amounts) != 1:
            return None
        item = amounts[0]
        if role.endswith("_turns"):
            # The count is unitless in the contract. A noun following the
            # number ("100 turns") can also be read as a dimensionless unit.
            units = {"", "turn", "turns"}
            if item.unit not in units:
                return None
        elif item.dimension != dimension_of(slots[role]):
            return None
        else:
            units = {item.unit}
        candidates[role] = [
            g
            for g in left
            if g.unit in units
            and g.value == item.value
            and _consistent_role(question, g, role, system)
        ]
    # Match the entire setup together. Equal-valued givens can have different
    # owners, and some may be unlabelled. No system has more than six roles.
    for assignment in product(*candidates.values()):
        if len({g.start for g in assignment}) != len(left):
            continue
        held = dict(zip(candidates, assignment, strict=True))
        if system == "pipe" and not _sections_match(question, held):
            continue
        values = {role: g.si if g.si is not None else g.value for role, g in held.items()}
        if all(
            (system == "diode" and k == "drop" and v == 0)
            or (math.isfinite(v) and 1e-15 <= v <= 1e15)
            for k, v in values.items()
        ):
            return values
    return None


_PIPE_END = re.compile(r"\b(inlet|outlet)(?:\s+(?:radius|diameter|area|speed|of|is))*\s*$", re.I)


def _suffix(text: str, g: Given) -> str:
    return text[g.end :].lstrip().removeprefix(g.unit).lower().lstrip()


def _endpoint(text: str, g: Given) -> str | None:
    before = _PIPE_END.search(text[: g.start].lower())
    after = re.match(r"(inlet|outlet)\b", _suffix(text, g))
    if before and after and before[1] != after[1]:
        return "conflicting"
    owner = before or after
    return owner[1] if owner else None


def _sections_match(text: str, held: dict[str, Given]) -> bool:
    """Hold an unlabelled speed to the only cross-section in its sentence."""
    sizes = {k.split("_")[0]: g for k, g in held.items() if not k.endswith("_speed")}
    if len(held) != 3 or set(sizes) != {"inlet", "outlet"}:
        return False
    if not any(_endpoint(text, g) for g in sizes.values()):
        if sizes["inlet"].start > sizes["outlet"].start:
            return False
    for side in sizes:
        if speed := held.get(side + "_speed"):
            if _endpoint(text, speed):
                return True

            def adjacent(size: Given) -> bool:
                a, b = sorted((size.start, speed.start))
                return not re.search(r"[.;?!](?!\d)|\n", text[a:b])

            return [s for s, size in sizes.items() if adjacent(size)] == [side]
    return False


def _consistent_role(text: str, g: Given, role: str, system: str) -> bool:
    """Explicit measurement labels take precedence over the independent role read."""
    before = text[: g.start].lower()
    after = _suffix(text, g)
    if system == "pipe":
        endpoint = _endpoint(text, g)
        if endpoint and not role.startswith(endpoint):
            return False
        after = re.sub(r"^(?:inlet|outlet)\s+", "", after)
    if system == "pipe" and not role.endswith("speed"):
        label = re.search(r"\b(radius|diameter|area)(?:\s+of|\s+is|\s*=)*\s*$", before) or re.match(
            r"(?:in\s+)?(radius|diameter|area)\b", after
        )
        if label and not role.endswith(label[1]):
            return False
    if system == "transformer":
        owner = re.search(
            r"\b(primary|secondary)(?:\s+(?:coil|winding|has|is|supplies|of|voltage|current|turns))*\s*$",
            before,
        ) or re.match(r"(primary|secondary)\b", after)
        if owner and not role.startswith(owner[1]):
            return False
        if not owner:
            # A trailing winding label can modify the value rather than
            # immediately precede it. Stop at the next number or clause.
            segment = re.split(r"[\d.;?!,\n]", after, maxsplit=1)[0]
            labels = set(re.findall(r"\b(primary|secondary)\b", segment))
            if labels and labels != {role.partition("_")[0]}:
                return False
    return True


def _measured(system: str, data: dict[str, str], text: str) -> SimulationBlockSpec | None:
    values = _bind(system, data, text)
    if not values:
        return None
    if system == "pipe" and len(values) == 3:
        if not re.search(r"\b(?:pipe|hose|tube|duct|nozzle|flow\w*)\b", text, re.I):
            return None
        return flow(values)
    if system == "diode" and values.keys() == _DIODE.keys():
        if not re.search(r"\bdiode\b", text, re.I) or not re.search(r"\bforward\b", text, re.I):
            return None
        return diode(values)
    if system == "transformer" and {"primary_turns", "secondary_turns"} <= values.keys():
        if not re.search(r"\btransformer\b", text, re.I):
            return None
        return transformer(values)
    return None


def _levels(text: str) -> SimulationBlockSpec | None:
    # Read the transition direction from the two named states. A description
    # cannot turn absorption into emission or add a third energy level.
    levels = list(_LEVEL.finditer(text))
    if (
        specifies_nuclear_charge(text)
        or len(levels) != 2
        or not re.search(r"\bhydrogen\b", text, re.I)
    ):
        return None
    first, second = levels
    if not _LEVEL_LINK.fullmatch(text[first.end() : second.start()]):
        return None
    if re.search(r"\bto\s*$", text[: first.start()], re.I):
        return None
    scale = _BINDING.search(text)
    binding = float(scale[1]) if scale else 13.6
    if not 13.5 <= binding <= 13.7:
        return None
    return hydrogen(int(first[1]), int(second[1]), binding)


def _diagram(system: str, data: dict[str, str], text: str) -> SimulationBlockSpec | None:
    if system == "parallax" and data.keys() in ({"angle"}, {"full_shift"}):
        # A single angle can represent p or 2p. The observer baseline comes
        # from the structured read. Both units and magnitude come from the user.
        measured = next(iter(data.values()))
        stated, copied = scan_givens(text), scan_givens(measured)
        if (
            len(stated) == len(copied) == 1
            and _ARCSECOND.match(text[stated[0].end :])
            and _ARCSECOND.match(measured[copied[0].end :])
            and 1e-10 < stated[0].value == copied[0].value < 3600
        ):
            full = "full_shift" in data
            return parallax(stated[0].value / (2 if full else 1), full_shift=full)
        return None
    if system in _ROLES:
        normalized = normalize_physics_numbers(text)
        return _measured(system, data, normalized) if normalized else None
    if (
        system == "spectrum"
        and not data
        and re.search(
            r"\b(?:electromagnetic|infrared|ultraviolet|gamma|microwaves?|x-rays?)\b", text, re.I
        )
    ):
        return spectrum()
    if system == "doppler":
        return sound(text)
    return None


def _stated(text: str, system: str | None = None) -> SimulationBlockSpec | None:
    if system in (None, "hydrogen") and (levels := _levels(text)):
        return levels
    if (
        system in (None, "double_slit")
        and _TWO_SLITS.search(text)
        and (intent := double_slit(_TWO_SLITS.sub("double slits", text)))
    ):
        # The adjacent labels resolve all three lengths even without a model
        # description or a request in the form the numerical solver expects.
        p = params_in_si(intent)
        return slits({"wavelength": p["wavelength"], "slit_gap": p["d"], "screen_distance": p["L"]})
    return None


def schematic_for(
    descriptions: Sequence[str], question: str, *, followup: bool = False
) -> SimulationBlockSpec | None:
    """Only a standalone request can supply a missing picture without a role read."""
    if len(descriptions) > 1:
        return None
    text = plain_text(question)
    for raw in descriptions:
        try:
            block = json.loads(raw)
            if not isinstance(block, dict):
                continue
            # A read may select a reference drawing via the illustration or
            # scene vocabulary. Only accept systems whose inputs we read entirely
            # from the question. Never treat other contracts as measurements.
            kind = block.get("kind")
            system = block.get("system") or block.get("of") or block.get("scene")
            if kind != "schematic" and (
                kind not in ("illustration", "scene")
                or system not in ("spectrum", "hydrogen", "parallax", "double_slit")
            ):
                continue
            data = block.get("data", {})
            if not isinstance(system, str) or not isinstance(data, dict) or len(data) > 8:
                continue
            if not all(isinstance(v, str) and len(v) <= 80 for v in data.values()):
                continue
            if followup and (scene := _stated(text, system)):
                return scene
            if scene := _diagram(system, data, text):
                return scene
        except (ValueError, ArithmeticError, SolveServiceError):
            continue
    # A drawing the read named comes first: "draw the spectrum and mark the emitted photon"
    # states a hydrogen transition too.
    return None if followup else _stated(text)
