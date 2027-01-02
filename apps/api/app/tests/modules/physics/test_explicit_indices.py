"""Explicit and implied refractive indices agree in the answer and scene."""

import json
import math

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("medium", "first", "second"),
    [
        ("air", "1", "1.5"),
        ("air", "1.0003", "1.5"),
        ("a vacuum", "1", "2"),
        ("water", "1.33", "1.5"),
        ("glass", "1.5", "1"),
    ],
)
def test_explicit_indices_drive_both_refraction_paths(medium: str, first: str, second: str) -> None:
    dest = "air" if second == "1" else "glass"
    question = (
        f"Light goes from {medium} (n = {first}) into {dest} (n = {second}) "
        "at 30° to the normal. Find the refraction angle."
    )
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "snell_refraction_angle"
    result = solve_physics(intent)
    expected = math.degrees(math.asin(float(first) * 0.5 / float(second)))
    assert result.quantities[0].value == pytest.approx(expected, abs=0.005)
    values = {"angle": "30°", "index_from": first, "index": second}
    block = {"kind": "scene", "scene": "refraction", "values": values}
    (fence,) = problem_fences([json.dumps(block)], question, [], True)
    drawn = json.loads(fence.splitlines()[1])
    assert drawn["alt"] == result.simulation_specs[0].alt
    values.update(index_from=second, index=first)
    assert not problem_fences([json.dumps(block)], question, [], True)


def test_an_explicit_incident_index_cannot_fill_both_media() -> None:
    question = "Light goes from air (n = 1) into glass at 30° to the normal. Find refraction angle."
    assert extract_physics_intent(question) is None


@pytest.mark.parametrize("link", ["to", "into", "through a slab of"])
def test_unstated_source_does_not_take_the_destination_index(link: str) -> None:
    text = (
        f"Light goes from air {link} glass of refractive index 1.5 at 30° to the normal. "
        "Find the angle of refraction."
    )
    intent = extract_physics_intent(text)
    assert intent and intent.physics_params == {"n1": 1, "n2": 1.5, "angle": 30}
    assert solve_physics(intent).simulation_specs


@pytest.mark.parametrize(
    ("passage", "source", "target"),
    [
        ("air with refractive index 1.0003 into glass of refractive index 1.5", 1.0003, 1.5),
        ("air of refractive index 1.01 into glass (n = 1.5)", 1.01, 1.5),
        ("a vacuum into air (n = 1.0003)", 1, 1.0003),
    ],
)
def test_only_the_source_can_supply_the_incident_index(
    passage: str, source: float, target: float
) -> None:
    text = f"Light goes from {passage} at 30° to the normal. Find the angle of refraction."
    intent = extract_physics_intent(text)
    assert intent and intent.physics_params == {"n1": source, "n2": target, "angle": 30}
    assert solve_physics(intent).simulation_specs


@pytest.mark.parametrize("label", ["refractive index", "index of refraction"])
def test_whole_indices_in_prose_belong_to_their_own_medium(label: str) -> None:
    text = (
        f"Light goes from glass of {label} 1.5 into air of {label} 1 at 30° to the normal. "
        "Find the angle of refraction."
    )
    values = {"angle": "30°", "index_from": "1.5", "index": "1"}
    block = {"kind": "scene", "scene": "refraction", "values": values}
    (fence,) = problem_fences([json.dumps(block)], text, [], True)
    assert json.loads(fence.splitlines()[1])["type"] == "rays"
    values.update(index_from="1", index="1.5")
    assert not problem_fences([json.dumps(block)], text, [], True)


@pytest.mark.parametrize("verb", ["is incident", "falls", "shines"])
@pytest.mark.parametrize("boundary", ["on", "onto"])
def test_transition_after_source(verb: str, boundary: str) -> None:
    text = (
        f"Light {verb} from air {boundary} a glass block (n = 1.5) at 30° to the normal. "
        "Find the angle of refraction."
    )
    intent = extract_physics_intent(text)
    assert intent is not None and intent.physics_op == "snell_refraction_angle"
    assert solve_physics(intent).quantities[0].value == pytest.approx(19.47, abs=0.005)


