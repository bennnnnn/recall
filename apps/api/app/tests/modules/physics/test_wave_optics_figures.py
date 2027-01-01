"""Wave-optics diagrams are tied to the student's values and named media."""

from __future__ import annotations

import math

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.extractors.wave_optics import brewster, double_slit, single_slit
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("indices", "tangent"),
    [
        ("n2 = 1.5 and n1 = 1", 1.5),
        ("n1 = 1.5 and n2 = 1", 1 / 1.5),
        ("n1 = 1.33 and n2 = 1.5", 1.5 / 1.33),
    ],
)
def test_brewster_binds_by_medium(indices: str, tangent: float) -> None:
    intent = extract_physics_intent(f"Find Brewster's angle for {indices}. Draw the rays.")
    assert intent and intent.physics_op == "brewster_angle"
    result = solve_physics(intent)
    angle = math.degrees(math.atan(tangent))
    assert result.quantities[0].value == pytest.approx(angle)
    (scene,) = result.simulation_specs
    assert scene.optics
    transmitted, reflected = scene.optics.rays
    a, b = transmitted.points[-1], reflected.points[-1]
    assert a[1] < 0 < b[1]
    assert a[0] * b[0] + a[1] * b[1] == pytest.approx(0)
    assert scene.angles[0].end_deg - 90 == pytest.approx(angle)
    assert scene.angles[0].label == scene.angles[-1].label


def test_requested_rays_use_an_ordered_pair_even_without_a_model_drawing() -> None:
    question = (
        "Light in air (n = 1.00) hits glass (n = 1.50). Find Brewster's angle. Draw the rays."
    )
    (picture,) = problem_fences([], question, [], True)
    assert "56.31" in picture and "33.69" in picture
    assert not problem_fences([], question, [], False)


@pytest.mark.parametrize(
    "indices",
    ["n1=1 and n1=1.5", "n=1 and n=1.5", "n2=1.5", "n1=1, n2=1.5, n3=2", "from n2=1.5 to n1=1.0"],
)
def test_missing_ambiguous_or_contradictory_media_are_declined(indices: str) -> None:
    assert brewster(f"Find Brewster's angle for {indices}.") is None


@pytest.mark.parametrize(
    ("question", "value", "double"),
    [
        (
            "Light of wavelength 600 nm passes through a double slit with separation 0.30 mm. A screen is 2.0 m away. Find the spacing of adjacent bright fringes. Draw the pattern with a scale.",
            0.004,
            True,
        ),
        (
            "A 0.20 mm wide single slit is illuminated by light of wavelength 500 nm. A screen is 2 m from the slit. Find the width of the central maximum. Draw the intensity pattern with its first minima labeled.",
            0.010,
            False,
        ),
        (
            "In a double-slit experiment a screen distance of 150 cm, a slit separation of 0.25 mm and a wavelength of 500 nm are used. Find the fringe spacing.",
            0.003,
            True,
        ),
    ],
)
def test_pattern_coordinates_follow_the_measurements(
    question: str, value: float, double: bool
) -> None:
    intent = extract_physics_intent(question + " Plot the pattern.")
    assert intent
    result = solve_physics(intent)
    assert result.quantities[0].value == pytest.approx(value)
    (graph,) = result.graph_specs
    assert graph.x_label == "x (mm)"
    mid = len(graph.points) // 2
    assert graph.points[mid] == [0, 1]
    for side in [-1, 1]:
        assert graph.points[mid + side * (20 if double else 40)] == pytest.approx(
            [side * value * 500, 0]
        )
        if double:
            assert graph.points[mid + side * 40] == pytest.approx([side * value * 1000, 1])
        else:
            assert graph.points[mid + side * 20][1] == pytest.approx(4 / math.pi**2)


