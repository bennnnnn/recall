"""The fifth review of #2782, held: the right answer or picture, or none, never a wrong one.

Each case is the review's own question or a look-alike of it. Correctness comes first: a
picture of another world or setup, or a standing wave read with the wrong ends, is worse than
no picture, so the parts that kept drawing look-alikes wrong (re-reading a setup whose asks
the readers decline, a frame guard, a floating body's forces) left the PR, and these cases
draw what main draws.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.scene_drawing.figure_read import normalized, problem_fences
from app.tests.modules.physics.support import answer_number

_SETTINGS = Settings(math_tools_enabled=True)
_PENDULUM = {"kind": "pendulum", "length": "0.8 m"}
_SERIES = {"kind": "circuit", "arrangement": "series", "supply": "6 V", "resistors": ["2 Ω", "4 Ω"]}
_BANKED = {"kind": "banked_curve", "angle": "15°"}


def _drawn(question: str, block: dict[str, Any], earlier: list[str] | None = None) -> list[str]:
    """The type and alt text of each picture the block draws of the question, asked to see."""
    fences = problem_fences([json.dumps(normalized(block))], question, earlier or [], True)
    specs = [json.loads(fence.split("\n", 1)[1].rsplit("```", 1)[0]) for fence in fences]
    return [f"{spec['type']}: {spec.get('alt') or ''}" for spec in specs]


def _checked(question: str) -> str | None:
    intent = extract_physics_intent(question)
    if intent is None or intent.physics_op != "resonance_frequency":
        return None
    block = build_verified_physics_block(intent, _SETTINGS)
    return None if block is None else block.canonical_answer


@pytest.mark.parametrize(
    "question",
    [
        # High: the parts carry the world; the setup before them is no Earth swing.
        "A 0.8 m pendulum is released from 10°. (a) What is its period on the Moon? (b) Draw it.",
        "A 0.8 m pendulum is released from 10°. (a) What is its period on Jupiter? (b) Draw it.",
        "A 0.8 m pendulum is released from 10°. (a) What is its period where g = 1.6 m/s²? "
        "(b) Draw it.",
        "A 0.8 m pendulum is released from 10°. (a) What is its period in a lift accelerating "
        "upwards at 2 m/s²? (b) Draw it.",
        "A 0.8 m pendulum is released from 10°. (a) What is its period in a lift falling "
        "freely? (b) Draw it.",
        # The same without parts.
        "A 0.8 m pendulum is released from 10°. What is its period on the Moon? Draw it.",
        "A 0.8 m pendulum is released from 10°. What is its period on Jupiter? Draw it.",
    ],
)
def test_a_world_in_a_part_is_never_drawn_as_earth(question: str) -> None:
    assert _drawn(question, _PENDULUM) == []


@pytest.mark.parametrize(
    "question",
    [
        "A 0.8 m pendulum. (a) What is its period on the Moon? (b) Draw it.",
        "A 0.8 m pendulum is released from 10° on the Moon. (a) What is its speed at the lowest "
        "point? (b) Draw it.",
    ],
)
def test_a_world_the_readers_read_is_drawn_in_it(question: str) -> None:
    # T = 2π √(0.8 / 1.62) = 4.42 s on the Moon.
    (picture,) = _drawn(question, _PENDULUM)
    assert picture.startswith("pendulum:") and "4.42 s" in picture


@pytest.mark.parametrize(
    "question",
    [
        # Medium: a banked curve is about its own centripetal acceleration.
        "A curve of radius 80 m is banked at 15 degrees. Find the speed at which no friction is "
        "needed, and the car's acceleration. Draw it.",
        "A car goes round a curve of radius 80 m banked at 15°. Find the speed at which no "
        "friction is needed and its centripetal acceleration. Draw it.",
    ],
)
def test_a_banked_curve_is_drawn_whatever_it_asks_of_the_car(question: str) -> None:
    (picture,) = _drawn(question, _BANKED)
    assert "banked at 15°" in picture


@pytest.mark.parametrize(
    ("question", "hertz"),
    [
        # High: free ends are a half-wave rod, f = v / 2L; any reading but that is no answer.
        ("A standing wave is set up in an aluminium rod 1.0 m long clamped at its centre with "
         "free ends. The wave speed is 5000 m/s. Find the fundamental frequency.", 2500.0),
        ("A standing wave is set up in a bar 0.5 m long, free at each end. The wave speed is "
         "3000 m/s. Find the fundamental frequency.", 3000.0),
        ("A standing wave is set up in a bar 0.5 m long with two free ends. The wave speed is "
         "3000 m/s. Find the fundamental frequency.", 3000.0),
        ("A standing wave is set up in a bar 0.5 m long with both ends free. The wave speed is "
         "3000 m/s. Find the fundamental frequency.", 3000.0),
        # Medium: a wire, an open organ pipe, a rope tied at both ends: f = v / 2L.
        ("A standing wave is set up on a 1.2 m wire. The wave speed is 240 m/s. Find the "
         "fundamental frequency.", 100.0),
        ("A standing wave is set up in an open organ pipe 0.5 m long. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 340.0),
        ("A standing wave is set up on a rope 2 m long tied at both ends. The wave speed is "
         "10 m/s. Find the fundamental frequency.", 2.5),
        # Low: a pipe closed at both ends is a half-wave pipe too.
        ("A standing wave forms in a closed-closed pipe 0.5 m long. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 340.0),
    ],
)  # fmt: skip
def test_a_standing_wave_is_answered_right_or_not_at_all(question: str, hertz: float) -> None:
    answer = _checked(question)
    assert answer is None or answer_number(answer) == pytest.approx(hertz, rel=5e-3), answer


@pytest.mark.parametrize(
    ("question", "hertz"),
    [
        ("A standing wave is set up on a 1.2 m wire. The wave speed is 240 m/s. Find the "
         "fundamental frequency.", 100.0),
        ("A standing wave is set up in an open organ pipe 0.5 m long. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 340.0),
        ("A standing wave is set up in a bar 0.5 m long with two free ends. The wave speed is "
         "3000 m/s. Find the fundamental frequency.", 3000.0),
    ],
)  # fmt: skip
def test_the_standing_waves_main_answers_are_still_answered(question: str, hertz: float) -> None:
    answer = _checked(question)
    assert answer is not None and answer_number(answer) == pytest.approx(hertz, rel=5e-3)


@pytest.mark.parametrize(
    ("question", "holder"),
    [
        ("A rod 1.0 m long is clamped at its centre with free ends. Draw the fundamental.",
         "string"),
        ("A closed-closed pipe is 0.5 m long. Draw the fundamental.", "closed_pipe"),
        ("A closed-closed pipe is 0.5 m long. Draw the fundamental.", "open_pipe"),
        ("A rope 2 m long is tied at both ends. Draw the fundamental.", "string"),
        ("A pipe 0.6 m long with one open end. Draw the fundamental.", "closed_pipe"),
        ("A half-open pipe is 0.6 m long. Draw the fundamental.", "closed_pipe"),
    ],
)  # fmt: skip
def test_ends_the_solver_does_not_read_draw_no_harmonic(question: str, holder: str) -> None:
    length = "1.0 m" if "rod" in question else "2 m" if "rope" in question else "0.6 m"
    length = "0.5 m" if "closed-closed" in question else length
    block = {"kind": "standing_wave", "holder": holder, "length": length, "harmonics": [1]}
    assert _drawn(question, block) == []


@pytest.mark.parametrize(
    ("question", "holder", "shown"),
    [
        ("A 1.2 m wire is fixed at both ends. Draw the fundamental.", "string", "1.2 m string"),
        ("An open organ pipe is 0.5 m long. Draw the fundamental.", "open_pipe",
         "pipe open at both ends"),
    ],
)  # fmt: skip
def test_ends_the_solver_reads_draw_their_harmonic(question: str, holder: str, shown: str) -> None:
    length = "1.2 m" if "wire" in question else "0.5 m"
    block = {"kind": "standing_wave", "holder": holder, "length": length, "harmonics": [1]}
    (picture,) = _drawn(question, block)
    assert picture.startswith("wave:") and shown in picture


@pytest.mark.parametrize(
    ("question", "block"),
    [
        # A setup whose asks the readers decline is not read again without them: each of these
        # drew a swing on the ground or a steady 1 A, its condition left out.
        ("A 0.8 m pendulum swings in water, released from 10°. Find its period and maximum "
         "speed, and draw it.", _PENDULUM),
        ("A damped 0.8 m pendulum is released from 10°. Find its period and maximum speed, and "
         "draw it.", _PENDULUM),
        ("A 0.8 m pendulum hangs in a train that is speeding up, released from 10°. Find its "
         "period and maximum speed, and draw it.", _PENDULUM),
        ("A 6 V battery is connected to a 2 Ω and a 4 Ω resistor in series with a capacitor. "
         "Find the current and the voltage across each resistor, and draw the circuit.",
         _SERIES),
        ("A 6 V battery is connected to a 2 Ω and a 4 Ω resistor in series, with the switch "
         "open. Find the current and the voltage across each resistor, and draw the circuit.",
         _SERIES),
        ("A 6 V battery is connected to a 2 Ω and a 4 Ω resistor in series with a lamp. Find "
         "the current and the voltage across each resistor, and draw the circuit.", _SERIES),
    ],
)  # fmt: skip
def test_a_condition_the_readers_leave_out_draws_nothing(
    question: str, block: dict[str, Any]
) -> None:
    assert _drawn(question, block) == []


@pytest.mark.parametrize(
    ("question", "earlier", "body"),
    [
        # The floating-body picture left the PR: these draw nothing, as on main.
        ("A steel ship floats on water. Why doesn't the ship sink? Draw the forces on the ship.",
         [], "ship"),
        ("draw the forces on the floating ship",
         ["Why does a steel ship float when a steel bolt does not float?"], "ship"),
        ("A wooden block of mass 2 kg floats in water. Draw the forces on the block.", [],
         "block"),
    ],
)  # fmt: skip
def test_a_floating_body_draws_nothing(question: str, earlier: list[str], body: str) -> None:
    block = {"kind": "forces", "body": body, "forces": ["weight", "upthrust"]}
    assert _drawn(question, block, earlier) == []
