"""A picture asked for with no values is drawn from school defaults and titled an illustration.

Physics round (2026-12-02): "Show me an animation of two carts colliding and sticking
together", a ray diagram for an object between F and 2F of a convex lens, a transverse wave
with its wavelength and amplitude and a battery with two bulbs in parallel each got "I
couldn't draw this diagram": no value to hold a scene to.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.physics.scene_drawing.build import physics_fences
from app.modules.physics.scene_drawing.illustration import ILLUSTRATION_KEY, ILLUSTRATION_TITLE


def _specs(body: dict[str, Any], question: str, *, asked: bool = True) -> list[dict[str, Any]]:
    fences = physics_fences([json.dumps(body)], [question], None, True, asked)
    return [json.loads(fence.split("\n")[1]) for fence in fences]


@pytest.mark.parametrize(
    ("body", "question", "kind"),
    [
        (
            {"kind": "illustration", "of": "collision", "sticks": True},
            "Show me an animation of two carts colliding and sticking together.",
            "collision",
        ),
        # A scene block with no values is the same request.
        (
            {"kind": "scene", "scene": "collision", "values": {}, "sticks": True},
            "Show me an animation of two carts colliding and sticking together.",
            "collision",
        ),
        (
            {"kind": "illustration", "of": "lens", "object": "between F and 2F"},
            "Draw a ray diagram for an object placed between F and 2F in front of a convex lens.",
            "rays",
        ),
        # A circuit block with values the question never gave: its wiring, never its values.
        (
            {
                "kind": "circuit",
                "arrangement": "parallel",
                "supply": "12V",
                "resistors": ["Bulb 1", "Bulb 2"],
            },
            "Draw a circuit diagram of a battery with two bulbs connected in parallel.",
            "circuit",
        ),
        (
            {"kind": "illustration", "of": "wave", "wave": "transverse"},
            "Draw a transverse wave and label its wavelength and amplitude.",
            "wave",
        ),
        (
            {"kind": "illustration", "of": "projectile", "horizontal": True},
            "Animate a ball thrown horizontally off a cliff.",
            "projectile_motion",
        ),
    ],
)
def test_a_setup_with_no_values_is_illustrated(
    body: dict[str, Any], question: str, kind: str
) -> None:
    (spec,) = _specs(body, question)
    assert spec["type"] == kind
    assert spec["title"] == ILLUSTRATION_TITLE and spec["title_key"] == ILLUSTRATION_KEY
    assert spec["alt"].startswith("An illustration")


def test_the_circuit_illustration_is_bulbs_in_parallel_with_no_values() -> None:
    body = {"kind": "illustration", "of": "circuit", "arrangement": "parallel", "parts": "bulb"}
    (spec,) = _specs(body, "Draw two bulbs in parallel with a battery.")
    load = spec["circuit"]["load"]
    assert [part["part"] for part in load["parallel"]] == ["bulb", "bulb"]
    assert "label" not in spec["circuit"]["source"]


def test_the_wave_illustration_marks_wavelength_and_amplitude_by_letter() -> None:
    (spec,) = _specs({"kind": "illustration", "of": "wave"}, "Draw a transverse wave and label it.")
    assert [vector["label"] for vector in spec["vectors"]] == ["λ", "A"]


@pytest.mark.parametrize(
    ("body", "question"),
    [
        # A question that states a value has its own picture, never one of other values.
        (
            {"kind": "illustration", "of": "collision", "sticks": True},
            "A 3 kg cart at 4 m/s hits a 1 kg cart at rest and they stick. Show it.",
        ),
        # How two bodies collide is the picture: never a guess.
        ({"kind": "illustration", "of": "collision"}, "Animate two carts colliding."),
        # An object at F or inside it is no picture the lens builder draws.
        (
            {"kind": "illustration", "of": "lens", "object": "inside F"},
            "Draw a ray diagram for an object inside F of a convex lens.",
        ),
        ({"kind": "illustration", "of": "wave", "wave": "longitudinal"}, "Draw a sound wave."),
        # Any value stated: its defaults would contradict it (review).
        ({"kind": "illustration", "of": "pendulum"}, "A pendulum has a period of 3 s. Animate it."),
        (
            {"kind": "illustration", "of": "projectile", "horizontal": True},
            "A ball rolls off a table horizontally and lands 0.5 s later. Show me its path.",
        ),
        # An object put nowhere is no guess of beyond 2F (a magnifying glass is virtual).
        ({"kind": "illustration", "of": "lens"}, "Draw a ray diagram for a magnifying glass."),
        (
            {"kind": "illustration", "of": "refraction"},
            "Draw light refracting from glass into air.",
        ),
        ({"kind": "illustration", "of": "orbit"}, "Animate a satellite in orbit."),
        # Numbers with no unit and bodies said to be alike are values too (review of #2718).
        (
            {"kind": "illustration", "of": "projectile"},
            "Animate a projectile with v0 = 20 and theta = 30.",
        ),
        ({"kind": "illustration", "of": "atwood"}, "Show an Atwood machine with equal masses."),
        # Parts of two kinds: no picture of one kind stands for them.
        (
            {"kind": "illustration", "of": "circuit", "arrangement": "series"},
            "Draw a battery, a resistor and a bulb in series.",
        ),
    ],
)
def test_no_illustration_over_stated_values_or_an_unsaid_setup(
    body: dict[str, Any], question: str
) -> None:
    assert _specs(body, question) == []


def test_a_picture_not_asked_for_is_never_an_illustration() -> None:
    body = {"kind": "illustration", "of": "wave"}
    assert _specs(body, "What is a transverse wave?", asked=False) == []


def test_a_wave_is_drawn_from_the_values_the_question_states() -> None:
    body = {"kind": "wave", "wavelength": "2 m", "amplitude": "0.5 m"}
    (spec,) = _specs(body, "Draw a wave of wavelength 2 m and amplitude 0.5 m.")
    assert spec["title_key"] == "wave"
    assert [vector["label"] for vector in spec["vectors"]] == ["λ = 2 m", "A = 0.5 m"]


@pytest.mark.parametrize(
    ("body", "question"),
    [
        ({"kind": "wave", "wave": "longitudinal", "wavelength": "0.5 m"},
         "Draw a longitudinal sound wave of wavelength 0.5 m."),
        # A rope's length is no wavelength beside an amplitude left unused.
        ({"kind": "wave", "wavelength": "2 m"},
         "A rope 2 m long carries a wave of amplitude 0.1 m. Draw the wave."),
    ],
)  # fmt: skip
def test_a_wave_block_that_leaves_a_length_or_names_another_wave_draws_nothing(
    body: dict[str, Any], question: str
) -> None:
    assert _specs(body, question) == []


def test_a_wave_value_the_question_does_not_state_draws_nothing() -> None:
    body = {"kind": "wave", "wavelength": "3 m"}
    assert _specs(body, "Draw a wave of wavelength 2 m.") == []


def test_only_a_picture_asked_for_offers_waves_and_illustrations() -> None:
    from app.modules.physics.scene_drawing.contract import (
        ILLUSTRATION_VOCABULARY,
        WAVE_VOCABULARY,
    )
    from app.modules.physics.scene_drawing.figure_read import _prompt

    assert ILLUSTRATION_VOCABULARY in _prompt(True) and WAVE_VOCABULARY in _prompt(True)
    assert ILLUSTRATION_VOCABULARY not in _prompt(False)
    assert WAVE_VOCABULARY not in _prompt(False)


def test_a_circuit_block_s_resistors_are_the_question_s_bulbs() -> None:
    body = {"kind": "circuit", "arrangement": "parallel", "resistors": ["R1", "R2"]}
    (spec,) = _specs(body, "Draw a circuit diagram of a battery with two bulbs in parallel.")
    assert [part["part"] for part in spec["circuit"]["load"]["parallel"]] == ["bulb", "bulb"]


def test_a_wave_is_labelled_with_the_question_s_value() -> None:
    (spec,) = _specs({"kind": "wave", "wavelength": "λ = 2 m"}, "Draw a wave with λ = 2 m.")
    assert [vector["label"] for vector in spec["vectors"]] == ["λ = 2 m", "A"]


@pytest.mark.parametrize(
    ("question", "kind", "title"),
    [
        # Live (2026-12-03): the read named an illustration of a pendulum the question gives
        # the length of; it is that pendulum, held to its values as any scene is.
        ("Animate a simple pendulum 1 m long swinging.", "pendulum", "Pendulum"),
        (
            "Animate a projectile launched at 25 m/s at 60° above the horizontal.",
            "projectile",
            "Projectile",
        ),
    ],
)
def test_an_illustration_of_a_stated_setup_is_its_own_scene(
    question: str, kind: str, title: str
) -> None:
    (spec,) = _specs({"kind": "illustration", "of": kind}, question)
    assert spec["title"] == title and spec.get("title_key") != ILLUSTRATION_KEY


@pytest.mark.parametrize(
    "question",
    [
        # A required part's value not stated, or two values of one kind: nothing drawn.
        "A pendulum has a period of 3 s. Animate it.",
        "Show two carts colliding: 3 kg at 4 m/s and 1 kg at rest, sticking together.",
    ],
)
def test_an_illustration_with_values_it_cannot_place_draws_nothing(question: str) -> None:
    body = {"kind": "illustration", "of": "pendulum" if "pendulum" in question else "collision"}
    if "carts" in question:
        body["sticks"] = True
    assert _specs(body, question) == []
