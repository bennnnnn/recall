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


def test_a_zero_the_question_never_states_is_still_refused() -> None:
    assert described_motion(_body("0", "5 s"), ["a car moves at 20 m/s for 5 s."]) == []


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
