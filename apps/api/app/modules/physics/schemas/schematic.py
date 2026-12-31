"""Finite, server-sampled marks on a 320 by 200 diagram. No SVG or executable input."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

X = Annotated[float, Field(ge=0, le=320)]
Y = Annotated[float, Field(ge=0, le=200)]
Radius = Annotated[float, Field(ge=0, le=160)]
Ink = Literal["ink", "muted", "primary", "secondary"]


class Stroke(BaseModel):
    points: list[tuple[X, Y]] = Field(min_length=2, max_length=120)
    ink: Ink = "ink"
    width: float = Field(default=1.6, ge=0.5, le=12)


class Caption(BaseModel):
    x: X
    y: Y
    text: str = Field(min_length=1, max_length=44)
    ink: Ink = "ink"


class Track(BaseModel):
    samples: list[tuple[X, Y, Radius]] = Field(min_length=2, max_length=120)
    ink: Ink = "primary"
    ring: bool = False


class Schematic(BaseModel):
    strokes: list[Stroke] = Field(min_length=1, max_length=64)
    captions: list[Caption] = Field(min_length=1, max_length=16)
    tracks: list[Track] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def shared_clock(self) -> "Schematic":
        if len({len(track.samples) for track in self.tracks}) > 1:
            raise ValueError("All tracks must share one clock")
        return self
