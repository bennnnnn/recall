"""Draw the forces on a body: its free-body diagram even with no number to solve."""

from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.modules.physics.extract import needs_physics
from app.modules.physics.fence import validate_physics_fences
from app.modules.physics.force_drawn import force_picture_block
from app.modules.physics.force_pictures import force_picture
from app.modules.physics.prompt import solve_physics_request
from app.tests.behavior.harness import is_picture_only


def _labels(text: str) -> set[str]:
    picture = force_picture(text)
    assert picture is not None, text
    spec = picture.spec
    return {*(spec.arrow_labels or {}).values(), *(v.label for v in spec.vectors if v.label)}


@pytest.mark.parametrize(
    "text, kind, labels",
    [
        (
            "Draw the forces on a box sliding down a 30 degree incline with friction",
            "incline",
            {"mg", "N", "f"},
        ),
        ("Draw a free-body diagram of a block on a frictionless ramp", "incline", {"mg", "N"}),
        ("Draw a free-body diagram of a block at rest on an incline", "incline", {"mg", "N", "f"}),
        ("show the forces acting on a hanging mass", "free_body", {"T", "mg"}),
        ("draw the forces on a lamp suspended from the ceiling", "free_body", {"T", "mg"}),
        ("What forces act on a book resting on a table?", "free_body", {"mg", "N"}),
        (
            # A real table rubs: friction is drawn unless it is smooth.
            "draw the forces on a block on a table pulled by a rope at 30 degrees",
            "free_body",
            {"mg", "N", "T", "f"},
        ),
        (
            "draw a free-body diagram of a crate pushed across a rough floor",
            "free_body",
            {"mg", "N", "F", "f"},
        ),
        ("sketch the forces on a ball falling with air resistance", "free_body", {"mg", "drag"}),
        ("FBD of a stone thrown up in the air", "free_body", {"mg"}),
    ],
)
def test_force_picture_draws_the_situation_with_symbol_labels(
    text: str, kind: str, labels: set[str]
) -> None:
    picture = force_picture(text)
    assert picture is not None
    assert picture.spec.type == kind
    assert _labels(text) == labels
    # Symbols only: no number is invented for a force.
    assert not any(char.isdigit() for label in labels for char in label)


def test_force_picture_keeps_a_given_angle_and_names_a_missing_one() -> None:
    given = force_picture("draw the forces on a box on a 30° incline")
    missing = force_picture("draw the forces on a box on an incline")
    assert given is not None and missing is not None
    assert [angle.label for angle in given.spec.angles] == ["30°"]
    assert [angle.label for angle in missing.spec.angles] == ["θ"]
    assert "θ slope" in missing.shows


@pytest.mark.parametrize(
    "text",
    [
        "draw the forces of the market",
        "the forces of nature are amazing",
        "show me the incline at Lalibela",
        "what forces shaped the French revolution?",
        "draw a box",
        "what is the slope of y = 2x + 3?",
        # Rigs this draws no picture of: a loop of track, a pulley on a slope, one mass
        # on a pulley rope, a curve on ice.
        "draw the forces on a roller coaster cart at the top of a loop",
        "draw the forces on a block on an incline connected over a pulley to a hanging mass",
        "draw the forces on a mass hanging from a pulley",
        "draw the forces on a car on an icy curve",
        "draw the forces of the learning curve",
        "what forces shape the curve of supply and demand?",
        "how do I fix a squeaky pulley on my garage door?",
    ],
)
def test_force_picture_leaves_other_requests_alone(text: str) -> None:
    assert force_picture(text) is None


def test_a_digit_free_free_body_request_is_physics() -> None:
    assert needs_physics("show the forces acting on a hanging mass")
    assert not needs_physics("draw the forces of the market")


