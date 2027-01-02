"""Use the same signed pair in the checked answer and on the diagram."""

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.solver import solve_physics


@pytest.mark.parametrize(
    ("pair", "signs"),
    [
        ("Charges of +2 μC and −3 μC", (1, -1)),
        ("Charges of -2 μC and +3 μC", (-1, 1)),
        ("A positive charge of 2 μC and a negative charge of 3 μC", (1, -1)),
        ("Two negative charges of 2 μC and 3 μC", (-1, -1)),
        ("Charges of +2 μC and +3 μC", (1, 1)),
    ],
)
def test_pair_from_stated_measurements(pair: str, signs: tuple[int, int]) -> None:
    q = f"{pair} are separated by 0.30 m in vacuum. Take k = 9 × 10^9 N m²/C². Find the force on each and draw force arrows."
    intent = extract_physics_intent(q)
    assert intent and intent.physics_op == "electric_force"
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "0.60 N"
    result = solve_physics(intent)
    assert result.simulation_specs
    (scene,) = result.simulation_specs
    for body, sign in zip(scene.bodies, signs, strict=True):
        assert body.label and body.label.startswith("+" if sign > 0 else "−")
    left, right, _ = scene.vectors
    assert left.dx == -right.dx
    assert (left.dx > 0) == (signs[0] != signs[1])


@pytest.mark.parametrize("pair", ["Charges of 2 μC", "Charges of +2 μC, +3 μC and -4 μC"])
def test_no_partial_pair(pair: str) -> None:
    intent = extract_physics_intent(
        f"{pair} are 20 cm apart. Find the force on each and draw arrows."
    )
    assert intent is None or intent.physics_op != "electric_force"


def test_zero_charge_does_not_draw_attraction() -> None:
    intent = extract_physics_intent("Two charges of 0 μC and 4 μC are 30 cm apart. Find the force.")
    assert intent
    result = solve_physics(intent)
    assert result.quantities[0].value == 0
    assert not result.simulation_specs


@pytest.mark.parametrize(
    "pair",
    [
        "-2 μC (negative) and +3 μC (positive)",
        "2 μC (negative) and 3 μC (positive)",
        "2 μC negative and 3 μC positive",
    ],
)
def test_charge_signs_belong_to_their_own_measurement(pair: str) -> None:
    question = (
        f"Two point charges of {pair} are separated by 0.30 m. Find the electric potential energy."
    )
    intent = extract_physics_intent(question)
    assert intent and intent.physics_params
    assert intent.physics_params["q1"] < 0 < intent.physics_params["q2"]
    assert solve_physics(intent).quantities[0].value < 0


@pytest.mark.parametrize(
    "material",
    [
        "in a medium of relative permittivity 4",
        "in a dielectric",
        "immersed in oil",
        "with ε_r = 4",
    ],
)
@pytest.mark.parametrize("ask", ["force between them", "electric potential energy"])
def test_non_vacuum_pair_is_not_certified(material: str, ask: str) -> None:
    question = (
        f"Spheres carrying +2 μC and +3 μC are separated by 0.30 m {material}. Find the {ask}."
    )
    assert extract_physics_intent(question) is None


def test_medium_also_excludes_catalog_field() -> None:
    q = "A point charge of 2 μC is immersed in oil. Find the electric field strength at a distance of 0.30 m from it."
    assert extract_physics_intent(q) is None


def test_insulating_bodies_do_not_set_the_medium() -> None:
    q = "Two small insulating spheres with charges +2 μC and +3 μC are separated by 0.30 m in vacuum. Find the electric force."
    intent = extract_physics_intent(q)
    assert intent and intent.physics_op == "electric_force"


def test_named_interaction_wins_over_carried_charges() -> None:
    q = "A 1 kg sphere carrying +2 μC and a 2 kg sphere carrying +3 μC are separated by 0.30 m. Find the gravitational force between them."
    intent = extract_physics_intent(q)
    assert intent and "grav" in (intent.physics_op or "")
    assert solve_physics(intent).quantities[0].value == pytest.approx(1.483e-9, rel=0.002)


@pytest.mark.parametrize(
    "environment", ["in oil", "in water", "within liquid argon", "in an unknown solvent"]
)
def test_unspecified_permittivity_blocks_direct_and_catalog_answers(environment: str) -> None:
    pair = f"Spheres carrying +2 μC and +3 μC are separated by 0.30 m {environment}."
    assert extract_physics_intent(f"{pair} Find the force between them.") is None
    field = (
        f"A point charge of 2 μC is {environment}. Find the electric field strength 0.30 m from it."
    )
    assert extract_physics_intent(field) is None