@pytest.mark.parametrize("boundary", ["on", "onto", "upon", "into", "through"])
def test_same_transition_binds_solver_and_diagram(boundary: str) -> None:
    text = (
        f"Light is incident from air (n = 1.0003) {boundary} a glass block (n = 1.5) "
        "at 30° to the normal. Find the angle of refraction."
    )
    intent = extract_physics_intent(text)
    assert intent and intent.physics_params == {"n1": 1.0003, "n2": 1.5, "angle": 30}
    values = {"angle": "30°", "index_from": "1.0003", "index": "1.5"}
    block = {"kind": "scene", "scene": "refraction", "values": values}
    assert problem_fences([json.dumps(block)], text, [], True)
    values.update(index_from="1.5", index="1.0003")
    assert not problem_fences([json.dumps(block)], text, [], True)


@pytest.mark.parametrize(
    ("passage", "source", "target"),
    [
        ("air (refractive index equal to 1.0003) into glass (n = 1.5)", "1.0003", "1.5"),
        ("air (n: 1) into glass (n: 2)", "1", "2"),
        ("air (n is 1) into glass (n is 2)", "1", "2"),
        ("air (index of refraction is equal to 1.0003) into glass (n = 1.5)", "1.0003", "1.5"),
    ],
)
def test_explicit_indices_bind_in_order_across_solver_and_scene(
    passage: str, source: str, target: str
) -> None:
    text = f"Light goes from {passage} at 30° to the normal. Find the angle of refraction."
    intent = extract_physics_intent(text)
    assert intent and intent.physics_params == {
        "n1": float(source),
        "n2": float(target),
        "angle": 30,
    }
    values = {"angle": "30°", "index_from": source, "index": target}
    block = {"kind": "scene", "scene": "refraction", "values": values}
    assert problem_fences([json.dumps(block)], text, [], True)
    values.update(index_from=target, index=source)
    assert not problem_fences([json.dumps(block)], text, [], True)


@pytest.mark.parametrize(
    "source", ["air (n1 = 1)", "air of refractive index 1", "a vacuum (n = 1)"]
)
def test_unit_source_does_not_supply_the_unknown_destination(source: str) -> None:
    q = (
        f"Light passes from {source} into glass at an angle of incidence of 45° "
        "and an angle of refraction of 30°. Find the refractive index of the glass."
    )
    reading = extract_physics_intent(q)
    assert reading and reading.physics_op == "refractive_index"
    assert solve_physics(reading).quantities[0].value == pytest.approx(2**0.5)


@pytest.mark.parametrize("transition", ["air into glass (n2 = 1)", "air (n1 = 1.1) into glass"])
def test_unit_source_assumption_does_not_swallow_other_assignments(transition: str) -> None:
    q = (
        f"Light passes from {transition} at an angle of incidence of 45° "
        "and an angle of refraction of 30°. Find the refractive index of the glass."
    )
    reading = extract_physics_intent(q)
    assert not reading or reading.physics_op != "refractive_index"


@pytest.mark.parametrize(
    ("question", "angle"),
    [
        (
            "Light enters glass from air at 40°. The refractive index of glass is 1.5. "
            "Find the angle of refraction.",
            25.37,
        ),
        (
            "Light is incident from air upon a glass slab of refractive index 1.5 at 30° to "
            "the normal. Find the angle of refraction.",
            19.47,
        ),
        (
            "Light travelling from air reaches a block of glass (n = 1.5) at 30° to the "
            "normal. Find the angle of refraction.",
            19.47,
        ),
        (
            "Light from air meets a glass surface of refractive index 1.5 at an angle of "
            "incidence of 30°. Find the angle of refraction.",
            19.47,
        ),
        (
            "A ray travels from air towards water of refractive index 1.33 at 45° to the "
            "normal. What is the angle of refraction?",
            32.12,
        ),
        (
            "Light enters a diamond from air. The angle of incidence is 30° and n = 2.42. "
            "Find the angle of refraction.",
            11.92,
        ),
        (
            "Light goes from air, whose refractive index is 1, into glass of refractive index "
            "1.5 at 30° to the normal. Find the angle of refraction.",
            19.47,
        ),
    ],
)
def test_an_index_further_on_is_never_the_air_s(question: str, angle: float) -> None:
    """Review of #3403: with no word between the two media the destination's index was read as
    the air's own, and the question lost its answer."""
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "snell_refraction_angle"
    assert solve_physics(intent).quantities[0].value == pytest.approx(angle, abs=0.005)


