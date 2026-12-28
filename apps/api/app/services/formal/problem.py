"""A STEM question written down as maths by a model: what it gives, what it asks, how they relate.

The model reads the question in any wording and any language; it names no catalog law and
matches no phrase. It writes each given value with its unit and the words it came from,
each unknown with its unit, the equations that join them, what each part asks, and the
relations the question's own values must keep (a stated balance, an efficiency at most
100%). The server then checks and solves that setup (``formal.solve``); the model's own
answer to each part travels with it, so the two can be compared.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator

# A setup longer than this is not a school problem; the read is refused rather than solved.
MAX_SYMBOLS = 16
MAX_EQUATIONS = 12
MAX_PARTS = 8
MAX_CHECKS = 4
MAX_RELATIONS = 6


class Given(BaseModel):
    """A value the question states, or a standard constant it relies on (g, c, ...)."""

    symbol: str = Field(max_length=24)
    value: str = Field(max_length=40)
    unit: str = Field(default="", max_length=40)
    # The question's own words for it ("100 km/h", "cien kilómetros por hora"); "" for a
    # constant the question does not state.
    quote: str = Field(default="", max_length=120)
    constant: bool = False


class Unknown(BaseModel):
    """A quantity the equations solve for: the one asked, or one on the way to it."""

    symbol: str = Field(max_length=24)
    unit: str = Field(default="", max_length=40)


class Asked(BaseModel):
    """One value the question asks for: one part of a question in parts ("a" … "h"), or the
    whole question ("")."""

    part: str = Field(default="", pattern=r"^[a-h]?$")
    symbol: str = Field(max_length=24)
    # The unit the question asks for it in, or the usual one.
    unit: str = Field(default="", max_length=40)
    # The model's own answer, in ``unit``: compared with the server's.
    answer: float | None = None
    quote: str = Field(default="", max_length=160)

    @field_validator("part", mode="before")
    @classmethod
    def _letter(cls, part: Any) -> Any:
        """Part b, however it is written ("(B)", "b)", "B"); one it cannot letter is ""."""
        if not isinstance(part, str):
            return part
        letter = part.strip(" ().:").lower()
        return letter if len(letter) == 1 and letter in "abcdefgh" else ""


class Check(BaseModel):
    """A relation the question's values must keep, "lhs = rhs" or with <=, >=, <, >: a
    balance or an equilibrium the question states, or a bound a law sets (a machine's
    efficiency at most 100%, MA <= VR). The server tests it on the values."""

    relation: str = Field(max_length=200)
    # Why it must hold, in a few words in the question's language ("a balanced lever has
    # equal moments on each side"): said to the student when the values break it.
    meaning: str = Field(default="", max_length=160)

    @field_validator("meaning", mode="before")
    @classmethod
    def _cut(cls, meaning: Any) -> Any:
        return meaning[:160] if isinstance(meaning, str) else meaning


class PercentageChange(BaseModel):
    """A single multiplicative change with a rate in percent."""

    kind: Literal["percentage_change"]
    before: str = Field(max_length=24)
    after: str = Field(max_length=24)
    rate: str = Field(max_length=24)
    direction: Literal["increase", "decrease"]
    quote: str = Field(min_length=1, max_length=160)


class TravelLeg(BaseModel):
    distance: str = Field(max_length=24)
    sign: Literal[-1, 1]
    direction_quote: str = Field(default="", max_length=32)


class AverageMotion(BaseModel):
    """One-dimensional motion over one or more legs and elapsed intervals."""

    kind: Literal["average_motion"]
    quantity: Literal["speed", "velocity"]
    legs: list[TravelLeg] = Field(min_length=1, max_length=8)
    durations: list[str] = Field(min_length=1, max_length=8)
    result: str = Field(max_length=24)
    quote: str = Field(min_length=1, max_length=160)


class LinearRelationship(BaseModel):
    """A scaled input with a fixed amount added to it or subtracted from it."""

    kind: Literal["linear_relationship"]
    base: str = Field(max_length=24)
    factor: str = Field(max_length=24)
    offset: str = Field(max_length=24)
    direction: Literal["add", "subtract"]
    result: str = Field(max_length=24)
    quote: str = Field(min_length=1, max_length=160)


FormalRelation = Annotated[
    PercentageChange | AverageMotion | LinearRelationship, Field(discriminator="kind")
]


class FormalProblem(BaseModel):
    # False when the message asks no value from one setup (a concept, an explanation,
    # unrelated questions, data missing).
    solvable: bool = True
    # Why a setup is not solvable, when it lacks a value the answer needs or would rest on
    # an assumption the question does not make or doubts: each such value or assumption in
    # a few words in the question's language ("the coefficient of friction"). Said to the
    # student above a reply that still gives a number (``chat.formal_turn``).
    missing: list[Annotated[str, Field(max_length=80)]] = Field(default_factory=list, max_length=3)
    givens: list[Given] = Field(default_factory=list, max_length=MAX_SYMBOLS)
    unknowns: list[Unknown] = Field(default_factory=list, max_length=MAX_SYMBOLS)
    # "lhs = rhs" in the symbols above: Python/SymPy syntax (*, /, **, sqrt, sin, cos, tan,
    # asin, acos, atan, exp, log, pi). Angles in trig functions are in radians unless a
    # given is in degrees, which the server converts.
    equations: list[str] = Field(default_factory=list, max_length=MAX_EQUATIONS)
    relations: list[FormalRelation] = Field(default_factory=list, max_length=MAX_RELATIONS)
    # What the question asks, one entry per part.
    asked: list[Asked] = Field(default_factory=list, max_length=MAX_PARTS)
    checks: list[Check] = Field(default_factory=list, max_length=MAX_CHECKS)

    @field_validator("missing", mode="before")
    @classmethod
    def _missing_items(cls, missing: Any) -> Any:
        """The reader's JSON mode holds it to no schema: ``null``, one string, a fourth item
        is read as what it says, never a failed reading (review of #3133). One too long is a
        thought, not a few words: it is left out, never cut mid-word into the student's line."""
        if missing is None:
            return []
        if isinstance(missing, str):
            missing = [missing]
        if not isinstance(missing, list):
            return missing
        return [item for item in missing if isinstance(item, str) and len(item) <= 80][:3]

    @field_validator("checks", mode="before")
    @classmethod
    def _relations(cls, checks: Any) -> Any:
        """A check written as its relation alone ("tau_cw = tau_ccw", live 2026-11-18)."""
        if not isinstance(checks, list):
            return checks
        return [{"relation": check} if isinstance(check, str) else check for check in checks]
