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


@pytest.mark.parametrize(
    "question",
    [
        # A nature asked is no diverging element (review of #2721): left to the other laws.
        "A 3 cm tall object is placed 20 cm in front of a concave mirror of focal length 10 cm. "
        "Find the position and size of the image. Is it a real or virtual image?",
    ],
)
def test_a_nature_asked_never_signs_the_element(question: str) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "image_place_and_size"
    place, height = solve_physics(intent).quantities
    assert place.value == pytest.approx(20.0) and place.detail == "real, in front of the mirror"
    assert height.value == pytest.approx(3.0) and height.detail == "inverted, the same size"


@pytest.mark.parametrize(
    "question",
    [
        # A lens and a mirror together, or the image's own distance given: declined here.
        "An object 2 cm tall is 30 cm in front of a convex lens of focal length 10 cm, and a "
        "concave mirror is placed behind the lens. Find the position and height of the image.",
        "A convex lens of focal length 10 cm forms an image 30 cm from the lens. The object is "
        "2 cm tall. Find the position of the object and the height of the image.",
    ],
)
def test_two_elements_or_a_stated_image_are_not_read_here(question: str) -> None:
    intent = extract_physics_intent(question)
    assert intent is None or intent.physics_op != "image_place_and_size"


def test_a_closing_statement_asks_nothing() -> None:
    intent = extract_physics_intent(
        "A 2 cm tall object is placed 30 cm from a convex lens of focal length 10 cm. Where is "
        "the image located? Assume the object height is measured from the axis."
    )
    assert intent is None or intent.physics_op != "image_place_and_size"


def test_millimetres_stay_millimetres_and_magnification_is_answered_when_asked() -> None:
    intent = extract_physics_intent(
        "An object 4 mm tall is placed 300 mm in front of a convex lens of focal length 100 mm. "
        "Find the position and magnification of the image."
    )
    assert intent is not None and intent.physics_op == "image_place_and_size"
    place, magnification = solve_physics(intent).quantities
    assert place.value == pytest.approx(150.0) and place.unit == "mm"
    assert magnification.value == pytest.approx(0.5) and magnification.unit == ""


def test_an_ask_beside_place_and_size_is_left_to_the_model() -> None:
    """The mirror's radius asked too: the op answers two of three asks (review of #2721)."""
    from app.modules.physics.parts import answers_count

    question = (
        "An object 4.0 cm tall is placed 10 cm in front of a concave mirror of focal length "
        "15 cm. Find the position and height of the image, and the radius of curvature."
    )
    intent = extract_physics_intent(question)
    assert intent is not None and answers_count(intent) == 2
    described = extract_physics_intent(
        "An object 4.0 cm tall is placed 10 cm in front of a concave mirror of focal length "
        "15 cm. Find the position and height of the image and describe it."
    )
    assert described is not None and answers_count(described) == 3


@pytest.mark.parametrize(
    "question",
    [
        # Review of #2721: a length from the focal point, light said to diverge, a given's
        # "high" in the question's sentence, a height asked of an object with none.
        "A 2 cm tall object is placed 20 cm from the focal point of a concave mirror of focal "
        "length 10 cm. Find the position and height of the image.",
        "Light diverging from a 2 cm tall object placed 10 cm in front of a lens of focal "
        "length 15 cm passes through it. Find the position and height of the image.",
        "An object 3 cm high is placed 10 cm in front of a concave mirror of focal length 15 "
        "cm; where is the image and what is the radius of curvature?",
        "An object is placed 40 cm in front of a concave mirror of focal length 10 cm. Find the "
        "position and height of the image.",
    ],
)
def test_lookalikes_are_not_read_as_place_and_size(question: str) -> None:
    intent = extract_physics_intent(question)
    assert intent is None or intent.physics_op != "image_place_and_size"


@pytest.mark.parametrize(
    ("question", "element"),
    [
        (
            "An object 3.0 cm tall is placed 40 cm in front of a concave mirror of focal length "
            "10 cm. Find the position and height of the image.",
            "concave_mirror",
        ),
        (
            "An object 2 cm tall is placed 30 cm from a converging lens of focal length 10 cm. "
            "Find the position and size of the image.",
            "converging_lens",
        ),
        (
            "An object 2.0 cm tall is placed 10 cm in front of a convex mirror of focal length "
            "15 cm. Where is the image and how tall is it?",
            "convex_mirror",
        ),
        (
            # A diverging lens has its ray diagram too (physics round, 2026-12-17, T10 #7).
            "An object is placed 30 cm from a concave lens of focal length 10 cm. Find the "
            "image distance and the magnification.",
            "diverging_lens",
        ),
    ],
)
def test_image_is_drawn_with_the_correct_element(question: str, element: str) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "image_place_and_size"
    (scene,) = solve_physics(intent).simulation_specs
    assert scene.optics is not None and scene.optics.element == element