@pytest.mark.parametrize(
    "asked",
    [
        "how far from the centre is the bright fringe n = 3?",
        "find the distance to the bright fringe with n = 3.",
    ],
)
def test_a_fringe_order_is_no_index(asked: str) -> None:
    """Read as an index and dropped, the third fringe was answered with the first's 0.01 m."""
    text = (
        "In a double slit experiment with slit separation 0.1 mm, screen distance 2 m and "
        "wavelength 500 nm, " + asked
    )
    assert extract_physics_intent(text) is None


@pytest.mark.parametrize(
    ("words", "drawn"),
    [
        ("A ray of light strikes a glass block (n = 1.5) at 30° from the normal.", True),
        ("Light makes an angle of 30° from the normal as it hits a glass block (n = 1.5).", True),
        ("Light from water strikes a glass block (n = 1.5) at 30° to the normal.", False),
        ("Light goes from water to glass (n = 1.5) at 30° to the normal.", False),
    ],
)
def test_only_a_medium_the_light_comes_from_stops_the_picture(words: str, drawn: bool) -> None:
    text = words + " Draw the ray on a diagram and find the angle of refraction."
    block = {"kind": "scene", "scene": "refraction", "values": {"angle": "30°", "index": "1.5"}}
    assert bool(problem_fences([json.dumps(block)], text, [], True)) is drawn


@pytest.mark.parametrize("air", ["n1 = 1", "n1 = 1.0003"])
def test_a_stated_air_index_leaves_the_speed_reading_alone(air: str) -> None:
    text = (
        f"Light passes from air ({air}) into glass, where its speed is 200000000 m/s. "
        "Find the refractive index of the glass."
    )
    intent = extract_physics_intent(text)
    assert intent and intent.physics_params == {"v_wave": 2e8}
    assert solve_physics(intent).quantities[0].value == pytest.approx(1.5, abs=0.002)


@pytest.mark.parametrize("item", ["polarizers", "polarizing filters"])
def test_a_count_of_polarizers_is_no_index(item: str) -> None:
    """Three polarizers 30° apart pass 56.25 W/m², never one's 75 W/m²."""
    text = (
        "Using Malus's law, linearly polarized light of intensity 100 W/m² passes through n = 3 "
        f"ideal {item}. The first axis is aligned with the incident polarization, and "
        "successive axes differ by 30 degrees. Find the transmitted intensity."
    )
    assert extract_physics_intent(text) is None


@pytest.mark.parametrize("medium", ["immersed in water (n = 1.33)", "placed in oil (n = 1.6)"])
def test_a_lens_in_a_liquid_never_keeps_its_focal_length_in_air(medium: str) -> None:
    text = (
        "A glass convex lens (n = 1.5) has focal length 20 cm in air. When it is "
        f"{medium}, an object is placed 30 cm from it. Where is the image formed?"
    )
    assert extract_physics_intent(text) is None


@pytest.mark.parametrize(
    ("question", "scene", "values"),
    [
        (
            "A ball is thrown at 20 m/s at 30° above the horizontal. Where is it at t = 1?",
            "projectile",
            {"speed": "20 m/s", "angle": "30°"},
        ),
        (
            "A stone is dropped from a height of 20 m. Given h = 20, find the time to land.",
            "free_fall",
            {"height": "20 m"},
        ),
    ],
)
def test_a_letter_s_whole_value_without_a_unit_keeps_the_scene(
    question: str, scene: str, values: dict[str, str]
) -> None:
    block = {"kind": "scene", "scene": scene, "values": values}
    assert problem_fences([json.dumps(block)], question, [], True)
