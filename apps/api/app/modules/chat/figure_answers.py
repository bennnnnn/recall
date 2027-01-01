# ruff: noqa: RUF001, RUF003 -- replies write θ and × in their working.
"""The value a question asks for, written on its figure once the reply has found it.

A figure is drawn from the question's own values, so the part asked for was drawn with
nothing on it: a ladder's 10 ft and 6 ft, and a bare wall (owner, 2026-12-29). The drawing is
to scale, so the server knows how long each bare side is and how wide each bare angle: one
that measures a value the reply states is that value's part, and is labelled with it, by the
reply's own letter where it gives one ("b = 8 ft"). A value that measures no part (an area, a
model's wrong length) labels nothing. Pure: no IO.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

from app.modules.chat.figure_free_size import fit_height
from app.modules.chat.figure_values import (
    NUMBER,
    fence_spec,
    label_values,
    plain_words,
    same_value,
    stated_values,
    written_number,
)
from app.services.text.md_fence_scan import iter_fences

_DEGREE = re.compile(r"\^\s*(?:\{\s*\\circ\s*\}|\\circ)|\\degree|[ \t]*\bdegrees?\b|º")
_SYMBOLS = {
    "\\theta": "θ",
    "\\alpha": "α",
    "\\beta": "β",
    "\\gamma": "γ",
    "\\phi": "φ",
    "\\approx": "≈",
}
# A line of working: the letter it opens on and the number it ends on, with its unit when it
# has one ("c = √67 ≈ 8.19 cm", "x = 180° - 110° = 70°"). A wide space or an arrow starts
# another ("P = 14 cm \quad d = 5 cm"), so the first letter never takes the last number.
_LINE_ENDS = re.compile(
    r"\n|;|,(?!\d)|\.(?!\d)|\band\b|[⇒→∴]"
    r"|\\(?:q?quad|implies|therefore|(?:Long|long)?[Rr]ightarrow)\b"
)
_OPENS = re.compile(r"(?<![\w\\])([A-Za-zαβγθφ](?:_\{?\w+\}?)?)[ \t]*[=≈]")
_ENDS = re.compile(rf"[=≈][ \t]*(?!-)({NUMBER})[ \t]*([A-Za-z°]*)[ \t]*$")
# A card that is only its number.
_ALONE = re.compile(rf"[ \t]*(?!-)({NUMBER})[ \t]*([A-Za-z°]*)[ \t]*")
_OPERATORS = frozenset("+-−×*/^·√=([{")
_NUMBERS = re.compile(NUMBER)
# A line of working that finds a length on a coordinate plane: a distance, a radius, or a side
# by its two ends ("d", "r", "AB"), in words or through a root. A midpoint's coordinate, a
# gradient or an area only happens to measure a segment.
_LENGTH_LINE = re.compile(
    r"(?<![A-Za-z\\])(?:[dr](?:_\{?\w+\}?)?|[A-Z]{2}\|?)[ \t]*[=≈]"
    r"|\b(?:distance|length|radius)\b|√|\\sqrt"
)
_COORDINATE_LINE = re.compile(r"(?<![A-Za-z\\])[xy](?:_\{?\w+\}?)?[ \t]*[=≈]")
_NUMBER_LABEL = re.compile(r"\d+(?:\.\d+)?")
# Figures in projection: only a line straight across or straight up has its true length, and
# in a scene in space none has.
_PROJECTED = frozenset(
    {
        "cube",
        "cuboid",
        "triangular_prism",
        "square_pyramid",
        "box",
        "open_box",
        "sheet",
        "square_frustum",
        "sphere_in_cube",
        "shapes",
    }
)
_IN_SPACE = frozenset({"space", "tetrahedron"})
# Height-and-distance scenes, which mark the ground angle whatever is asked.
_SCENES = frozenset({"leaning", "slope", "elevation", "depression"})
# The most a drawn size may differ from the reply's rounded one, as a share of it.
_CLOSE = 0.01
# Half the last place of a number written to more places than an answer is (41.95498).
_LONG = 0.0005
_LABEL_CHARS = 24

XY = tuple[float, float]


@dataclass(frozen=True)
class _Found:
    """A value the reply states: its number, half its last place, its letter when it has one."""

    value: float
    place: float
    name: str = ""

    def measures(self, size: float) -> bool:
        near = same_value((size, 0.0), (self.value, self.place))
        return near and abs(size - self.value) <= _CLOSE * abs(size)


def with_found_values(fence: str, reply: str) -> str:
    """``fence`` with each bare side and angle that measures a value of ``reply`` labelled
    with it; any other picture as it is."""
    spec = fence_spec(fence)
    if not isinstance(spec, dict) or not (spec.get("points") and spec.get("segments")):
        return fence
    if spec.get("shape") in _IN_SPACE:
        return fence
    said = _said(reply)
    if spec.get("type") == "points":
        return _fence_of(fence, spec) if _label_plane(spec, said) else fence
    if spec.get("type") != "figure":
        return fence
    unit = _length_unit(spec)
    resized = False
    if unit is not None:
        shown = {value for s in spec["segments"] for value in _numbers(s.get("label"))}
        heights = [f.value for f in _values_of(said, unit) if f.value not in shown]
        # A size that equals a given one (a square's) is the reply's only as its answer.
        heights += [f.value for f in _values_of(_cards(said), unit) if f.value in shown]
        numbers = [written_number(n)[0] for n in _NUMBERS.findall(plain_words(said))]
        resized = fit_height(spec, heights, numbers)
    at = {p["name"]: (float(p["x"]), float(p["y"])) for p in spec["points"]}
    named = _label_sides(spec, at, said)
    named = _label_angles(spec, at, said) or named
    if not named and not resized:
        return fence
    if spec["shape"] in _SCENES:
        spec["angles"] = [a for a in spec.get("angles", []) if a.get("label") or a.get("right")]
    return _fence_of(fence, spec)


def _fence_of(fence: str, spec: dict[str, Any]) -> str:
    head = fence.split("\n", 1)[0]
    return f"{head}\n{json.dumps(spec, separators=(',', ':'), ensure_ascii=False)}\n```"


def _label_plane(spec: dict[str, Any], said: str) -> bool:
    """A coordinate plane's bare segments: the distance between two points."""
    lengths = (
        line
        for line in _LINE_ENDS.split(plain_words(said))
        if _LENGTH_LINE.search(line) and not _COORDINATE_LINE.search(line)
    )
    values = _values_of("\n".join(lengths), "")
    named = False
    for segment in spec.get("segments", []):
        found = _measuring(values, math.dist(segment["start"], segment["end"]), None)
        if segment.get("label") or found is None:
            continue
        segment["label"] = _written(found, "", letter=True)
        values = [f for f in values if f.value != found.value]
        named = True
    return named


