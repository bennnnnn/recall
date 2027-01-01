"""A physics scene a reply describes: each value held to the question's and to the physics
reader's own reading of its setup, drawn by the builder its solver draws with from the
reader's values (the owner's round of 30 hard problems, 2026-11-16; review round 3: the
setup is the readers', never a word list's)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.physics.scene_drawing import figure_read
from app.modules.physics.scene_drawing.build import physics_fences, scene_fences

pytestmark = pytest.mark.usefixtures("thread_sympy_executor")

_CLIFF = (
    "A stone is thrown from the top of a 45 m high cliff with a speed of 20 m/s at 30 "
    "degrees above the horizontal. Find (a) the time of flight, (b) how far from the base "
    "of the cliff it lands, and (c) its speed just before it hits the ground."
)
_INCLINE = (
    "A 5 kg block starts from rest at the top of a 4 m long incline at 35 degrees. The "
    "coefficient of kinetic friction is 0.25. Find (a) its acceleration, (b) its speed at "
    "the bottom, and (c) the time to reach the bottom."
)
_ATWOOD = (
    "Two masses of 3 kg and 5 kg hang on either side of a light frictionless pulley and are "
    "released from rest. Find (a) the acceleration and (b) the tension in the string."
)
_BULLET = (
    # A block on a string swings up after (a ballistic pendulum): no scene draws that.
    "A 10 g bullet moving at 400 m/s embeds itself in a 2 kg wooden block at rest on a "
    "frictionless table. Find the speed of the block and bullet just after the collision."
)
_SPRING = (
    "A 0.5 kg mass on a horizontal frictionless surface is attached to a spring with "
    "k = 200 N/m. Find (a) the period and (b) the maximum speed."
)
_PENDULUM = "A simple pendulum of length 1.5 m is pulled aside and released. Find its period."
_ORBIT = (
    "A satellite moves in a circular orbit 600 km above the Earth's surface. Take the "
    "Earth's mass as 5.97 x 10^24 kg and its radius as 6370 km. Find (a) its orbital speed "
    "and (b) its period in minutes."
)
_SLAB = (
    "A light ray in air strikes a glass slab of refractive index 1.52 at an angle of "
    "incidence of 40 degrees. Find the angle of refraction."
)
_LENS = (
    "An object is placed 15 cm in front of a converging lens of focal length 10 cm. Find the "
    "image position."
)
_STRING = (
    "A string 1.2 m long is fixed at both ends under a tension of 80 N. Find (a) the "
    "fundamental frequency and (b) the third harmonic."
)
_BANKED = (
    "A curve of radius 80 m is banked at 15 degrees. At what speed can a car take the curve "
    "with no friction needed?"
)


def _scene(**description: Any) -> str:
    return json.dumps({"kind": "scene", **description})


def _types(fences: list[str]) -> list[str]:
    return [json.loads(fence.split("\n", 1)[1].rsplit("\n```", 1)[0])["type"] for fence in fences]


@pytest.mark.parametrize(
    ("question", "description", "drawn"),
    [
        (
            _CLIFF,
            _scene(
                scene="projectile",
                values={"speed": "20 m/s", "angle": "30 degrees", "height": "45 m"},
            ),
            "projectile_motion",
        ),
        (
            _INCLINE,
            _scene(scene="incline", values={"angle": "35°", "friction": "0.25", "mass": "5 kg"}),
            "incline",
        ),
        (_ATWOOD, _scene(scene="atwood", values={"mass1": "3 kg", "mass2": "5 kg"}), "free_body"),
        (
            _BULLET,
            _scene(
                scene="collision",
                sticks=True,
                values={"mass1": "10 g", "speed1": "400 m/s", "mass2": "2 kg"},
            ),
            "collision",
        ),
        (_PENDULUM, _scene(scene="pendulum", values={"length": "1.5 m"}), "pendulum"),
        (
            _ORBIT,
            _scene(
                scene="orbit",
                values={
                    "altitude": "600 km",
                    "planet_mass": "5.97 x 10^24 kg",
                    "planet_radius": "6370 km",
                },
            ),
            "orbit",
        ),
        (
            _SLAB,
            _scene(scene="refraction", values={"angle": "40 degrees", "index": "1.52"}),
            "rays",
        ),
        (
            _LENS,
            _scene(scene="lens", values={"focal_length": "10 cm", "object_distance": "15 cm"}),
            "rays",
        ),
        (_BANKED, _scene(scene="banked_curve", values={"angle": "15 degrees"}), "incline"),
    ],
)
def test_a_described_scene_is_drawn_by_its_solvers_builder(
    question: str, description: str, drawn: str
) -> None:
    assert _types(scene_fences([description], [question])) == [drawn]


@pytest.mark.parametrize(
    ("question", "description"),
    [
        # A value the question does not state, or not of the part's kind.
        (_ATWOOD, _scene(scene="atwood", values={"mass1": "3 kg", "mass2": "6 kg"})),
        (_ATWOOD, _scene(scene="atwood", values={"mass1": "3 kg", "mass2": "5 m"})),
        # One stated value used twice.
        (_ATWOOD, _scene(scene="atwood", values={"mass1": "3 kg", "mass2": "3 kg"})),
        # A part the scene needs, missing; a part it does not take.
        (_CLIFF, _scene(scene="projectile", values={"speed": "20 m/s"})),
        (
            _CLIFF,
            _scene(scene="projectile", values={"speed": "20 m/s", "angle": "30°", "x": "45 m"}),
        ),
        # A speed written beside the other body's mass.
        (
            _BULLET,
            _scene(
                scene="collision",
                sticks=True,
                values={"mass1": "2 kg", "speed1": "400 m/s", "mass2": "10 g"},
            ),
        ),
        # A collision needs its one claim: stick or bounce elastically, never both or none.
        (
            _BULLET,
            _scene(
                scene="collision", values={"mass1": "10 g", "speed1": "400 m/s", "mass2": "2 kg"}
            ),
        ),
        (_ATWOOD, _scene(scene="atwood", sticks=True, values={"mass1": "3 kg", "mass2": "5 kg"})),
        # Kinds no reader confirms: a spring (hanging or flat?), a standing wave (a string
        # or a pipe?); a scene not in the vocabulary.
        (_SPRING, _scene(scene="spring", values={"spring_constant": "200 N/m", "mass": "0.5 kg"})),
        (_STRING, _scene(scene="standing_wave", values={"length": "1.2 m"})),
        (_CLIFF, _scene(scene="conical_pendulum", values={"angle": "30°"})),
        ("Not physics at all.", "not json"),
        # A stated value of the scene's kinds left out: the question is another situation.
        (
            "A ball is kicked from the ground at 25 m/s at 40 degrees above the horizontal "
            "toward a vertical wall 30 m away. At what height does it hit the wall?",
            _scene(scene="projectile", values={"speed": "25 m/s", "angle": "40 degrees"}),
        ),
        (
            _LENS + " A second converging lens of focal length 20 cm is placed 40 cm behind it.",
            _scene(scene="lens", values={"focal_length": "10 cm", "object_distance": "15 cm"}),
        ),
    ],
)
def test_a_scene_that_does_not_check_draws_nothing(question: str, description: str) -> None:
    assert scene_fences([description], [question]) == []


def test_one_setup_gets_one_scene_and_field_blocks_are_the_fields() -> None:
    first = _scene(scene="atwood", values={"mass1": "3 kg", "mass2": "5 kg"})
    second = _scene(scene="atwood", values={"mass1": "5 kg", "mass2": "3 kg"})
    assert len(scene_fences([first, second], [_ATWOOD])) == 1
    field = json.dumps({"kind": "field", "charges": [{"sign": "+"}]})
    assert _types(
        physics_fences(
            [field, first],
            [
                "Draw the field of a positive charge.",
            ],
        )
    ) == ["field"]


def test_a_body_named_again_by_its_value_is_no_new_value() -> None:
    """ "the speed of the 5 kg mass" names the Atwood machine's own 5 kg mass (live round,
    2026-11-16); a pulley "of mass 2 kg" beside a 2 kg mass is a body the scene leaves out."""
    again = _ATWOOD + " Find the speed of the 5 kg mass after it has fallen 1.2 m."
    atwood = _scene(scene="atwood", values={"mass1": "3 kg", "mass2": "5 kg"})
    assert _types(scene_fences([atwood], [again])) == ["free_body"]
    disk = (
        "Masses of 2 kg and 4 kg hang from a string over a pulley that is a uniform solid "
        "disk of mass 2 kg and radius 0.1 m. Find the acceleration."
    )
    pair = _scene(scene="atwood", values={"mass1": "2 kg", "mass2": "4 kg"})
    assert scene_fences([pair], [disk]) == []


def test_a_block_whose_stated_mass_the_description_leaves_out_is_not_drawn() -> None:
    """Every quantity the question states is the scene's or one it can leave aside: a mass
    left out could be another body (a hanging one), so the scene is refused (review of
    feat/physics-scenes)."""
    described = _scene(scene="incline", values={"angle": "35 degrees", "friction": "0.25"})
    assert scene_fences([described], [_INCLINE]) == []


@pytest.mark.parametrize(
    ("question", "description", "drawn"),
    [
        (
            "Animate a projectile launched at 25 m/s at 60° above the horizontal.",
            _scene(scene="projectile", values={"speed": "25 m/s", "angle": "60°"}),
            "projectile_motion",
        ),
        (
            "Animate a simple pendulum 1 m long swinging.",
            _scene(scene="pendulum", values={"length": "1 m"}),
            "pendulum",
        ),
        # Each a wording the readers read nothing in without its scene's question (review
        # of #2677: a lens or a collision they already read proved nothing).
        (
            "Animate a convex lens of focal length 10 cm and an object at 15 cm.",
            _scene(scene="lens", values={"focal_length": "10 cm", "object_distance": "15 cm"}),
            "rays",
        ),
        (
            "Animate an Atwood machine with masses of 3 kg and 2 kg.",
            _scene(scene="atwood", values={"mass1": "3 kg", "mass2": "2 kg"}),
            "free_body",
        ),
        (
            "Draw a 5 kg block sliding down a 30° ramp with a coefficient of friction of 0.2.",
            _scene(scene="incline", values={"angle": "30°", "friction": "0.2", "mass": "5 kg"}),
            "incline",
        ),
    ],
)
def test_a_request_to_see_a_setup_that_asks_no_quantity_is_drawn(
    question: str, description: str, drawn: str
) -> None:
    """A request to see a setup asks for nothing, and the readers read a setup by what it
    asks: it is read with its scene's own question after it (physics QA round, 2026-12-01:
    five of eight "show me" requests got "I couldn't draw this diagram")."""
    assert _types(scene_fences([description], [question])) == [drawn]


@pytest.mark.parametrize(
    ("question", "description"),
    [
        # The description's values are still held to the setup the user wrote.
        (
            "Animate a projectile launched at 25 m/s at 60° above the horizontal.",
            _scene(scene="projectile", values={"speed": "25 m/s", "angle": "30°"}),
        ),
        (
            "Animate a simple pendulum 1 m long swinging.",
            _scene(scene="pendulum", values={"length": "2 m"}),
        ),
        # A setup with no values is no setup the server can confirm.
        (
            "Show me an animation of two carts colliding and sticking together.",
            _scene(
                scene="collision",
                sticks=True,
                values={"mass1": "2 kg", "speed1": "3 m/s", "mass2": "1 kg"},
            ),
        ),
    ],
)
def test_a_request_to_see_a_setup_still_holds_every_value(question: str, description: str) -> None:
    assert scene_fences([description], [question]) == []


def test_a_statement_not_asked_to_be_seen_is_not_read_with_a_question() -> None:
    """Only the student's own request to see a setup is read with its scene's question: a
    statement a textbook picture is taught from (``asked=False``) stays as the readers read
    it, so a setup they misread with a question ("a double pendulum", "with air drag") is
    never drawn unasked (review of #2677)."""
    question = "A ball is thrown at 25 m/s at 60° above the horizontal."
    described = _scene(scene="projectile", values={"speed": "25 m/s", "angle": "60°"})
    assert scene_fences([described], [question], asked=False) == []
    assert _types(scene_fences([described], [question], asked=True)) == ["projectile_motion"]


@pytest.mark.usefixtures("thread_sympy_executor")
@pytest.mark.parametrize(
    ("question", "block", "drawn"),
    [
        (
            "A ball is thrown at 25 m/s at 60° above the horizontal.",
            {"kind": "scene", "scene": "projectile", "values": {"speed": "25 m/s", "angle": "60°"}},
            "projectile_motion",
        ),
        (
            "A simple pendulum 1 m long swings.",
            {"kind": "scene", "scene": "pendulum", "values": {"length": "1 m"}},
            "pendulum",
        ),
    ],
)
async def test_the_figure_read_reads_a_setup_with_its_question_only_when_asked_to_see(
    monkeypatch: pytest.MonkeyPatch, question: str, block: dict[str, Any], drawn: str
) -> None:
    """The figure read's teaching picture (``asked=False``) is built under every contract
    but was never asked for: its statement is not read with the scene's question, so a
    setup is drawn so only on the student's own request (review of #2677)."""

    async def read(settings: Settings, text: str, earlier: Any, *, asked: bool) -> Any:
        return [block]

    monkeypatch.setattr(figure_read, "read_physics_picture", read)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert await figure_read.draw_physics_figure(question, [], settings, asked=False) is None
    fence = await figure_read.draw_physics_figure(question, [], settings, asked=True)
    assert fence is not None and _types([fence]) == [drawn]


@pytest.mark.parametrize(
    "question",
    [
        "Animate a double pendulum with 1 m arms.",
        "Animate a torsion pendulum with a 1 m wire.",
        "Animate a compound pendulum 1 m long.",
    ],
)
def test_a_pendulum_no_simple_pendulum_law_gives_is_never_drawn_as_one(question: str) -> None:
    """Review of #2677: read with its scene's question, a double pendulum was read as a
    simple one and drawn so. The simple pendulum's laws refuse it (``OTHER_PENDULUMS``), so
    no reading holds the picture: a refusal, never a picture of another setup."""
    described = _scene(scene="pendulum", values={"length": "1 m"})
    assert scene_fences([described], [question]) == []


@pytest.mark.parametrize(
    "quantities",
    [
        "time of flight, range and maximum height",
        "the maximum height and the range",
        "its range, its maximum height, and its time of flight",
    ],
)
def test_listed_quantities_share_one_checked_scene(quantities: str) -> None:
    question = (
        "A ball is launched from ground at 20 m/s at 30° above horizontal. Take g = 10 m/s². "
        f"Work out {quantities}. Animate the flight and label the path, velocity and peak."
    )
    block = _scene(scene="projectile", values={"speed": "20 m/s", "angle": "30°", "g": "10 m/s²"})
    (fence,) = figure_read.problem_fences([block], question, [], True)
    spec = json.loads(fence.splitlines()[1])
    assert spec["type"] == "projectile_motion"
    assert spec["bodies"][0]["path"][-1][0] == pytest.approx(34.641, abs=0.01)
    assert {v["label"] for v in spec["vectors"]} >= {"H = 5 m", "R = 34.64 m"}
    wrong = block.replace("20 m/s", "40 m/s")
    assert not figure_read.problem_fences([wrong], question, [], True)
    changed = question.replace("above horizontal", "from the vertical")
    assert not figure_read.problem_fences([block], changed, [], True)
