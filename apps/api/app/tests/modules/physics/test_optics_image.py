"""A mirror's or a lens's image, its place and its size asked together, real is positive."""

from __future__ import annotations

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("question", "distance", "side", "size", "nature"),
    [
        # Physics QA round 2 (o02): the model took the concave mirror's f as -15 cm.
        (
            "An object 4.0 cm tall is placed 10 cm in front of a concave mirror of focal "
            "length 15 cm. Find the position and height of the image and describe it.",
            30.0,
            "virtual, behind the mirror",
            12.0,
            "upright, magnified",
        ),
        (
            "An object 2.0 cm tall is placed 10 cm in front of a convex mirror of focal length "
            "15 cm. Where is the image and how tall is it?",
            6.0,
            "virtual, behind the mirror",
            1.2,
            "upright, diminished",
        ),
        (
            "An object 3.0 cm tall is placed 40 cm in front of a concave mirror of focal length "
            "10 cm. Find the position and height of the image.",
            40 / 3,
            "real, in front of the mirror",
            1.0,
            "inverted, diminished",
        ),
        (
            "An object 2 cm tall stands 6 cm from a converging lens of focal length 10 cm. Find "
            "the position and size of the image.",
            15.0,
            "virtual, on the object's side",
            5.0,
            "upright, magnified",
        ),
        (
            "An object is placed 30 cm from a concave lens of focal length 10 cm. Find the "
            "image distance and the magnification.",
            7.5,
            "virtual, on the object's side",
            0.25,
            "upright, diminished",
        ),
    ],
)
def test_the_image_place_and_size_are_read_and_solved(
    question: str, distance: float, side: str, size: float, nature: str
) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "image_place_and_size"
    place, height = solve_physics(intent).quantities
    assert place.value == pytest.approx(distance) and place.detail == side
    assert height.value == pytest.approx(size) and height.detail == nature


@pytest.mark.parametrize(
    "question",
    [
        # One ask: the image distance's own law, as before.
        "An object is placed 10 cm in front of a concave mirror of focal length 15 cm. Where is "
        "the image?",
        # A sign written on a distance is a convention of the question's own.
        "An object 2 cm tall is at u = -10 cm from a concave mirror of focal length 15 cm. Find "
        "the position and height of the image.",
        # No element named.
        "An object 2 cm tall is 10 cm from a pinhole. Find the position and height of the image.",
    ],
)
def test_other_questions_are_not_read_as_place_and_size(question: str) -> None:
    intent = extract_physics_intent(question)
    assert intent is None or intent.physics_op != "image_place_and_size"