def test_a_force_picture_turn_carries_the_scene_and_no_result() -> None:
    text = "Draw the forces on a box sliding down a 30 degree incline with friction"
    outcome, block = solve_physics_request(text, get_settings(), None)
    assert outcome == "picture"
    assert block is not None and is_picture_only(block)
    assert block.canonical_fence is not None and block.canonical_fence["type"] == "incline"
    assert not block.allow_direct
    # The prompt says what the picture shows, so the prose can name each force.
    picture = force_picture(text)
    assert picture is not None and picture.shows in block.text


def test_a_solved_turn_is_not_picture_only() -> None:
    text = "A 5 kg box slides down a 30° incline with μ = 0.2. Find its acceleration."
    outcome, block = solve_physics_request(text, get_settings(), None)
    assert outcome == "verified"
    assert not is_picture_only(block)


def test_the_picture_replaces_a_sketch_in_characters() -> None:
    block = force_picture_block("show the forces acting on a hanging mass")
    assert block is not None
    reply = (
        "Two forces act on the mass.\n\n"
        "```text\n   ↑ T\n   │\n ┌───┐\n │ m │\n └───┘\n   │\n   ▼ mg\n```\n\n"
        "The tension $T$ balances the weight $mg$.\n\n"
        "```python\nT = m * g\n```"
    )
    out = validate_physics_fences(reply, verified=block)
    assert "┌───┐" not in out
    assert "```python" in out
    assert "```answer" not in out
    assert out.count("```simulation") == 1
    assert out.index("The tension") < out.index("```simulation")


@pytest.mark.parametrize(
    "text, kind, labels",
    [
        (
            "Draw the forces on a box pushed up a 25 degree incline with friction",
            "incline",
            {"mg", "N", "F", "f"},
        ),
        ("draw the forces on a box pulled up a ramp by a rope", "incline", {"mg", "N", "T", "f"}),
        (
            "draw a free body diagram of a block pushed horizontally up a frictionless 30° ramp",
            "incline",
            {"mg", "N", "F"},
        ),
        # Held still by the rope: friction's way is not drawn, only named.
        (
            "draw the forces on a block held at rest on a rough incline by a rope",
            "incline",
            {"mg", "N", "T"},
        ),
        ("show the forces on a crate pulled down a rough slope", "incline", {"mg", "N", "T", "f"}),
        (
            "draw the forces on a block sliding up an incline with friction",
            "incline",
            {"mg", "N", "f"},
        ),
        (
            "Draw a free-body diagram for two blocks connected by a string over a pulley",
            "free_body",
            {"T", "m₁g", "m₂g"},
        ),
        (
            "show the forces on a block on a rough table connected over a pulley to a hanging mass",
            "free_body",
            {"m₁g", "N", "T", "f", "m₂g"},
        ),
        ("draw the forces on a car going around a curve", "free_body", {"mg", "N", "f", "a"}),
        ("free body diagram of a car on a banked curve", "incline", {"mg", "N", "a"}),
        (
            "draw the forces on a ball on a string swung in a vertical circle",
            "free_body",
            {"T", "mg"},
        ),
    ],
)
def test_force_picture_draws_pulleys_curves_and_driven_slopes(
    text: str, kind: str, labels: set[str]
) -> None:
    picture = force_picture(text)
    assert picture is not None
    assert picture.spec.type == kind
    assert _labels(text) == labels
    # Symbols only: m₁g names a body, and no force gets a number.
    assert not any(char in "0123456789" for label in labels for char in label)


def test_friction_opposes_the_motion_on_a_driven_slope() -> None:
    up = force_picture("draw the forces on a box pushed up a 25 degree incline with friction")
    assert up is not None
    push = next(v for v in up.spec.vectors if v.label == "F")
    friction = next(v for v in up.spec.vectors if v.label == "f")
    # Pushed up the slope (up and to the left), friction down it (down and to the right).
    assert push.dx < 0 < push.dy and friction.dy < 0 < friction.dx
    assert "friction" not in up.spec.arrows
    down = force_picture("show the forces on a crate pulled down a rough slope")
    assert down is not None and "friction" in down.spec.arrows


