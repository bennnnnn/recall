"""A law reads the parts the question gives it, not every value written in its unit.

Reviews 2026-11-07: once prefixed values were read, a voltmeter's 20 MΩ was summed into a
loop as a series resistor (3e-7 A for 2 mA), a steady 500 mA and "increases by 3 A" were
read as a current going from one to the other (50 V for 60 V), and "Ignoring the Earth's
50 µT field" took that field for the one asked about. The same questions in unprefixed
units were already wrong; each reader now takes only what the words give it, and reads
a change, a meter and a set-aside quantity the ways English states them.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.extractors.circuit_patterns import resistor_values
from app.modules.physics.extractors.stated_change import stated_change
from app.modules.physics.extractors.stated_values import positioned_values
from app.modules.physics.extractors.unit_patterns import AMP_PATTERN
from app.modules.physics.givens import PHYSICS_UNITS, scan_givens
from app.modules.physics.set_aside import set_aside, uses_set_aside_part

_SETTINGS = Settings(math_tools_enabled=True)


def _answer(text: str) -> str | None:
    intent = extract_physics_intent(text)
    if intent is None:
        return None
    block = build_verified_physics_block(intent, _SETTINGS)
    return None if block is None else block.canonical_answer


@pytest.mark.parametrize(
    "text",
    [
        "A voltmeter of resistance 20 MΩ measures the voltage across a 2 kΩ resistor.",
        "A 10 MΩ voltmeter is connected across a 2 kΩ resistor and a 3 kΩ resistor.",
        "An ammeter of resistance 2 Ω is connected in parallel with a 6 Ω resistor.",
    ],
)
def test_a_meter_across_a_part_is_no_resistor_of_the_path(text: str) -> None:
    assert resistor_values(text) == []


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("A 2 kΩ resistor and a 3 kΩ resistor are connected in series.", [2000.0, 3000.0]),
        # A meter named with no resistance of its own leaves the resistors as they are.
        ("The voltmeter reads 4 V across a 2 Ω resistor and a 4 Ω resistor.", [2.0, 4.0]),
        ("Resistors of 2 Ω and 3.5 Ω with an internal resistance of 500 mΩ.", [2.0, 3.5, 0.5]),
        # An ammeter or a galvanometer in series is part of the path.
        (
            "A 12 V battery is in series with a 5 Ω resistor and an ammeter of resistance 1 Ω.",
            [5.0, 1.0],
        ),
        (
            "A galvanometer of resistance 50 Ω is in series with a 950 Ω resistor across 1 V.",
            [50.0, 950.0],
        ),
    ],
)
def test_resistors_of_the_path_are_read(text: str, values: list[float]) -> None:
    assert resistor_values(text) == pytest.approx(values)


@pytest.mark.parametrize(
    "text",
    [
        "In a loop, a 6 V cell drives current through a 1 kΩ resistor and a 2 kΩ resistor. "
        "A voltmeter of resistance 20 MΩ measures the voltage across the 2 kΩ resistor. "
        "What is the current in the loop?",
        "In a loop, a 9 V battery drives current through a 10 Ω resistor and a 20 Ω resistor. "
        "A voltmeter of resistance 10 kΩ is connected in parallel with the 20 Ω resistor. "
        "What is the current in the loop?",
        "In a loop, a 12 V battery is connected to resistors of 100 Ω and 200 Ω. A 300 Ω "
        "resistor is in parallel with the 200 Ω one. What is the current in the loop?",
        # A part bridging or across another is in parallel with it.
        "In a loop, a 9 V battery drives a 3 Ω resistor and a 6 Ω resistor. The 6 Ω resistor "
        "is bridged by a 12 Ω resistor. What is the current from the battery?",
        "In a loop, a 12 V battery drives a 2 Ω resistor and a 4 Ω resistor. A 3 Ω resistor is "
        "connected across a 4 Ω resistor. What is the current from the battery?",
        "In a loop, a 12 V battery drives a 2 Ω resistor, a 4 Ω resistor and a 6 Ω resistor, "
        "the last two side by side between the same pair of points. What is the current?",
    ],
)
def test_the_loop_rule_reads_only_one_series_path(text: str) -> None:
    assert _answer(text) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (
            "In a loop, a 12 V battery with an internal resistance of 500 mΩ is connected to "
            "resistors of 2 Ω and 3.5 Ω. What is the current in the loop?",
            "2 A",
        ),
        (
            "In a loop, a 12 V battery is connected to resistors of 2 kΩ and 4 kΩ. "
            "What is the current in the loop?",
            "0.00200 A",
        ),
        # A measured branch current puts no part on a branch.
        (
            "In a loop, a 9 V battery drives a 3 Ω resistor and a 6 Ω resistor, and the branch "
            "current is measured. What is the current?",
            "1 A",
        ),
        (
            "A 12 V battery is connected in series with a 5 Ω resistor and an ammeter of "
            "resistance 1 Ω. What is the current?",
            "2 A",
        ),
        (
            "A galvanometer of resistance 50 Ω is connected in series with a 950 Ω resistor "
            "across 1 V. What current flows?",
            "0.00100 A",
        ),
        (
            "In a loop, a 12 V battery drives a 2 Ω resistor and a 4 Ω resistor, and the ammeter "
            "in the branch reads the current. What is the current?",
            "2 A",
        ),
    ],
)
def test_a_series_path_still_answers(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    ("text", "change"),
    [
        ("A steady current of 500 mA then increases by 3 A in 0.1 s.", 3.0),
        ("A current change of 2 A in 10 ms.", 2.0),
        ("Its current changes from 20 mA to 50 mA in 0.01 s.", 0.03),
        ("Its current goes from 1 A up to 4 A in 0.1 s.", 3.0),
        ("Its current falls from 4 A down to 1 A in 0.1 s.", 3.0),
        ("Its current changes between 1 A and 4 A in 0.1 s.", 3.0),
        ("Its current rises to 4 A from 1 A in 0.1 s.", 3.0),
        ("A current that rises from 2A to 5A in 30 ms.", 3.0),
        ("Its current rises from 1 A → 4 A in 0.1 s.", 3.0),
        ("Its current goes 1 A → 4 A in 0.1 s.", 3.0),
        ("The current is 1 A initially and 4 A 0.1 s later.", 3.0),
        ("The current of 1 A in a 2 H inductor moves up to 4 A in 0.1 s.", 3.0),
        ("Its current increases from 1 A, going to 4 A in 0.1 s.", 3.0),
        # The next sentence may name the same thing changing; another thing is no end.
        ("It carries 1 A. Its current is raised to 4 A in 0.1 s.", 3.0),
        ("The current is 3 A. A second coil's current rises to 5 A in 0.1 s.", None),
        # The second end closes the change: a fuse's or a load's rating is no end.
        ("A current of 2 A goes through it to a 5 A fuse. It is switched off in 0.1 s.", None),
        ("It carries 1 A from a supply to a 4 A load.", None),
        ("Its current rises from 1 A to its rated 4 A in 0.1 s.", 3.0),
        ("The current is 4 A. It falls to 1 A in 0.1 s.", 3.0),
        ("It carries 2 A, which goes through a fuse rated to 5 A.", None),
        ("It carries 1 A at first, and a second coil carries 4 A after 0.1 s.", None),
        ("It carries 1 A. The current elsewhere in the circuit rises to 4 A in 0.1 s.", None),
        # Two currents no words make one change's ends are two currents.
        ("It carries 500 mA, and another coil carries 3 A.", None),
        ("It is limited by a 2 A fuse and rises from 0 to 1.5 A in 0.1 s.", None),
        ("A 4 A current flows and is connected to a 5 A supply.", None),
    ],
)
def test_a_change_is_read_the_ways_it_is_said(text: str, change: float | None) -> None:
    found = stated_change(text, positioned_values(text, AMP_PATTERN))
    assert found == (None if change is None else pytest.approx(change))


@pytest.mark.parametrize(
    "text",
    [
        "A 2 H inductor's current goes from 1 A up to 4 A in 0.1 s. What is the induced emf?",
        "A 2 H inductor's current falls from 4 A down to 1 A in 0.1 s. What is the induced emf?",
        "A 2 H inductor's current changes between 1 A and 4 A in 0.1 s. What is the induced emf?",
        "A 2 H inductor's current rises to 4 A from 1 A in 0.1 s. What is the induced emf?",
    ],
)
def test_an_inductor_reads_a_change_however_it_is_said(text: str) -> None:
    assert _answer(text) == "60 V"


def test_a_steady_current_beside_a_change_declines() -> None:
    text = (
        "A 2 H inductor carries a steady current of 500 mA. The current then increases by "
        "3 A in 0.1 s. What is the induced emf?"
    )
    assert _answer(text) is None


@pytest.mark.parametrize(
    "middle",
    [
        "sees the field fall from 0.7 T down to 0.2 T in 0.1 s",
        "is in a field that is 0.2 T at first and 0.7 T after 0.1 s",
        "is moved from a 0.7 T field into a 0.2 T field in 0.1 s",
        "in a 0.2 T field has the field raised to 0.7 T in 0.1 s",
        "in a 0.7 T field goes to a region of 0.2 T in 0.1 s",
        "is carried from a 0.2 T region to a 0.7 T region in 0.1 s",
    ],
)
def test_faraday_reads_a_change_of_field_however_it_is_said(middle: str) -> None:
    text = f"A coil of 200 turns and area 0.01 m^2 {middle}. What is the induced emf?"
    assert _answer(text) == "10 V"


def test_two_fields_not_one_change_are_no_change_in_flux() -> None:
    text = (
        "A coil of 100 turns and area 0.02 m^2 sits in a 0.5 T field next to a 50 mT field. "
        "What is the induced emf if the flux changes in 0.1 s?"
    )
    assert _answer(text) is None


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        (
            "Ignoring the Earth's 50 µT field, a 30 cm wire carrying 2 A sits in a 0.2 T field.",
            [30.0, 2.0, 0.2],
        ),
        (
            "A 30 cm wire carrying 2 A sits in a 0.2 T field. Ignore the Earth's 50 µT field.",
            [30.0, 2.0, 0.2],
        ),
        ("A 12 V battery drives a 3 Ω resistor. Ignore its 5 Ω internal resistance.", [12.0, 3.0]),
        # The thing set aside is named before the number, or the phrase never closes: the
        # number belongs to the rest of the sentence.
        (
            "Neglecting the wires 6 Ω and 3 Ω resistors are in parallel across 12 V.",
            [6.0, 3.0, 12.0],
        ),
        ("Ignoring internal resistance a 6 Ω and a 3 Ω resistor are in parallel.", [6.0, 3.0]),
        ("Ignoring friction forces of 3 N and 4 N act at right angles on a box.", [3.0, 4.0]),
        ("Ignoring losses a 2 kW kettle runs for 3 min.", [2.0, 3.0]),
        ("Ignore the 6 Ω and 3 Ω resistors are in parallel across 12 V.", [6.0, 3.0, 12.0]),
        # A possessive after the number makes it the owner's, never set aside.
        ("Ignoring the 6 Ω resistor's heating, a 12 V battery drives it.", [6.0, 12.0]),
        ("Ignoring the 1200 kg car's rolling resistance, it accelerates at 2 m/s².", [1200.0, 2.0]),
        # An owner with a value of its own keeps it; what it owns is set aside.
        (
            "Ignoring the 12 V battery's 0.5 Ω internal resistance, it drives a 4 Ω resistor.",
            [12.0, 4.0],
        ),
        # A comma then a value of the same kind continues a list, which sets nothing aside.
        ("Ignoring the 2 Ω, 3 Ω and 5 Ω resistors' tolerances, their total?", [2.0, 3.0, 5.0]),
        ("Ignoring the 440 Hz, 444 Hz forks' damping, what beat frequency?", [440.0, 444.0]),
        ("Ignoring the 4 Ω, a 12 V battery drives a 6 Ω resistor.", [12.0, 6.0]),
        # After "a" a new clause starts, so the comma closes: the trailer's 500 kg is set aside.
        ("Ignoring the trailer's 500 kg, a 1000 kg car accelerates at 2 m/s².", [1000.0, 2.0]),
    ],
)
def test_a_quantity_set_aside_is_no_given(text: str, kept: list[float]) -> None:
    assert [given.value for given in scan_givens(text)] == kept


def test_set_aside_names_only_its_own_closed_phrase() -> None:
    text = "Ignoring the Earth's 50 µT field, a wire"
    start = text.index("50")
    assert set_aside(text, start, start + 2, PHYSICS_UNITS)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (
            "Ignoring the Earth's 50 µT field, a 30 cm wire carrying 2 A sits in a 0.2 T field. "
            "What force acts on it?",
            "0.12 N",
        ),
        (
            "Neglect friction two forces 30 N and 40 N act at right angles on a box. What is "
            "the resultant force?",
            "50 N at 53.13°",
        ),
        (
            "Ignoring the battery 2 Ω and 3 Ω resistors are in series. What is the total "
            "resistance?",
            "5 Ω",
        ),
    ],
)
def test_set_aside_answers_with_what_is_left(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    "ask",
    [
        "Ignoring friction, find the acceleration. Then find the acceleration with friction "
        "included.",
        "Ignore friction and find the acceleration, then find the acceleration with friction.",
        "Ignore friction and find its acceleration. Then find it taking friction into account.",
        "Ignore friction and find the acceleration. Compare it with the frictional case.",
        "Ignoring friction, find the acceleration. Then include it and repeat.",
        "Ignoring friction, find the acceleration. Then do not ignore friction and repeat.",
        "Find its acceleration. Then, ignoring friction, find its acceleration again.",
        "Find its acceleration, then, ignoring friction, find its acceleration again.",
        "Ignore friction and find its acceleration. What is its acceleration if μ = 0.3?",
        "Ignore friction and find its acceleration. Now the coefficient acts; find the new one.",
        "Ignore friction. What is its acceleration? What is it if friction acts?",
        # Not an instruction that opens a clause: too uncertain to zero the coefficient.
        "Please ignore friction. What is its acceleration?",
    ],
)
def test_a_coefficient_is_not_zeroed_unless_the_whole_question_drops_it(ask: str) -> None:
    assert _answer(f"A 10 kg box is pulled by a 50 N force on a floor with μ = 0.3. {ask}") is None


def test_an_exclusion_after_the_question_covers_it() -> None:
    text = (
        "A 10 kg box is pulled by a 50 N force on a floor with μ = 0.3. What is its acceleration?"
    )
    assert _answer(f"{text} Ignore friction.") == "5 m/s²"


def test_an_ambiguous_slope_still_declines() -> None:
    assert (
        _answer(
            "A 5 kg block slides down a 30° slope. The coefficient of friction is 0.2, but neglect "
            "friction. What is the acceleration?"
        )
        is None
    )


@pytest.mark.parametrize(
    "instruction",
    ["Ignore friction.", "Neglect air resistance and friction.", "Disregard friction and drag."],
)
@pytest.mark.parametrize("mu", ["0.1", "0.3", "0.8"])
def test_excluded_coefficient_cannot_change_acceleration(instruction: str, mu: str) -> None:
    question = (
        f"A 10 kg crate is pulled by a 50 N force on a floor with μ = {mu}. "
        f"{instruction} What is its acceleration?"
    )
    assert _answer(question) == "5 m/s²"


@pytest.mark.parametrize(
    ("text", "used"),
    [
        ("Ignore friction.", True),
        ("Neglecting air resistance and friction, a block is pushed.", True),
        ("The friction coefficient is 0.3.", False),
        # Placed, timed or negated, the part is not set aside whole.
        ("Ignore friction at the axle. A crate on a floor with μ = 0.3.", False),
        ("Ignore drag for the first second.", False),
        ("Without ignoring friction (μ = 0.3), a crate is pulled.", False),
        ("Never neglect friction. A crate with μ = 0.3.", False),
        ("A crate with μ = 0.3. Neglect friction and find its acceleration.", True),
        ("Neglecting frictional forces, what is its acceleration?", True),
    ],
)
def test_a_part_set_aside_names_its_inputs(text: str, used: bool) -> None:
    assert uses_set_aside_part({"mu": 0.3, "drag_k": 0.5}, text) is used


def test_a_part_taken_as_none_is_the_setting_aside_itself() -> None:
    # Live chat, 2026-12-09: "neglect friction" was refused for its own μ of 0.
    assert uses_set_aside_part({"mu": 0.0}, "Neglect friction. Find its acceleration.") is False
    assert uses_set_aside_part({"mu": 0.2}, "Neglect friction. Find its acceleration.") is True


@pytest.mark.parametrize(
    ("text", "none"),
    [
        ("a 5 kg box sits on a 30 degree ramp with no friction. whats its acceleration", True),
        ("a box on a smooth 30 degree ramp. find its acceleration", True),
        ("a block slides down a 25 degree incline, neglect friction. find it", True),
        ("A crate is pushed along a smooth, horizontal surface.", True),
        ("A block on an inclined plane; the plane is smooth.", True),
        # Review of #2971: friction stated elsewhere, a smoothness of no surface, a banked
        # curve's ask.
        ("A crate on a 30 degree ramp. The ramp is rough but the floor below it is smooth.", False),
        ("A crate slides down a 30 degree ramp that isn't smooth.", False),
        ("A crate slides down a 30 degree ramp that is not very smooth.", False),
        ("A crate slides down a 30 degree ramp; the motion is smooth.", False),
        ("A road is banked at 20 degrees so that cars need no friction.", False),
        ("A road that requires no friction at 20 degrees.", False),
        ("A curve banked at 15 degrees: find the speed at which no friction is needed.", False),
        ("Find the speed so that no friction is necessary on the curve.", False),
        # Review 2 of #2971: placed on another part; "rough" never outweighs "frictionless";
        # a "30°" between "smooth" and its surface.
        ("A 5 kg block slides down a 30 degree incline. Ignore friction at the pulley.", False),
        ("A cart rolls down a 30 degree ramp. Ignore friction in the wheels.", False),
        ("A cart rolls down a 30 degree ramp with no friction from the air.", False),
        ("A block on a 30 degree ramp with no friction on the ramp.", True),
        ("A block slides down a frictionless incline and then across a rough floor.", True),
        ("A block on a frictionless 30 degree incline. Give a rough estimate.", True),
        ("A box slides down a smooth 30\u00b0 ramp.", True),
    ],
)
def test_no_friction_is_said_of_a_surface(text: str, none: bool) -> None:
    from app.modules.physics.extractors.cues import says_no_friction

    assert says_no_friction(text) is none


def test_a_banked_curve_taken_at_its_speed_draws_no_friction() -> None:
    from app.modules.physics.extractors.cues import no_friction_acts

    banked = "A curve banked at 15 degrees: find the speed at which no friction is needed."
    assert no_friction_acts(banked)
    assert not no_friction_acts("A 3 kg block on a 30 degree incline that is not smooth.")


def test_neglected_friction_is_still_named_set_aside() -> None:
    # Review of #2971: a coefficient stated, then "neglect friction", is no unused given.
    from app.modules.physics.accounting import competing_given_of
    from app.modules.physics.schemas import PhysicsIntent

    intent = PhysicsIntent(
        kind="force",
        physics_op="net_force",
        physics_params={"m": 10.0, "F": 60.0},
        physics_units={"m": "kg", "F": "N"},
        operation="solve",
    )
    text = (
        "A 10 kg box is pushed with a force of 60 N. The coefficient of friction is 0.2, but "
        "neglect friction. Find its acceleration."
    )
    assert competing_given_of([intent], text) is None


def test_a_smooth_surface_beside_a_stated_coefficient_is_refused() -> None:
    # Review 2 of #2971: which surface the 0.2 is for is open; it was dropped for μ = 0.
    from app.modules.physics.extractors.friction import extract_friction_intent

    text = (
        "A block moves along a smooth table and then slides down a 30 degree incline where the "
        "coefficient of kinetic friction is 0.2. Find its acceleration on the incline."
    )
    intent = extract_friction_intent(text)
    assert intent is None or (intent.physics_params or {}).get("mu") == 0.2


def test_a_frictionless_incline_beside_a_rough_floor_draws_no_friction() -> None:
    from app.modules.physics.force_pictures import force_picture

    text = (
        "A 5 kg block slides down a 30 degree frictionless incline and then onto a rough "
        "floor. Draw the forces on the block on the incline."
    )
    picture = force_picture(text)
    assert picture is None or "friction" not in str(picture).lower()


@pytest.mark.parametrize("fuse", ["a 5 A fuse", "a fuse rated to 5000 mA", "a fuse rated at 5 A"])
def test_opening_the_circuit_uses_the_operating_current(fuse: str) -> None:
    from app.modules.physics.extract import extract_physics_intent
    from app.modules.physics.solver import solve_physics

    question = f"A 2 H inductor carries 2 A through {fuse}. The current is switched off in 0.1 s. What emf is induced?"
    intent = extract_physics_intent(question)
    assert intent is not None
    assert solve_physics(intent).quantities[0].value == pytest.approx(40)
