"""The measurement a geometry question asks for, as extraction read it."""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict

from app.modules.math.schemas.geometry import SolidGeometryInput
from app.modules.math.schemas.operations import SolidShape

# The flat figures: their verified block carries a drawn figure, a solid's has none.
PlaneShape = Literal[
    "rectangle",
    "square",
    "triangle",
    "right_triangle",
    "triangle_sides",
    "parallelogram",
    "trapezoid",
    "circle",
    "sector",
]
PLANE_SHAPES: frozenset[PlaneShape] = frozenset(get_args(PlaneShape))
GeometryShape = Literal[PlaneShape, SolidShape]
GeometryQuantity = Literal[
    "area",
    "perimeter",
    "area_and_perimeter",
    "diagonal",
    "hypotenuse",
    "circumference",
    "diameter",
    "arc_length",
    "volume",
    "surface_area",
]


class GeometryRequest(BaseModel):
    """One measurement a question names, read once when its intent is extracted.

    Direct replies lay out their working from this and the verified figure
    instead of reading the question again.
    """

    model_config = ConfigDict(frozen=True)

    kind: GeometryShape
    quantity: GeometryQuantity
    # An area question asking for a side: "area 12, width 3; find the length".
    target: Literal["length", "width"] | None = None
    given_area: float | None = None
    # "length 4, width 3" keeps its names; in "8 by 5" the longer side is the length.
    named_sides: bool = False
    # The order of a rectangle's two measurements when both are requested.
    perimeter_first: bool = False
    # A solid has no diagram, so the measures its solver used travel here.
    solid: SolidGeometryInput | None = None