@pytest.mark.parametrize(
    "transition",
    [
        "They touch",
        "They are brought into contact",
        "Charge is transferred between them",
        "The spheres are connected by a wire",
    ],
)
@pytest.mark.parametrize("ask", ["force between them", "electric potential energy"])
def test_initial_charges_do_not_determine_the_final_pair(transition: str, ask: str) -> None:
    q = f"Two identical small conducting spheres initially carry +2 μC and +6 μC. {transition}. They are then separated by 0.30 m in vacuum. Find the {ask}."
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize(
    "signs", ["One is positive and the other is negative.", "They have opposite signs."]
)
def test_unassigned_polarities_do_not_default_to_two_positive_charges(signs: str) -> None:
    pair = f"Two charges of 2 μC and 3 μC are 0.30 m apart. {signs}"
    for ask in ("electric potential energy", "force on each"):
        assert extract_physics_intent(f"{pair} Find the {ask}.") is None


@pytest.mark.parametrize(
    "ask",
    [
        "Using the permittivity of free space, find the electrostatic force.",
        "Use vacuum permittivity to calculate the force between them in newtons.",
        "Find the net electric force on each charge.",
        "Find the magnitude and direction of the electric force.",
        "Find the magnitude and direction of the net electrostatic force on each.",
    ],
)
def test_electric_force_request_with_modifiers(ask: str) -> None:
    pair = "Two point charges of +2 μC and +3 μC are separated by 0.30 m in vacuum."
    intent = extract_physics_intent(f"{pair} {ask}")
    assert intent and intent.physics_op == "electric_force"
    assert solve_physics(intent).quantities[0].value == pytest.approx(0.60, rel=0.002)


@pytest.mark.parametrize(
    "event", ["It is grounded and then disconnected", "It touches an identical neutral sphere"]
)
def test_a_charge_led_away_gives_no_field(event: str) -> None:
    """Grounded, the sphere's field is 0; the catalog certified the first charge's."""
    q = (
        f"A small conducting sphere initially carries a charge of 2 μC. {event} in vacuum. "
        "Find the electric field strength at a distance of 0.30 m from it."
    )
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize(
    "place", ["in millinewtons.", "in N.", "in the x direction.", "in newtons on each."]
)
@pytest.mark.parametrize(
    "layout", ["in vacuum", "in a horizontal plane in vacuum", "in the x-y plane"]
)
def test_an_output_unit_or_a_layout_is_no_material(place: str, layout: str) -> None:
    q = (
        f"Two point charges of +2 μC and +3 μC are separated by 0.30 m {layout}. "
        f"Find the electric force {place}"
    )
    intent = extract_physics_intent(q)
    assert intent and solve_physics(intent).quantities[0].value == pytest.approx(0.6, rel=0.002)


@pytest.mark.parametrize(
    "q",
    [
        "Three spheres A, B and C lie along a straight line in vacuum. A carries +2 μC; B and C "
        "both carry +3 μC. A and B are separated by 0.30 m, with C midway between them. Find the "
        "net force on A.",
        "Charges of +2 μC and +3 μC are 0.30 m apart. A third equal sphere sits midway. Find the "
        "force on the first.",
    ],
)
def test_a_third_source_is_never_left_out(q: str) -> None:
    assert extract_physics_intent(q) is None


@pytest.mark.parametrize(
    "pair",
    [
        "Two 2 μC point charges",
        "Two charges of equal magnitude 2 μC each",
        "Two charges each with a magnitude of 2 μC",
        "Two charges, each having a charge of 2 μC,",
    ],
)
def test_one_amount_said_of_both_is_two_charges(pair: str) -> None:
    q = f"{pair} are 0.30 m apart. Find the electrostatic force between them."
    intent = extract_physics_intent(q)
    assert intent and solve_physics(intent).quantities[0].value == pytest.approx(0.4, rel=0.002)


@pytest.mark.parametrize(
    ("question", "newtons"),
    [
        (
            "Two point charges of +2 μC and +3 μC are separated by 0.30 m in vacuum."
            " Both have positive charge. Find the electric force.",
            0.5992,
        ),
        (
            "Two identical point charges, each with charge q (2 μC), are separated by 0.30 m"
            " in vacuum. Find the electrostatic force.",
            0.3994,
        ),
    ],
)
def test_words_about_the_pair_add_no_third_charge(question: str, newtons: float) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "electric_force"
    assert solve_physics(intent).quantities[0].value == pytest.approx(newtons, rel=1e-3)