def test_a_vertical_circle_draws_where_it_was_asked() -> None:
    both = force_picture("draw the forces on a ball on a string swung in a vertical circle")
    top = force_picture("draw the forces on a ball on a string at the top of a vertical circle")
    assert both is not None and top is not None
    assert len(both.spec.bodies) == 2 and len(top.spec.bodies) == 1
    # At the top both forces point down, to the centre.
    assert all(vector.dy < 0 for vector in top.spec.vectors)


def test_a_banked_curve_keeps_its_angle() -> None:
    picture = force_picture("draw the forces on a car on a road banked at 15 degrees")
    assert picture is not None
    assert [angle.label for angle in picture.spec.angles] == ["15°"]
    assert picture.spec.title_key == "circular_motion"


# A Class 8 book (2026-10-30): a body pushed, pulled or sliding on a real surface rubs
# against it, so friction is drawn unless the surface is smooth; a vehicle stands on a road.
@pytest.mark.parametrize(
    "text, labels",
    [
        (
            "A book is placed on the surface of a table. The book is pushed in one "
            "direction. Draw the forces acting on the book and explain.",
            {"mg", "N", "F", "f"},
        ),
        (
            "Draw a free body diagram (FBD) to show various forces acting on a body which "
            "is sliding on an inclined plane.",
            {"mg", "N", "f"},
        ),
        (
            "Draw and explain a free body diagram (FBD) to show all the forces acting on a car.",
            {"mg", "N", "F", "f"},
        ),
        ("Draw the forces on a parked car.", {"mg", "N"}),
        ("Draw the forces on a box pushed across a smooth floor.", {"mg", "N", "F"}),
        ("Draw the free-body diagram of a block resting on a table.", {"mg", "N"}),
        ("Draw the forces on a crate dragged along a frictionless floor.", {"mg", "N", "T"}),
    ],
)
def test_friction_is_drawn_where_a_body_rubs_on_a_surface(text: str, labels: set[str]) -> None:
    assert _labels(text) == labels


def test_the_reply_never_says_where_the_picture_is_drawn() -> None:
    text = "Draw the forces on a parked car."
    block = force_picture_block(text)
    assert block is not None
    reply = "The diagram is drawn under this reply. Its weight $mg$ acts down."
    out = validate_physics_fences(reply, verified=block, user_text=text)
    assert out.startswith("The diagram is shown below. Its weight")


# Review (2026-10-30): no friction on a body at rest with nothing driving it, and no
# level-road car for a car part, a rider, a braking car's engine force or a hill.
@pytest.mark.parametrize(
    "text, labels",
    [
        ("A box lies on the floor, not moving. Draw the forces on it.", {"mg", "N"}),
        ("A box rests on the floor and does not slide. What forces act on it?", {"mg", "N"}),
        ("Draw the forces acting on a box resting on the floor of a moving elevator.", {"mg", "N"}),
        (
            "A book lies on a table near the edge, facing towards the window. Draw the forces "
            "on the book.",
            {"mg", "N"},
        ),
        ("A box slides across the floor. Draw the forces on it.", {"mg", "N", "f"}),
        (
            "A car moves along a level road at constant speed. Draw the forces on it.",
            {"mg", "N", "F", "f"},
        ),
        ("Draw the forces on a car that is braking to a stop.", {"mg", "N", "f"}),
        ("A car coasts with its engine off. Draw the forces on it.", {"mg", "N", "f"}),
    ],
)
def test_friction_and_drive_follow_what_the_body_does(text: str, labels: set[str]) -> None:
    assert _labels(text) == labels


@pytest.mark.parametrize(
    "text",
    [
        "What forces act on a car engine piston?",
        "What forces act on a bicycle chain?",
        "Show the forces acting on a car tyre.",
        "Draw the forces on a person standing in a moving bus.",
        "A car drives up a hill. What forces act on it?",
    ],
)
def test_a_vehicle_part_rider_or_hill_is_no_level_road_car(text: str) -> None:
    picture = force_picture(text)
    assert picture is None or "vehicle" not in picture.shows


