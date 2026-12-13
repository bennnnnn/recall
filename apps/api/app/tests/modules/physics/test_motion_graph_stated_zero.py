"""A motion graph's start from zero, written as a number or in the app's languages (QA chat,
2026-12-12: "un coche acelera de 0 a 20 m/s en 5 segundos … dibújalo" drew nothing, and so
did "from 0 m/s to 20 m/s in 5 s": only "from rest" drew)."""

from __future__ import annotations

import json

import pytest

from app.modules.physics.numbers import normalize_physics_units
from app.modules.physics.scene_drawing.motion_graph import described_motion


def _body(start: str, time: str) -> str:
    stage = {"from": start, "to": "20 m/s", "time": time}
    return json.dumps({"kind": "motion", "graphs": ["velocity"], "stages": [stage]})


@pytest.mark.parametrize(
    ("question", "start", "time"),
    [
        ("a car accelerates from rest to 20 m/s in 5 s.", "0", "5 s"),
        ("a car accelerates from 0 m/s to 20 m/s in 5 s.", "0 m/s", "5 s"),
        ("a car accelerates from 0 to 20 m/s in 5 seconds.", "0 m/s", "5 seconds"),
        ("un coche acelera de 0 a 20 m/s en 5 segundos.", "0 m/s", "5 segundos"),
        ("un coche acelera desde el reposo hasta 20 m/s en 5 segundos.", "0", "5 segundos"),
    ],
)
def test_a_start_from_zero_the_question_writes_is_drawn(
    question: str, start: str, time: str
) -> None:
    assert len(described_motion(_body(start, time), [question])) == 1


@pytest.mark.parametrize(
    "question",
    [
        "a car moves at 20 m/s for 5 s.",
        # A zero that is no velocity (review of #3037).
        "a car moves at 20 m/s for 5 s; its acceleration is 0 m/s².",
        "a car reaches 20 m/s in 5 s. its acceleration is a) 0 b) 4 m/s² c) 100 m/s²",
        # "спокойно" (calmly) holds no "покоя" (rest).
        "Машина спокойно едет со скоростью 20 m/s 5 s.",
    ],
)
def test_a_zero_the_question_never_states_as_a_speed_is_refused(question: str) -> None:
    assert described_motion(_body("0", "5 s"), [question]) == []


def test_a_written_zero_keeps_the_question_s_unit_on_the_axis() -> None:
    """ "from 0 km/h to 60 km/h" was drawn in m/s, ending at 16.67 (review of #3037)."""
    body = json.dumps(
        {"kind": "motion", "graphs": ["velocity"],
         "stages": [{"from": "0 km/h", "to": "60 km/h", "time": "10 s"}]}
    )  # fmt: skip
    graphs = described_motion(body, ["a car speeds up from 0 km/h to 60 km/h in 10 s."])
    assert len(graphs) == 1 and "km/h" in graphs[0].model_dump_json()


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("5 segundos", "5s"),
        ("10 секунд", "10s"),
        ("3 minutos", "3min"),
        ("2 heures", "2h"),
        ("5 saniye", "5s"),
        ("los segundos pasan", "los segundos pasan"),
    ],
)
def test_time_units_in_the_apps_languages_are_read(written: str, read: str) -> None:
    assert normalize_physics_units(written).replace(" ", "") == read.replace(" ", "")


def test_a_written_zero_is_taken_once() -> None:
    """Stage 1 took "0 m/s": stage 2's "to 0 m/s" is none the question wrote (review of
    #3037)."""
    body = json.dumps(
        {"kind": "motion", "graphs": ["velocity"],
         "stages": [{"from": "0 m/s", "to": "20 m/s", "time": "5 s"},
                    {"from": "20 m/s", "to": "0 m/s", "time": "4 s"}]}
    )  # fmt: skip
    question = "A car accelerates from 0 m/s to 20 m/s in 5 s, then slows to 10 m/s in 4 s."
    assert described_motion(body, [question]) == []


def test_a_zero_that_is_a_position_is_no_speed() -> None:
    assert described_motion(_body("0", "5 s"), ["a car starts at x = 0 with 20 m/s for 5 s."]) == []


@pytest.mark.parametrize(
    "question",
    [
        "A car moves at 20 m/s for 5 s, then brakes to 0 m/s in 4 s.",
        "A car moves at 20 m/s for 5 s, then accelerates from 0 to 30 m/s in 4 s.",
    ],
)
def test_a_zero_later_in_the_question_starts_no_earlier_stage(question: str) -> None:
    """The car moves at a steady 20 m/s: a first stage from 0 is none the question wrote
    (review of #3037)."""
    body = json.dumps(
        {"kind": "motion", "graphs": ["velocity"],
         "stages": [{"from": "0", "to": "20 m/s", "time": "5 s"},
                    {"from": "20 m/s", "to": "0 m/s", "time": "4 s"}]}
    )  # fmt: skip
    assert described_motion(body, [question]) == []


def test_a_written_zero_is_placed_as_the_stated_values_are() -> None:
    """Typeset values before the zero moved it against the stated values (review of #3037)."""
    body = json.dumps(
        {"kind": "motion", "graphs": ["velocity"],
         "stages": [{"from": "0 m/s", "to": "20 m/s", "time": "5 s"},
                    {"from": "20 m/s", "to": "0 m/s", "time": "4 s"}]}
    )  # fmt: skip
    question = (
        "A car of mass $m = 1200\\,\\text{kg}$ and $F = 3.0 \\times 10^{3}\\,\\text{N}$ accelerates "
        "from 0 m/s to 20 m/s in 5 s, then slows to 10 m/s in 4 s."
    )
    assert described_motion(body, [question]) == []