def _said(reply: str) -> str:
    text = _DEGREE.sub("°", reply)
    for tex, letter in _SYMBOLS.items():
        text = text.replace(tex, letter)
    return text.replace("$", "\n")


def _worked(said: str) -> Iterator[tuple[str, str, str]]:
    """Each line of working's letter ("" for none), last number as written, and unit."""
    for line in _LINE_ENDS.split(plain_words(said)):
        end = _ENDS.search(line) or _ALONE.fullmatch(line)
        if end is None:
            continue
        opens = _OPENS.search(line)
        before = line[: opens.start()].rstrip() if opens is not None else ""
        name = opens.group(1) if opens is not None and before[-1:] not in _OPERATORS else ""
        yield name.replace("{", "").replace("}", ""), end.group(1), end.group(2)


def _cards(said: str) -> str:
    """The answer cards' text."""
    fences = (f for f in iter_fences(said) if f.closed and f.lang == "answer")
    return "\n".join(said[f.body_start : f.body_end] for f in fences)


def _values_of(said: str, unit: str) -> list[_Found]:
    """The reply's values of ``unit``, its answer card's first and then the shortest written,
    each with the one letter the reply gives it; for lengths, the numbers its working ends on
    with no unit too."""
    card = _cards(said)
    found: list[_Found] = []
    for text in (card, said):
        part = [
            _Found(abs(value), place)
            for value, place, kind in stated_values(plain_words(text))
            if kind == unit
        ]
        letters: dict[float, set[str]] = {}
        for name, number, kind in _worked(text):
            if kind != unit and (kind or unit == "°"):
                continue
            value, place = written_number(number)
            part.append(_Found(value, place))
            if name:
                letters.setdefault(value, set()).add(name)
        names = {value: next(iter(of)) for value, of in letters.items() if len(of) == 1}
        named = [replace(f, name=names.get(f.value, "")) for f in part]
        found += sorted(named, key=lambda f: f.place < _LONG)
    return list(dict.fromkeys(found))


def _measuring(values: list[_Found], size: float, label: str | None) -> _Found | None:
    """The value a part of ``size`` measures, taken out of ``values`` in every form the reply
    writes it, with the letter any of them has. A part lettered in the question ("x") keeps
    its letter: only the value the reply gives that letter is its own."""
    forms = [f for f in values if f.measures(size)]
    names = list(dict.fromkeys(f.name for f in forms if f.name))
    if not forms or (label and label not in names):
        return None
    name = label or forms[0].name or (names[0] if len(names) == 1 else "")
    return replace(forms[0], name=name)


def _written(found: _Found, unit: str, *, letter: bool) -> str:
    decimals = max(0, round(-math.log10(2 * found.place)))
    number = f"{found.value:.{decimals}f}"
    size = f"{number}°" if unit == "°" else f"{number} {unit}".strip()
    text = f"{found.name} = {size}" if letter and found.name else size
    return text if len(text) <= _LABEL_CHARS else size


def _length_unit(spec: dict[str, Any]) -> str | None:
    """The one unit the figure's sides are labelled in ("" for plain numbers), or None when
    no side has a value: its sizes are then only a proportion."""
    units: set[str] = set()
    for segment in spec.get("segments", []):
        label = segment.get("label") or ""
        if _NUMBER_LABEL.fullmatch(label):
            units.add("")
        else:
            units.update(unit for _name, _value, _place, unit in label_values(label))
    return next(iter(units)) if len(units) == 1 else None