def test_a_man_is_named_as_himself() -> None:
    picture = force_picture("A man stands still on a level floor. Draw the forces on him.")
    assert picture is not None and picture.shows.startswith("a man on a level surface")


def test_the_picture_note_keeps_is_and_are() -> None:
    text = "Draw the forces on a parked car."
    block = force_picture_block(text)
    assert block is not None
    reply = "The forces are drawn below this answer. Its weight $mg$ acts down."
    out = validate_physics_fences(reply, verified=block, user_text=text)
    assert out.startswith("The forces are shown below.")


# Second review (2026-10-30): the vehicle is drawn only when its own forces are asked.
@pytest.mark.parametrize(
    "text, shows",
    [
        ("A lamp hangs from the ceiling of a bus. Draw the forces on the lamp.", "a hanging mass"),
        (
            "A pendulum bob hangs from the ceiling of an accelerating car. Draw the forces on "
            "the bob.",
            "a hanging mass",
        ),
        ("A ball is thrown from a moving car. Draw the forces on the ball.", "a body in the air"),
        ("Draw the forces on a box moving at constant velocity on a table.", "a box on a level"),
        ("An apple lies on a desk. Draw the forces on it.", "an apple on a level"),
    ],
)
def test_the_body_asked_about_is_the_one_drawn(text: str, shows: str) -> None:
    picture = force_picture(text)
    assert picture is not None and picture.shows.startswith(shows)


@pytest.mark.parametrize(
    "text",
    [
        "A car is towed by a truck. Draw the forces on the car.",
        "A truck pulls a trailer. Draw the forces on the trailer.",
    ],
)
def test_a_towed_vehicle_gets_no_engine_force(text: str) -> None:
    picture = force_picture(text)
    assert picture is None or "driving force" not in picture.shows


def test_a_box_at_constant_velocity_has_no_lone_friction() -> None:
    assert _labels("Draw the forces on a box moving at constant velocity on a table.") == {
        "mg",
        "N",
    }


@pytest.mark.parametrize(
    "text",
    [
        # A round body at rest is weight and normal; only one rolling or pulled is refused.
        "A ball rests on a table. Draw the forces acting on it.",
        # The body named before the "on" of "forces ... on" (review of #2603).
        "Draw the forces when a block rests on a table.",
        # Moving freely on a smooth table: still weight and normal (review, round 2).
        "A ball moves along a smooth horizontal table at constant speed. Draw the forces "
        "acting on it.",
        "Draw the forces acting on a box of mass 5 kg resting on a table.",
    ],
)
def test_a_body_at_rest_on_a_table_keeps_its_picture(text: str) -> None:
    assert _labels(text) == {"mg", "N"}


@pytest.mark.parametrize(
    "text",
    [
        "A string wound round a cylinder on a rough table is pulled with 6 N. Draw the forces.",
        "A ball rolls along a rough floor. Draw the forces acting on it.",
        "Find the friction and normal forces that act on the ladder resting on the ground.",
        # The ladder's "mass" is no body of its own (review of #2603, round 2): the base
        # code drew it as a box on level ground.
        "A ladder of mass 15 kg rests on rough ground. Draw the forces that act on the ladder.",
    ],
)
def test_a_body_this_file_does_not_draw_gets_no_box(text: str) -> None:
    assert force_picture(text) is None


def test_a_ladder_against_a_wall_is_drawn_as_a_ladder_never_a_box() -> None:
    picture = force_picture(
        "Draw the forces acting on a uniform ladder of mass 20 kg resting on rough ground "
        "against a smooth wall."
    )
    assert picture is not None and picture.spec.bodies == [] and picture.spec.beam is not None


