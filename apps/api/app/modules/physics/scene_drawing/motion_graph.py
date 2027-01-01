"""A motion graph a reply describes in stages, checked against the question and drawn by the
server: speed, velocity, acceleration or distance against time.

"Draw (plot) the v against t graph" of a bicycle ride in four stages came back as an error,
then as a sentence claiming a graph (Grade 8 round, t15 and r01), and "Draw i) speed against
time ii) acceleration against time" as words (t16): no solver reads a story in stages, and
the maths plot draws only a formula the question writes. The reply names the stages, never a
coordinate:

{"kind": "motion", "graphs": ["speed", "acceleration"], "stages": [{"speed": "6 km/h",
"time": "5 min"}, {"from": "60 km/h", "to": "-80 m/s", "time": "20 s"}]}

Each value must be one the question states, with its unit; a speed of 0 only when the
question writes it ("0 m/s", "from 0 to 20 m/s") or says the body is at rest or stops; a
minus sign only when written or supported by opposite directions. Every stage needs its
time. The server works out every point and every acceleration, in the question's own units
for time and speed (m/s² for acceleration, m for distance). A description that does not
check draws nothing.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Sequence
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.ask import asks, result_dimension
from app.modules.physics.extractors.launch_direction import moving_sense
from app.modules.physics.givens import PHYSICS_UNITS
from app.modules.physics.graph_labels import SPOKEN, SYMBOLS, TIME, axis_label, graph_title
from app.modules.physics.motion import clause_end, interval_motion, rate_action, read_motion
from app.modules.physics.numbers import normalize_physics_units
from app.modules.physics.scene_drawing.values import Stated
from app.modules.turn_reading.see_request import asks_for_a_drawing
from app.services.formal.motion_axis import stated_positive, without_axis
from app.services.law_binding.fit import read_givens
from app.services.law_binding.givens import Given
from app.services.stem.problem_followup import changes_relatively
from app.services.stem.problem_numbers import stated_numbers

logger = logging.getLogger(__name__)

Graph = Literal["speed", "velocity", "acceleration", "distance"]
_MAX_TEXTS = 4
_SAMPLES = 24
_LETTERS: dict[str, str] = {"speed": "v", "velocity": "v", "acceleration": "a", "distance": "d"}
# Words that put a body at rest ("from rest", "stopped to talk"), never "the rest of".
_AT_REST = re.compile(
    r"\b(?:from|at|to)\s+rest\b|\b(?:stops?|stopped|stopping|stationary|parked|halts?|halted)\b"
    # The app's languages: "desde el reposo", "au repos", "do repouso", "из состояния покоя",
    # "durgun", "विराम".
    # Russian's "покоя" whole, never inside "спокойно" (calmly).
    r"|\b(?:reposo|repos|repouso|parado|durgun|duruştan)\b|(?<![\u0430-\u044f\u0451])поко[йяе]|विराम",
    re.IGNORECASE,
)
# A zero the question writes: "0 m/s", or "from 0 to 20 m/s" in any language, the 0 taking
# the unit of the value it runs to ("de 0 a 20 m/s"). Only "from rest" drew before (QA chat,
# 2026-12-12: "from 0 m/s to 20 m/s in 5 s" drew nothing).
# Never an acceleration's "m/s²" or "m/s^2" (review of #3037).
_VELOCITY_UNIT = r"(?:m/s|km/h|kmph|mph|ft/s)(?![²^\d/])"
_STATED_ZERO = re.compile(
    rf"(?<![\w.,])0(?:[.,]0+)?(?:\s*{_VELOCITY_UNIT}|\s*[-\u2013]\s*\d+(?:[.,]\d+)?\s*{_VELOCITY_UNIT}"
    # The word between is a range's ("to", "a", "à", "até", "hasta", "до", "से"), never an
    # option's letter ("b)") nor "with" ("starts at x = 0 with 20 m/s", review of #3037).
    rf"|\s+(?:to|a|à|até|hasta|до|से)\s+\d+(?:[.,]\d+)?\s*{_VELOCITY_UNIT})",
    re.IGNORECASE,
)
# Words that bring a body close to rest and no further ("decelerates almost to rest",
# "nearly stops"): no stage of it ends at 0 (review of #2898).
_NEAR_REST = re.compile(
    r"\b(?:almost|nearly|virtually|practically|close\s+to)\s+"
    r"(?:(?:comes?|came|coming|brought|slows?|slowed|slowing|down)\s+){0,2}"
    r"(?:(?:to|at)\s+)?(?:a\s+)?(?:rest|stop|stops|stopped|stopping|standstill|stationary"
    r"|halts?|halted)\b",
    re.IGNORECASE,
)
_OPPOSITE = (("north", "south"), ("east", "west"), ("left", "right"), ("up", "down"))
_KM_PER_HOUR = re.compile(r"(?<=\d)(\s*)km\s*/\s*hrs?\b", re.IGNORECASE)
_OPPOSITE_DIRECTION = re.compile(r"\bopposite\s+direction", re.I)


class _Stage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acceleration: str | None = None
    speed: str | None = None
    start: str | None = Field(default=None, alias="from")
    end: str | None = Field(default=None, alias="to")
    time: str


class _Motion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["motion"]
    graphs: list[Graph] = Field(min_length=1, max_length=4)
    stages: list[_Stage] = Field(min_length=1, max_length=8)


def described_motion(body: str, texts: Sequence[str]) -> list[GraphBlockSpec]:
    """The graphs one ```draw block describes, of the first of ``texts`` it checks against."""
    try:
        data = json.loads(body)
    except ValueError:
        return []
    # A scene's own motion ("of": "incline") is ``setup_motion``'s.
    if not isinstance(data, dict) or data.get("kind") != "motion" or "of" in data:
        return []
    try:
        motion = _Motion.model_validate(data)
    except ValidationError as exc:
        logger.info("described motion not read: %s", exc.errors()[0].get("loc"))
        return []
    for text in [t for t in texts if t and t.strip()][:_MAX_TEXTS]:
        stages = _checked(motion, text)
        if stages is not None:
            # An automatic plot of a single velocity-like quantity should
            # show the requested quantity. Explicit graph choices stand.
            kinds = list(dict.fromkeys(motion.graphs))
            if (
                len(kinds) == 1
                and kinds[0] in {"speed", "velocity"}
                and not any(
                    asks_for_a_drawing(line.strip())
                    for line in re.split(r"[.?!;\n]|,\s+|\band\b", text)
                )
            ):
                targets = asks(text)
                if len(targets) == 1 and targets[0].dimension == result_dimension("m/s"):
                    kinds = ["speed" if targets[0].magnitude else "velocity"]
            return [_graph(kind, stages) for kind in kinds]
    logger.info("described motion not drawn: no text it checks against")
    return []


# A stage as the server draws it: start and end velocity (m/s), duration (s).
_Checked = tuple[list[tuple[float, float, float]], tuple[float, str], tuple[float, str]]


def _units(text: str) -> str:
    """ "3minutes": the units as the physics readers write them; "60 km/hr" too, which
    ``normalize_physics_units`` leaves as it is."""
    return _KM_PER_HOUR.sub(r"\1km/h", normalize_physics_units(text))


class _Reading:
    """The question's stated quantities, read in order: each stage's values are taken after
    the stage before's, so a value stated for one stage is never another's ("5 min" on the
    flat road is not the last stretch's)."""

    def __init__(self, text: str) -> None:
        self.text = text
        stated = Stated.of(_units(text))
        self.source = stated.text
        self.left = sorted(stated.left, key=lambda given: given.start)
        self.after = -1
        self.reached = -1
        # The written zeros a stage has not taken, each taken once and in order (reviews of
        # #3037), placed as the stated values are.
        # On the stated values' own plain text, so the two are placed alike (markup and
        # powers of ten folded, review of #3037).
        self.zeros = [found.start() for found in _STATED_ZERO.finditer(stated.text)]

    def take(self, written: str, sample: str) -> Given | None:
        read = list(read_givens(_units(written), PHYSICS_UNITS))
        kind = read_givens(f"1 {sample}", PHYSICS_UNITS)
        if len(read) != 1 or not kind or read[0].dimension != kind[0].dimension:
            return None
        # The next value of its kind the question states: one passed over is a stage left
        # out, and a graph that skips one is wrong from there on.
        one = next(
            (g for g in self.left if g.start > self.after and g.dimension == read[0].dimension),
            None,
        )
        if one is None or not _close(one, read[0]):
            return None
        self.left.remove(one)
        self.reached = max(self.reached, one.start)
        return one

    def take_zero(self) -> bool:
        """The zero the question writes next, when no speed it states comes before it: "moves
        at 20 m/s …, then brakes to 0 m/s" starts at no zero (review of #3037)."""
        speed = read_givens("1 m/s", PHYSICS_UNITS)[0].dimension
        for at in self.zeros:
            if at <= self.after:
                continue
            if any(self.after < g.start < at and g.dimension == speed for g in self.left):
                return False
            self.zeros.remove(at)
            self.reached = max(self.reached, at)
            return True
        return False

    def next_stage(self) -> None:
        self.after = self.reached

    def remaining_time(self, times: list[Given]) -> bool:
        """A solved follow-up may quote the revised duration again in the graph request."""
        if not times:
            return False
        pending = [g for g in self.left if g.dimension == times[-1].dimension]
        if len(pending) != 1:
            return bool(pending)
        (last,) = pending
        boundary = self.source.rfind("\n", 0, last.start)
        return not (
            boundary > self.after
            and "?" in self.source[boundary:]
            and stated_numbers(self.source[boundary:]).total() == 1
            and not changes_relatively(self.source[boundary:])
            and sum(t.si == last.si for t in times) == 1
        )

    def states_within(self, sample: str, end: int) -> bool:
        """This stage states a value of ``sample``'s kind, up to the end of the clause at
        ``end``, that nothing took."""
        kind = read_givens(f"1 {sample}", PHYSICS_UNITS)
        stop = clause_end(self.source, end)
        return bool(kind) and any(
            self.after < g.start < stop and g.dimension == kind[0].dimension for g in self.left
        )

    def states_more(self, sample: str) -> bool:
        """The question states another value of ``sample``'s kind after this stage's."""
        kind = read_givens(f"1 {sample}", PHYSICS_UNITS)
        return bool(kind) and any(
            g.start > self.after and g.dimension == kind[0].dimension for g in self.left
        )


def _checked(motion: _Motion, text: str) -> _Checked | None:
    """Each stage's velocities and duration in SI, and the units the axes take; None when a
    stage is not the question's. Only the last stage may be left out, and only when the
    question states no time for it (a last stretch with none, t15): one in the middle would
    shift every stage after it, and a last one the question times is part of the motion."""
    reading = _Reading(text)
    stages: list[tuple[float, float, float]] = []
    speeds: list[Given] = []
    times: list[Given] = []
    for index, stage in enumerate(motion.stages):
        # Read before the stage takes its values: a stage that fails may take its time.
        timed = reading.states_more("s")
        checked = _stage(
            stage,
            reading,
            stages[-1][1] if stages else None,
            graphs=set(motion.graphs),
        )
        if checked is None and index == len(motion.stages) - 1 and stages and not timed:
            break
        if checked is None:
            return None
        speeds += [given for _v, given in checked.velocities if given is not None]
        times.append(checked.duration)
        stages.extend(checked.intervals())
        reading.next_stage()
    if reading.remaining_time(times):
        return None
    if not stages or (not speeds and not any(stage.acceleration for stage in motion.stages)):
        return None
    if not all(math.isfinite(x) and abs(x) < 1e50 for row in stages for x in row):
        return None
    return stages, _one_unit(speeds, "m/s"), _one_unit(times, "s")


_Velocity = tuple[float, Given | None]


class _CheckedStage(NamedTuple):
    velocities: list[_Velocity]
    duration: Given
    halts: bool = False

    def intervals(self) -> list[tuple[float, float, float]]:
        """Split only a braking interval that would otherwise reverse the body."""
        (u, _), (v, _) = self.velocities
        dt = self.duration.si or self.duration.value
        if self.halts and u * v < 0:
            stop = dt * (u / (u - v))
            if 0 < stop < dt:
                return [(u, 0.0, stop), (0.0, 0.0, dt - stop)]
        return [(u, v, dt)]


def _stage(
    stage: _Stage, reading: _Reading, carried: float | None, *, graphs: set[Graph]
) -> _CheckedStage | None:
    """One stage's two velocities and its time. Its first velocity may be the one the stage
    before ended on, stated once ("to 20 m/s in 5 s, then brakes from it to rest in 4 s")."""
    if stage.acceleration is not None:
        return _integrated(stage, reading, carried, graphs)
    if stage.speed is None and stage.start is None and stage.end is None:
        # A duration alone carries forward the previous terminal velocity.
        dt = reading.take(stage.time, "s")
        if carried is None or dt is None or (dt.si or 0) <= 0:
            return None
        if reading.states_within("m/s²", dt.end):
            return None  # the stage changes speed at a rate the description left out
        return _CheckedStage([(carried, None)] * 2, dt)
    if stage.speed is not None and stage.end is not None:
        return None
    ends = (stage.speed, stage.speed) if stage.speed is not None else (stage.start, stage.end)
    if None in ends or (stage.speed is not None and stage.start is not None):
        return None
    first = _velocity(str(ends[0]), reading) or _carried_over(str(ends[0]), carried)
    # A steady speed is one value, taken once.
    second = first if stage.speed is not None else _velocity(str(ends[1]), reading)
    duration = reading.take(stage.time, "s")
    if first is None or second is None or duration is None or (duration.si or 0) <= 0:
        return None
    return _CheckedStage([first, second], duration)


def _travel_sign(source: str, segment: str) -> int | None:
    """Travel relative to the stated positive axis, independent of speed."""
    travel = without_axis(segment)
    sense = moving_sense(travel, 0, len(travel))
    axes = stated_positive(source)
    if not axes:
        return sense[1] if sense and sense[1] else None
    if len(axes) != 1 or not sense:
        return None
    positive = axes.pop()
    axis = moving_sense(positive, 0, len(positive))
    return sense[1] * axis[1] if axis and axis[0] == sense[0] else None


def _integrated(
    stage: _Stage, reading: _Reading, carried: float | None, graphs: set[Graph]
) -> _CheckedStage | None:
    """An acceleration fixes a change in velocity. An unknown origin cancels only in a(t)."""
    if stage.speed is not None or stage.end is not None or not stage.acceleration:
        return None
    first: _Velocity | None = None
    if stage.start is not None:
        first = _velocity(stage.start, reading) or _carried_over(stage.start, carried)
    elif carried is not None:
        first = (carried, None)
    elif graphs == {"acceleration"}:
        first = (0.0, None)
    rate = reading.take(stage.acceleration, "m/s²")
    dt = reading.take(stage.time, "s")
    if (
        first is None
        or rate is None
        or rate.si is None
        or dt is None
        or dt.si is None
        or dt.si <= 0
    ):
        return None
    lead = reading.source[reading.after + 1 : rate.start]
    if stage.start is not None and carried is None:
        if (
            first == (0.0, None)
            and not read_motion(lead).starts_at_rest
            and reading.states_within("m/s", rate.start)
        ):
            return None  # "20 m/s … until it stops" starts at no rest
        if first[1] is not None and "velocity" in graphs and stated_positive(reading.source):
            sign = _travel_sign(reading.source, lead)
            if sign is not None and sign * first[0] < 0:
                return None
    # Resolve unsigned changes along the direction of travel for this stage
    # alone. Given offsets refer to the normalized source.
    action = rate_action(reading.source, reading.after + 1, rate.start)
    change = interval_motion(reading.source, action, max(rate.end, dt.end))
    signed = reading.source[rate.start : rate.end].startswith(("+", "-", "\u2212"))
    direction = first[0]
    if (
        stage.start is None
        and carried is None
        and not signed
        and (change.brakes or change.speeds_up)
    ):
        sign = _travel_sign(reading.source, lead)
        if sign is None:
            return None
        direction = sign
    acceleration = change.acceleration(rate.si, direction, signed=signed)
    if (acceleration < 0) != stage.acceleration.strip().startswith(("-", "\u2212")):
        return None
    return _CheckedStage([first, (first[0] + acceleration * dt.si, None)], dt, change.halts)


def _close(one: Given, other: Given) -> bool:
    a = one.si if one.si is not None else one.value
    b = other.si if other.si is not None else other.value
    return math.isclose(abs(a), abs(b), rel_tol=1e-9)


def _velocity(written: str, reading: _Reading) -> _Velocity | None:
    """A velocity in m/s, and the stated speed it is (None for a rest the words say)."""
    cleaned = written.strip().replace("\u2212", "-")
    # "0" or "0 km/h", never "0.5m/s".
    if re.fullmatch(r"-?0+(?:\.0+)?(?:\s+\S+)?", cleaned):
        # A zero the question writes is taken, so the next velocity is the one after it; its
        # unit is no axis's ("0 km/h to 60 km/h" is drawn in km/h, as "from rest" is).
        written_zero = reading.take("0 m/s", "m/s")
        if written_zero is not None:
            reading.zeros = [at for at in reading.zeros if abs(at - written_zero.start) > 1]
            return 0.0, None
        if reading.take_zero():
            return 0.0, None
        text = _NEAR_REST.sub("", reading.text)
        motion = read_motion(text)
        rest = motion.starts_at_rest or motion.ends_at_rest or _AT_REST.search(text)
        return (0.0, None) if rest else None
    backward = cleaned.startswith("-")
    given = reading.take(cleaned.lstrip("-").strip(), "m/s")
    if given is None or given.si is None:
        return None
    # An explicitly signed value fixes its own direction, even for a single axis.
    if reading.source[given.start : given.end].startswith(("+", "-", "\u2212")):
        if backward != (given.si < 0):
            return None
    elif backward and not _two_ways(reading.text):
        return None
    return (-abs(given.si) if backward else abs(given.si)), given


def _carried_over(written: str, carried: float | None) -> _Velocity | None:
    """The velocity the stage before ended on, when ``written`` is it (in any unit)."""
    if carried is None:
        return None
    cleaned = written.strip().replace("\u2212", "-")
    read = read_givens(_units(cleaned.lstrip("-").strip()), PHYSICS_UNITS)
    if len(read) != 1 or read[0].si is None:
        return None
    velocity = -read[0].si if cleaned.startswith("-") else read[0].si
    return (carried, None) if math.isclose(velocity, carried, rel_tol=1e-9) else None


def _two_ways(text: str) -> bool:
    words = {w.lower() for w in re.findall(r"[a-z]+", text, re.I)}
    return (
        _OPPOSITE_DIRECTION.search(text) is not None
        or read_motion(text).turns_round
        or any(a in words and b in words for a, b in _OPPOSITE)
    )


def _one_unit(values: list[Given], si: str) -> tuple[float, str]:
    """SI units per unit the axis is drawn in, and its name: the question's own unit when
    every value of the kind is stated in it ("6 km/h", "2 km/h"; "5 min" and "3 minutes"),
    else the SI unit ("60 km/h" beside "80 m/s" draws m/s, the unit the working takes)."""
    scales = [v.si / v.value for v in values if v.si is not None and v.value]
    if scales and len(scales) == len(values) and all(math.isclose(x, scales[0]) for x in scales):
        return scales[0], values[0].unit
    return 1.0, si


def _graph(kind: Graph, checked: _Checked) -> GraphBlockSpec:
    stages, speed, time = checked
    t_scale, t_unit = time
    v_scale, v_unit = speed
    points: list[list[float]] = []
    start = travelled = 0.0
    for v0, v1, dt in stages:
        accel = (v1 - v0) / dt
        stop = -v0 / accel if accel else -1.0
        # The instant it turns back is a sample: a speed graph touches 0 there.
        instants = sorted(
            {dt * i / _SAMPLES for i in range(_SAMPLES + 1)} | ({stop} if 0 < stop < dt else set())
        )
        for at in instants:
            v = v0 + accel * at
            y = {
                "velocity": v / v_scale,
                "speed": abs(v) / v_scale,
                "acceleration": accel,
                "distance": travelled + _path(v0, accel, at),
            }[kind]
            points.append([round((start + at) / t_scale, 6), round(y, 6)])
        travelled += _path(v0, accel, dt)
        start += dt
    unit = {"velocity": v_unit, "speed": v_unit, "acceleration": "m/s²", "distance": "m"}[kind]
    symbol = SYMBOLS[kind]
    return GraphBlockSpec(
        type="trajectory",
        # The textbook letters: v for speed and velocity, a, and d for a distance.
        expr=f"{_LETTERS[kind]}(t)",
        variable="t",
        x_min=0.0,
        x_max=round(start / t_scale, 6),
        points=points,
        title=graph_title(symbol),
        x_label=axis_label(TIME, t_unit),
        y_label=axis_label(symbol, unit),
        quantity=SPOKEN[kind],
        trajectory_type="position_vs_time" if kind == "distance" else "velocity_vs_time",
    )


def _path(v0: float, accel: float, t: float) -> float:
    """The distance covered in ``t`` from ``v0`` at ``accel``, a turn back counted forward."""
    stop = -v0 / accel if accel else -1.0
    if 0 < stop < t:
        return abs(v0 * stop + 0.5 * accel * stop**2) + abs(0.5 * accel * (t - stop) ** 2)
    return abs(v0 * t + 0.5 * accel * t**2)
