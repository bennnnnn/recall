"""A diameter specifies twice the lever arm for just the part it names."""

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.services.law_binding.labels import value_label


@pytest.mark.parametrize("wheel", ["radius 20 cm", "diameter 0.40 m"])
@pytest.mark.parametrize("axle", ["radius 50 mm", "diameter 10 cm"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(
    ("ask", "expected"),
    [
        ("Find its mechanical advantage.", "4"),
        ("What effort lifts a load of 800 N?", "200 N"),
        ("Its efficiency is 80%. What effort lifts a load of 800 N?", "250 N"),
        ("An effort of 250 N raises a load of 800 N. What is its efficiency?", "80 %"),
    ],
)
def test_wheel_laws(wheel: str, axle: str, reverse: bool, ask: str, expected: str) -> None:
    parts = [f"a wheel of {wheel}", f"an axle of {axle}"]
    if reverse:
        parts.reverse()
    question = f"A wheel and axle has {parts[0]} and {parts[1]}. {ask}"
    intent = extract_physics_intent(question)
    assert intent and intent.physics_params
    for part, measurement in (("wheel", wheel), ("axle", axle)):
        assert f"{part}_{measurement.split()[0]}" in intent.physics_params
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == expected


@pytest.mark.parametrize(
    "given",
    [
        "a wheel of diameter 40 cm and a wheel of radius 5 cm",
        "an axle of diameter 10 cm and an axle of radius 5 cm",
        "a wheel of diameter 40 cm and an axle of radius 5 cm and a wheel of radius 10 cm",
        "a diameter of 40 cm and another diameter of 5 cm",
    ],
)
def test_decline_ambiguous_arms(given: str) -> None:
    assert (
        extract_physics_intent(f"A wheel and axle has {given}. What effort lifts a load of 800 N?")
        is None
    )


@pytest.mark.parametrize("given", ["wheel radius of 20 cm", "wheel diameter of 40 cm"])
def test_reverse_machine_keeps_the_missing_radius(given: str) -> None:
    setup = f"A wheel and axle has a {given}. An effort of 200 N lifts a load of 800 N. "
    intent = extract_physics_intent(setup + "Find the axle radius.")
    assert intent
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "5 cm"
    assert extract_physics_intent(setup + "Find the axle diameter in cm.") is None
    assert extract_physics_intent(setup + "Find the wheel radius.") is None


@pytest.mark.parametrize(
    ("wheel", "axle"), [("diameter", "radius"), ("radius", "diameter"), ("diameter", "diameter")]
)
def test_measure_before_owner(wheel: str, axle: str) -> None:
    a = 40 if wheel == "diameter" else 20
    b = 10 if axle == "diameter" else 5
    intent = extract_physics_intent(
        f"A wheel and axle: the {wheel} of the wheel is {a} cm and the {axle} of the axle is {b} cm. "
        "What effort lifts a load of 800 N?"
    )
    assert intent
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "200 N"


def test_context_is_not_a_second_requested_owner() -> None:
    intent = extract_physics_intent(
        "A wheel and axle has a mechanical advantage of 4. The wheel radius is 20 cm. "
        "What is the radius of the axle in this wheel and axle?"
    )
    assert intent
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "5 cm"


@pytest.mark.parametrize("owner", ["its", "the larger", "the machine's outer", "a small front"])
@pytest.mark.parametrize("part", ["wheel", "axle"])
def test_diameter_label_survives_owner_phrase(owner: str, part: str) -> None:
    wheel = (
        f"diameter of {owner} wheel is 40 cm" if part == "wheel" else "radius of the wheel is 20 cm"
    )
    axle = f"diameter of {owner} axle is 10 cm" if part == "axle" else "radius of the axle is 5 cm"
    question = f"A wheel and axle: the {wheel} and the {axle}. What effort lifts a load of 800 N?"
    intent = extract_physics_intent(question)
    assert intent and intent.physics_params and f"{part}_diameter" in intent.physics_params
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "200 N"


@pytest.mark.parametrize(
    ("given", "expected"), [("wheel radius", "5 cm"), ("axle radius", "80 cm")]
)
def test_given_identifies_the_missing_owner(given: str, expected: str) -> None:
    q = f"A wheel and axle has a mechanical advantage of 4. The {given} is 20 cm. Find the missing radius."
    intent = extract_physics_intent(q)
    assert intent
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == expected
    assert extract_physics_intent(q.replace(given, "radius")) is None


@pytest.mark.parametrize(
    "wheel", ["40 cm diameter wheel", "0.20 m radius wheel", "wheel of radius 20 cm"]
)
@pytest.mark.parametrize(
    "axle", ["100 mm diameter axle", "5 cm radius axle", "axle of diameter 10 cm"]
)
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("link", ["and", "with"])
def test_each_measurement_belongs_to_its_local_part(
    wheel: str, axle: str, reverse: bool, link: str
) -> None:
    parts = [f"a {wheel}", f"a {axle}"]
    if reverse:
        parts.reverse()
    q = f"A wheel and axle has {parts[0]} {link} {parts[1]}. What effort lifts a load of 800 N?"
    intent = extract_physics_intent(q)
    assert intent
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "200 N"


@pytest.mark.parametrize(
    "arms",
    [
        "a 40 cm wheel diameter and a 5 cm axle radius",
        "a 40 cm wheel diameter and a 10 cm axle diameter",
        "a wheel of radius 20 cm mounted on an axle of radius 5 cm",
        "a wheel of diameter 40 cm fixed on an axle of radius 5 cm",
    ],
)
def test_an_arm_named_after_its_size(arms: str) -> None:
    intent = extract_physics_intent(
        f"A wheel and axle has {arms}. What effort lifts a load of 800 N?"
    )
    assert intent
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "200 N"


@pytest.mark.parametrize(
    "after", [" pipe of diameter 2 cm", " wire diameter 2 mm", " rod, diameter 2 cm"]
)
def test_the_next_values_diameter_is_not_this_ones(after: str) -> None:
    assert value_label("a ", after) is None


@pytest.mark.parametrize("joined", ["rotating about", "turning around", "mounted on"])
def test_a_wheel_about_its_axle_keeps_both_radii(joined: str) -> None:
    from app.core.config import get_settings
    from app.modules.physics.prompt import solve_physics_request

    _, block = solve_physics_request(
        f"A wheel and axle has a wheel of radius 20 cm {joined} an axle of radius 5 cm. "
        "What effort lifts a load of 800 N?",
        get_settings(),
        True,
    )
    assert block is not None and block.canonical_answer == "200 N"