@pytest.mark.parametrize(("place", "answered"), [("vacuum", True), ("oil", False)])
def test_an_answer_s_unit_is_no_medium(place: str, answered: bool) -> None:
    """ "In N/C" read lowercase was a substance named n."""
    intent = extract_physics_intent(
        f"A point charge of 2 μC is 0.30 m from P in {place}. Find the field strength in N/C."
    )
    assert (intent is not None) is answered


_BODIES = "A sphere carrying +2 μC and a sphere carrying +3 μC are separated by 0.30 m in vacuum."


@pytest.mark.parametrize(
    "question",
    [
        f"{_BODIES} Both spheres are then completely discharged. Find the force between them.",
        f"{_BODIES} A charge +q is placed midway between them. Find the net force on the first"
        " sphere.",
        "Positive and negative charges of 2 μC and 3 μC, respectively, are 0.30 m apart in"
        " vacuum. Find the electric potential energy.",
    ],
)
def test_a_pair_that_is_not_the_two_stated_charges_declines(question: str) -> None:
    """The last one is -0.18 J, never 0.18 J."""
    assert extract_physics_intent(_BODIES + " Find the electric force between them.")
    assert extract_physics_intent(question) is None


_PAIR = "Two point charges of +2 μC and +3 μC are separated by 0.30 m. Find the electric force. "
_SPHERES = "Two 1 kg spheres carrying 2 μC and 3 μC are 0.3 m apart. "


# Instructions, a sign convention and the constant itself say nothing about the medium, the
# charges or the interaction (review of #3439).
@pytest.mark.parametrize(
    "question",
    [
        _PAIR + "Give your answer in standard form.",
        _PAIR + "Explain it in detail.",
        _PAIR + "Explain in simple terms.",
        _PAIR + "I am in grade 11.",
        _PAIR + "Use permittivity ε0 = 8.85e-12 F/m.",
        _PAIR + "The spheres are not in contact.",
        _PAIR + "What energy is transferred when they are released?",
        "Two point charges of 2 μC and 3 μC are 0.30 m apart in empty space. Find the electric force.",
        "Two medium-sized spheres of 2 μC and 3 μC are 0.3 m apart. Find the electric force.",
        "Two point charges of 2 μC and -3 μC are 0.30 m apart. Find the resultant force.",
        "Two point charges of 2 μC and -3 μC are 0.30 m apart. Find the total force on each.",
        "Two point charges of 2 μC and 3 μC are 0.3 m apart. Find the force between them. "
        "Take attraction as negative.",
        "Two point charges of 2 μC and 3 μC are 0.3 m apart on a rod. Find the electric force.",
    ],
)
def test_words_beside_the_pair_keep_its_force(question: str) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "electric_force", question
    (force,) = solve_physics(intent).quantities
    assert force.value == pytest.approx(0.599, abs=0.001)


@pytest.mark.parametrize(
    "question",
    [
        _SPHERES + "Find the force of gravitational attraction between them.",
        _SPHERES + "Find the force due to gravity between them.",
        _SPHERES + "Find the force the table exerts on one.",
        _SPHERES + "The force is balanced. Find the tension in the string.",
        "A parallel-plate capacitor has plates 2 mm apart. One plate holds 3 μC and the other "
        "-3 μC. Find the force between the plates.",
        "Two charged rods carry 2 μC and 3 μC and are 0.3 m apart. Find the force between them.",
        "Two point charges of 2 μC and 3 μC are 0.3 m apart in benzene. Find the electric force.",
        "Two point charges of 2 μC and 3 μC, 0.3 m apart, are placed in octadecane. "
        "Find the electric force.",
        _PAIR + "Use permittivity ε = 2e-11 F/m.",
    ],
)
def test_another_force_body_or_medium_is_no_point_pair(question: str) -> None:
    intent = extract_physics_intent(question)
    assert intent is None or intent.physics_op != "electric_force", question


def test_a_region_of_space_is_no_medium() -> None:
    intent = extract_physics_intent(
        "The electric field in a region of space is 5000 N/C. Find the energy density."
    )
    assert intent is not None and intent.physics_op == "electric_energy_density"
