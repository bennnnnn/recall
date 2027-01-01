"""Argand diagrams from one explicit value or the roots of a pure power.

Use the same checked plot contract as Cartesian graphs. A model can ask
for a picture but cannot supply a point, root count or angle here.
"""

from __future__ import annotations

import cmath
import math
import re

from app.modules.math.schemas.plot import PlotCurve, PlotGraphSpec, PlotPoint
from app.services.stem.symbolic_text import fold_superscripts, strip_inline_math_delimiters
from app.services.text.number_text import DECIMAL, number_word_value

_PLANE = re.compile(r"\b(?:complex plane|argand(?: plane| diagram)?)\b")
_ACTION = r"(?:plot|draw|show|mark|graph)"
_PLACE = r"(?:(?:on|in) (?:an? |the )?)?(?:complex plane|argand(?: plane| diagram)?)"
# Treat the object being plotted as a closed mathematical expression.
_ATTRIBUTE = r"(?:(?:its|the) )?(?:modulus|magnitude|(?:principal )?(?:argument|angle))"
_REQUEST = re.compile(
    rf"(?:please )?(?:(?:find|solve)(?: and {_ACTION})?|{_ACTION}) (?:the complex number )?"
    rf"(?P<object>.+?)(?:[.;,] ?{_ACTION} (?:it|them|the roots|the solutions))? {_PLACE}"
    rf"(?:[.,;]? (?:and )?(?:(?:label|show|give|find) {_ATTRIBUTE}(?: and {_ATTRIBUTE})?"
    r"|explain (?:why (?:they|the roots) are equally spaced|their spacing)))?[.!?]*"
)
_ROOTS = re.compile(
    r"(?:all )?(?:the )?(?:(?P<count>[a-z]+|\d+) )?"
    r"(?P<order>square|cube|[a-z]+|\d+(?:st|nd|rd|th)) roots of (?P<value>.+)"
)
_POWER = re.compile(r"z\s*(?:\^|\*\*)\s*(\d{1,2})\s*=\s*(.+)")
_LITERAL = re.compile(
    rf"(?:(?P<real>[+-]?{DECIMAL})(?=[+-]|$))?(?:(?P<sign>[+-]?)(?P<imag>{DECIMAL})?i)?"
)
_ORDERS = {
    "square": 2,
    "cube": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
}


def _order(obj: str) -> tuple[int, str] | None:
    if power := _POWER.fullmatch(obj):
        return int(power[1]), power[2]
    if roots := _ROOTS.fullmatch(obj):
        order = roots["order"]
        n = int(order[:-2]) if len(order) <= 4 and order[:-2].isdigit() else _ORDERS.get(order)
        count = roots["count"]
        if n is None or (
            count and (int(count) if count.isdigit() else number_word_value(count)) != n
        ):
            return None
        return n, roots["value"]
    return 1, re.sub(r"^z\s*=\s*", "", obj)


def _polar(text: str) -> tuple[float, float, int] | None:
    request = _REQUEST.fullmatch(text)
    if (
        not request
        or not re.search(rf"\b{_ACTION}\b", text)
        or not (source := _order(request["object"]))
    ):
        return None
    degree, raw = source
    if not 1 <= degree <= 12 or re.search(r"\d\s+\d", raw):
        return None
    literal = _LITERAL.fullmatch(raw.replace(" ", ""))
    if not literal or not literal[0]:
        return None
    real = float(literal["real"] or 0)
    imag = float(literal["imag"] or 1) if literal["sign"] is not None else 0
    value = complex(real, -imag if imag and literal["sign"] == "-" else imag)
    if not cmath.isfinite(value) or max(abs(real), imag) > 1e72:
        return None
    radius = abs(value) ** (1 / degree)
    if not 1e-5 <= radius <= 1e6:
        return None
    return radius, cmath.phase(value) / degree, degree


def _xy(radius: float, angle: float) -> tuple[float, float]:
    point = cmath.rect(radius, angle)
    return (
        0.0 if abs(point.real) < 1e-14 * radius else point.real,
        0.0 if abs(point.imag) < 1e-14 * radius else point.imag,
    )


def _degrees(x: float, y: float) -> str:
    return f"{math.degrees(math.atan2(y, x)):.4g}°"


def complex_plane(text: str) -> PlotGraphSpec | None:
    """One argument in the principal range or a complete orbit of roots."""
    if len(text) > 512:
        return None
    line = " ".join(text.lower().split())
    if not _PLANE.search(line):
        return None
    line = line.replace(r"\mathrm{i}", "i")  # the keypad's imaginary unit
    line = fold_superscripts(strip_inline_math_delimiters(line)).replace("\u2212", "-")
    if not (data := _polar(line)):
        return None
    radius, theta, n = data
    points = []
    rays = []
    for k in range(n):
        xy = _xy(radius, theta + math.tau * k / n)
        rays.append([(0.0, 0.0), xy])
        # Four roots or more stand too close for their coordinates on a phone: each is
        # labelled with its argument there, and the modulus they share is the ray's label.
        place = f"({xy[0]:.4g}, {xy[1]:.4g})" if n <= 3 else _degrees(*xy)
        points.append(PlotPoint(x=xy[0], y=xy[1], label=place))
    label = f"|z| ≈ {radius:.5g}"
    if n == 1 and not theta:
        label += ", arg(z) = 0°"
    curves = [PlotCurve(label=label, segments=rays)]
    if n > 1 or theta:
        sweep = math.tau if n > 1 else theta
        size = radius if n > 1 else 0.28 * radius
        arc = [_xy(size, sweep * k / 96) for k in range(97)]
        label = f"360° / {n}" if n > 1 else f"arg(z) ≈ {math.degrees(theta):.5g}°"
        curves.append(PlotCurve(segments=[arc], label=label, color=1))
    extent = radius * 1.45
    return PlotGraphSpec(
        x_min=-extent,
        x_max=extent,
        y_min=-extent,
        y_max=extent,
        equal=True,
        x_label="Re",
        y_label="Im",
        curves=curves,
        points=points,
    )