def test_missing_lengths_are_never_borrowed_from_a_different_role() -> None:
    assert not double_slit("The slit separation is 0.2 mm. The screen distance is 2 m.")
    assert not single_slit(
        "The slit separation is 0.2 mm. The wavelength is 500 nm. A screen is 2 m away."
    )
    assert not single_slit(
        "The wavelength is 500 nm. The screen is 1 m away. The screen is 2 m away."
    )


@pytest.mark.parametrize(
    ("kind", "size", "ask"),
    [
        ("single", "width", "the distance from the centre to the first minimum"),
        ("single", "width", "the half width of the central maximum"),
        ("single", "width", "the central width and the distance to the first minimum"),
        ("single", "width", "the width of the central maximum in degrees"),
        ("double", "separation", "the distance between the second and fourth bright fringes"),
        ("double", "separation", "the distance between adjacent bright and dark fringes"),
    ],
)
def test_lengths_with_different_physical_meanings_are_not_substituted(
    kind: str, size: str, ask: str
) -> None:
    setup = (
        f"In {kind} slit diffraction, wavelength is 500 nm, slit {size} is 0.1 mm, "
        "and screen distance is 2 m. "
    )
    assert extract_physics_intent(setup + f"Find {ask}.") is None
    valid = "the central width" if kind == "single" else "the fringe spacing"
    intent = extract_physics_intent(setup + f"Find {valid} in mm.")
    assert intent
    expected = 0.02 if kind == "single" else 0.01
    assert solve_physics(intent).quantities[0].value == pytest.approx(expected)


_SLITS = (
    "In a double slit experiment the wavelength is 500 nm, the slit separation is 0.1 mm and "
    "the screen distance is 2 m. "
)


@pytest.mark.parametrize(
    "ask",
    [
        "Find the fringe spacing and sketch the pattern.",
        "Find the fringe spacing in millimetres.",
        r"Find the fringe spacing in \(\mathrm{mm}\).",
    ],
)
def test_a_slit_result_is_asked_in_other_words(ask: str) -> None:
    intent = extract_physics_intent(_SLITS + ask)
    assert intent and solve_physics(intent).quantities[0].value == pytest.approx(0.01)
    assert extract_physics_intent(_SLITS + "Find the fringe spacing in degrees.") is None


def test_a_slits_width_is_no_separation() -> None:
    q = (
        "In a double slit experiment, the slits are 0.2 mm wide. The wavelength is 500 nm and "
        "the screen distance is 2 m. Find the fringe spacing."
    )
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize(
    "q",
    [
        "Question 3: Find Brewster's angle for n1 = 1 and n2 = 1.5.",
        "3) Find Brewster's angle for n₁ = 1 and n₂ = 1.5.",
        "Light in air (n = 1.00) hits glass (n = 1.50). Find Brewster's angle.",
    ],
)
def test_brewster_reads_past_the_exercise_number(q: str) -> None:
    intent = extract_physics_intent(q)
    assert intent and solve_physics(intent).quantities[0].value == pytest.approx(56.31, abs=0.01)


@pytest.mark.parametrize("ask", ["the angle of refraction", "the angle between the two rays"])
def test_another_angle_at_brewster_incidence_is_not_brewsters(ask: str) -> None:
    q = f"Light goes from air (n1 = 1.00) into glass (n2 = 1.50) at Brewster incidence. Find {ask}."
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        (
            "Find the central width in single slit diffraction with wavelength 500 nm, slit "
            "width 0.1 mm and screen distance 2 m.",
            "0.02 m",
        ),
        (
            "In single slit diffraction the wavelength is 500 nm, slit width 0.1 mm and screen "
            "distance 2 m. Find the central width in radians.",
            None,
        ),
    ],
)
def test_a_slit_question_may_ask_before_its_setup(question: str, answer: str | None) -> None:
    from app.core.config import get_settings
    from app.modules.physics.prompt import solve_physics_request

    _, block = solve_physics_request(question, get_settings(), True)
    assert (block and block.canonical_answer) == answer