@pytest.mark.parametrize(
    "text",
    [
        "Draw the forces acting on a van moving along a level road at constant speed.",
        "Draw the forces on the buses as they drive along a level road.",
        "Draw the forces acting on two cars driving along a level road.",
    ],
)
def test_every_vehicle_word_is_drawn_as_a_vehicle(text: str) -> None:
    """One vocabulary for bodies and vehicles (review of #2603, round 2): a van got only mg
    and N, as a box on a surface."""
    assert _labels(text) == {"mg", "N", "F", "f"}


@pytest.mark.parametrize(
    "text",
    [
        "a ball is kicked from the ground at 15 m/s at 40 degrees. draw the forces at the top",
        "a ball is kicked from level ground at 25 m/s at 37 degrees. draw the forces at the top",
        "a ball is kicked at 20 m/s at 30 degrees and lands on the ground 40 m away. draw the "
        "forces on the ball at the top",
        "a ball is launched at 30 degrees from a table top. draw the forces at the top of its path",
        "A man throws a stone at 30 degrees. Draw the forces acting on the man.",
        "A stone is thrown by a man at 30 degrees. Draw the forces on the man.",
        "A man throws a ball at 30 degrees. Draw the forces on the man while the ball is in the air.",
        "A launcher on a cart launches a ball at 30 degrees. Draw the forces on the cart",
        # Thrown at an angle, with drag: drag's direction at the top is the reply's to read.
        "a ball is thrown at 20 m/s at 30 degrees with air resistance. draw the forces at the top",
        # What it does after the angle is no surface it rests on (review of #3028).
        "A football is kicked from the ground at 20 m/s at 35° and travels across the field. "
        "Draw the forces on the ball at its highest point.",
        # Textbook wording: the angle 52 characters after the verb (review of #3028).
        "A football is kicked from the ground with an initial velocity of 25 m/s at an angle of "
        "37° above the horizontal. Draw the forces on the ball at its highest point.",
        "a ball is kicked from the ground at 20 m/s at 30 degrees. draw the forces on the ball "
        "at a point along its path",
    ],
)
def test_a_body_launched_at_an_angle_gets_no_server_picture(text: str) -> None:
    """ "kicked from the ground at 40°" drew a ball on a level surface with a normal force (QA
    chat, 2026-12-12). Which body is asked about and what acts on it in flight are the
    reply's to read: words read them wrong (reviews of #3028), so none is drawn."""
    assert force_picture(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "a box is kicked across the floor and slides. draw the forces on it",
        "A billiard ball on a smooth table is struck by the cue at 30 degrees. Draw the forces",
        "A ball hits the floor at 30° to the vertical and bounces. Draw the forces on it",
    ],
)
def test_a_body_on_a_surface_keeps_its_surface_picture(text: str) -> None:
    picture = force_picture(text)
    assert picture is not None and "N" in _labels(text)


@pytest.mark.parametrize(
    "text",
    [
        "a ball is thrown into the air, neglecting air resistance. draw the forces on it",
        "a ball is dropped; air resistance is negligible. draw the forces",
        "a ball is dropped with negligible air resistance. draw the forces on it",
        "a stone is dropped from a cliff; air resistance may be neglected. draw the forces",
        "a ball falls in the absence of air resistance. draw the forces on it",
        "a ball is dropped, neglecting friction and air resistance. draw the forces on it",
        "a ball is dropped; neglect the effect of air resistance. draw the forces on it",
        "a ball is dropped; air resistance is assumed negligible. draw the forces",
        "a ball falls. Don\u2019t neglect it: air friction is negligible. draw the forces",
    ],
)
def test_air_resistance_set_aside_draws_no_drag(text: str) -> None:
    """ "Neglecting air resistance" named the force it sets aside, and an air-resistance arrow
    was drawn (review of #3028)."""
    picture = force_picture(text)
    assert picture is not None and "air" not in picture.shows.replace("in the air", "")