def _label_sides(spec: dict[str, Any], at: dict[str, XY], said: str) -> bool:
    unit = _length_unit(spec)
    if unit is None:
        return False
    segments = spec["segments"]
    shown = {value for s in segments for value in _numbers(s.get("label"))}
    values = [found for found in _values_of(said, unit) if found.value not in shown]
    named = False
    for segment in _measured(spec, at):
        size = math.dist(at[segment["a"]], at[segment["b"]])
        label = segment.get("label")
        found = _measuring(values, size, label)
        if found is None:
            continue
        segment["label"] = _written(found, unit, letter=True)
        # Said once: a rectangle's other side is the same value.
        values = [f for f in values if not f.measures(size)]
        named = True
    return _add_diagonal(spec, at, values, unit) or named


def _add_diagonal(spec: dict[str, Any], at: dict[str, XY], values: list[_Found], unit: str) -> bool:
    """The diagonal a four-sided shape's reply works out, drawn when the figure has none."""
    faces = spec.get("faces", [])
    if len(faces) != 1 or len(faces[0]) != 4 or spec["shape"] in _PROJECTED:
        return False
    a, b, c, d = faces[0]
    joined = [{s["a"], s["b"]} for s in spec["segments"]]
    if {a, c} in joined or {b, d} in joined:
        return False
    for ends in ((a, c), (b, d)):
        found = _measuring(values, math.dist(at[ends[0]], at[ends[1]]), None)
        if found is not None:
            label = _written(found, unit, letter=True)
            spec["segments"].append({"a": ends[0], "b": ends[1], "label": label, "dashed": True})
            return True
    return False


def _numbers(label: str | None) -> Iterator[float]:
    if label and _NUMBER_LABEL.fullmatch(label):
        yield float(label)
    for _name, value, _place, _unit in label_values(label or ""):
        yield value


def _measured(spec: dict[str, Any], at: dict[str, XY]) -> Iterator[dict[str, Any]]:
    """The segments drawn at their true length that are a part of the shape: no receding edge
    of a solid, nor the ground or a wall running on past it."""
    segments = spec["segments"]
    ends = Counter(name for s in segments for name in (s["a"], s["b"]))
    for segment in segments:
        a, b = at[segment["a"]], at[segment["b"]]
        if spec["shape"] in _PROJECTED and abs(a[0] - b[0]) > 1e-9 and abs(a[1] - b[1]) > 1e-9:
            continue
        if not _runs_on(segment, segments, ends, at):
            yield segment


def _runs_on(
    segment: dict[str, Any], segments: list[dict[str, Any]], ends: Counter[str], at: dict[str, XY]
) -> bool:
    """The segment has a free end and carries straight on from a side that has none."""
    a, b = segment["a"], segment["b"]
    if (ends[a] == 1) == (ends[b] == 1):
        return False
    free, joint = (a, b) if ends[a] == 1 else (b, a)
    for other in segments:
        if other is segment or joint not in (other["a"], other["b"]):
            continue
        far = other["b"] if other["a"] == joint else other["a"]
        if ends[far] > 1 and _angle(at[joint], at[free], at[far]) > 180 - 1e-3:
            return True
    return False


def _label_angles(spec: dict[str, Any], at: dict[str, XY], said: str) -> bool:
    values = _values_of(said, "°")
    if not values:
        return False
    named = False
    for mark in [*spec.get("angles", []), *_bare_corners(spec)]:
        label = mark.get("label")
        if mark.get("right"):
            continue
        size = _angle(at[mark["at"]], at[mark["a"]], at[mark["b"]])
        found = _measuring(values, size, label.rstrip("°") if label else None)
        if found is None or abs(size - 90) < 1e-6:
            continue
        # A capital names a corner, which its own letter shows.
        mark["label"] = _written(found, "°", letter=not found.name.isupper())
        if mark not in spec.get("angles", []):
            spec.setdefault("angles", []).append(mark)
        named = True
    return named


def _bare_corners(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The corners with no mark of a triangle the question fixes (two of its parts given) or
    of a four-sided shape with an angle given."""
    angles = spec.get("angles", [])
    marked = {mark["at"] for mark in angles}
    sides = [s for s in spec.get("segments", []) if s.get("label") or s.get("ticks")]
    corners = []
    for face in spec.get("faces", []):
        given = len(angles) + sum(1 for s in sides if {s["a"], s["b"]} <= set(face))
        if not ((len(face) == 3 and given >= 2) or (len(face) == 4 and angles)):
            continue
        for i, name in enumerate(face):
            if name not in marked:
                corners.append({"at": name, "a": face[i - 1], "b": face[(i + 1) % len(face)]})
    return corners


def _angle(vertex: XY, a: XY, b: XY) -> float:
    first = math.atan2(a[1] - vertex[1], a[0] - vertex[0])
    second = math.atan2(b[1] - vertex[1], b[0] - vertex[0])
    turn = abs(math.degrees(first - second)) % 360
    return min(turn, 360 - turn)
