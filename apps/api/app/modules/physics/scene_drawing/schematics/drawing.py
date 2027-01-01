"""A common drawing surface in diagram points, sampled in display order."""

import math

from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.schemas.schematic import Caption, Ink, Schematic, Stroke, Track

FRAMES = 72
Point = tuple[float, float]


class Drawing:
    def __init__(self) -> None:
        self.strokes: list[Stroke] = []
        self.captions: list[Caption] = []
        self.tracks: list[Track] = []

    def line(self, *points: Point, ink: Ink = "ink", width: float = 1.6) -> None:
        self.strokes.append(Stroke(points=list(points), ink=ink, width=width))

    def arrow(self, start: Point, end: Point, ink: Ink = "primary") -> None:
        x, y = end
        angle = math.atan2(y - start[1], x - start[0])

        def tip(a: float) -> Point:
            return x - 7 * math.cos(a), y - 7 * math.sin(a)

        self.line(start, end, ink=ink, width=2)
        self.line(tip(angle - 0.5), end, tip(angle + 0.5), ink=ink, width=2)

    def label(self, x: float, y: float, text: str, ink: Ink = "ink") -> None:
        self.captions.append(Caption(x=x, y=y, text=text, ink=ink))

    def walk(
        self, samples: list[tuple[float, float, float]], ink: Ink = "primary", *, ring: bool = False
    ) -> None:
        self.tracks.append(Track(samples=samples, ink=ink, ring=ring))

    def scene(self, title: str, alt: str) -> SimulationBlockSpec:
        return SimulationBlockSpec(
            type="schematic",
            title=title,
            alt=alt,
            x_max=320,
            y_max=200,
            schematic=Schematic(strokes=self.strokes, captions=self.captions, tracks=self.tracks),
        )