@pytest.mark.parametrize(
    "text",
    [
        "A ball is dropped. Do not neglect air resistance. Draw the forces on the ball",
        "a ball is dropped; don't ignore air resistance. draw the forces",
        "a ball falls. Don\u2019t neglect air resistance. draw the forces",
        "a ball falls with non-negligible air resistance. draw the forces on it",
        "a ball falls with non negligible air resistance. draw the forces on it",
        "a ball is dropped. there is no wind and air resistance is significant. draw the forces on it",
        "a ball is dropped; air resistance is non-negligible. draw the forces",
    ],
)
def test_air_resistance_kept_by_a_negation_draws_drag(text: str) -> None:
    picture = force_picture(text)
    assert picture is not None and "air" in picture.shows.replace("in the air", "")


def test_a_throw_at_an_angle_with_no_drag_keeps_its_picture_in_the_air() -> None:
    """With no digits the picture is what makes the line physics (``needs_physics``): a throw
    at an angle with no drag keeps its weight-only picture (review of #3028)."""
    picture = force_picture("A ball is thrown at an angle. Draw the forces on the ball at the top.")
    assert picture is not None and "in the air" in picture.shows


def test_a_non_on_another_word_sets_nothing_aside() -> None:
    """ "the non-spherical ball is negligible" sets the air resistance aside; only a "non" on
    the set-aside word itself turns it (review of #3028)."""
    from app.modules.physics.force_mentions import air_resistance_acts, air_resistance_set_aside

    text = "a ball is dropped from 20 m. air resistance on the non-spherical ball is negligible."
    assert air_resistance_set_aside(text) and not air_resistance_acts(text)
    assert not air_resistance_set_aside("a ball falls with non-negligible air resistance.")


def test_the_thrown_body_asked_keeps_its_picture() -> None:
    """ "A man throws a ball at 30°. Draw the forces on the ball as it falls." asks the ball's:
    its weight alone, in the air (review of #3028)."""
    picture = force_picture(
        "A man throws a ball at 30 degrees. Draw the forces on the ball as it falls."
    )
    assert picture is not None and "in the air" in picture.shows


@pytest.mark.parametrize(
    "text",
    [
        "For my physics project: a box on the floor is pulled with a rope at 30 degrees. Draw the "
        "forces on the box.",
        "a box on the lobby floor is pushed at 30 degrees. draw the forces on the box",
    ],
)
def test_a_noun_like_project_launches_nothing(text: str) -> None:
    """Only the verbs' forms read a launch (review of #3028)."""
    picture = force_picture(text)
    assert picture is not None and "N" in _labels(text)


@pytest.mark.parametrize(
    "text",
    [
        "A ball is dropped from 20 m. Assume no air resistance acts on it.",
        "Ignore the air resistance acting on the ball.",
        "the air resistance acting on the ball is negligible",
    ],
)
def test_common_set_asides_with_acts_stay_set_aside(text: str) -> None:
    """ "acts" is no word that says it acts: the shared reader the solver uses keeps these set
    aside, as on main (review of #3028)."""
    from app.modules.physics.force_mentions import air_resistance_acts

    assert not air_resistance_acts(text.lower())


def test_a_passive_throw_takes_the_body_nearest_before_it() -> None:
    picture = force_picture(
        "The mass of the ball is 0.4 kg. The ball is thrown at 30 degrees. Draw the forces on "
        "the ball at the top."
    )
    assert picture is not None and "in the air" in picture.shows


def test_no_or_without_over_a_one_word_list_sets_air_resistance_aside() -> None:
    from app.modules.physics.force_mentions import air_resistance_set_aside

    assert air_resistance_set_aside(
        "a ball is dropped. assume there is no friction or air resistance."
    )
    assert air_resistance_set_aside("a ball is dropped without friction and air resistance.")


def test_a_body_with_its_mass_is_the_one_thrown() -> None:
    text = "A ball of mass 0.5 kg is thrown at 30 degrees. Draw the forces on the ball at the top."
    picture = force_picture(text)
    assert picture is not None and "in the air" in picture.shows
