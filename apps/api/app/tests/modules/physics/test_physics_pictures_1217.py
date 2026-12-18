"""Pictures the physics round of 2026-12-17 asked for and did not get, by kind (class F, G).

Each case is a real turn of that round (``stem-live/PHYSICS_REPORT.md``): the problem the
student had worked, then the line that asked to see it.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.chat import figure_turn
from app.modules.chat.decision import referent_read
from app.modules.chat.decision.referent_read import Referent, ReferentPick, read_referent
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.followup import shown_physics_problem
from app.modules.physics.force_pictures import force_picture
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.solver import solve_physics
from app.modules.turn_reading.see_request import asks_to_see

_PARALLEL = (
    "three 6 Ω resistors connected in parallel. my teacher says total is 18 Ω. is she right?"
)
_CELL = (
    "a 6 V battery with internal resistance 0.5 Ω is connected to a 2.5 Ω resistor. current "
    "and terminal voltage?"
)
_BLOCK = (
    "a block of wood 0.2 m × 0.1 m × 0.05 m, density 600 kg/m³, floats in water. what "
    "fraction is submerged? buoyant force?"
)
_BALLOON = (
    "a helium balloon of 0.5 m³ in air (1.2 kg/m³), balloon+helium mass 0.25 kg. net upward force?"
)
_ELASTIC = "elastic collision: 2 kg at 5 m/s hits 3 kg at rest head-on. final velocities?"
_LENS = (
    "an object 4 cm tall is 30 cm from a diverging lens of focal length 15 cm. image "
    "position, height, nature?"
)
_DECAY = [
    "a radioactive sample has a half-life of 8 days. what fraction remains after 24 days? "
    "if it starts at 80 g, mass left?",
    "how long until only 5 g is left?",
]


def _drawn(block: dict[str, Any], line: str, earlier: list[str]) -> list[dict[str, Any]]:
    fences = problem_fences([json.dumps(block)], line, earlier, True)
    return [json.loads(fence.split("\n", 1)[1].rsplit("```", 1)[0]) for fence in fences]


def test_a_claimed_total_is_no_resistor_of_the_circuit() -> None:
    """T11 #10: the teacher's 18 Ω was read as a fourth resistor, and nothing was drawn."""
    block: dict[str, Any] = {"kind": "circuit", "arrangement": "parallel", "resistors": ["6 Ω"] * 3}
    (spec,) = _drawn(block, "draw it", [_PARALLEL])
    assert spec["type"] == "circuit"
    assert "18" not in json.dumps(spec)


def test_a_cell_is_drawn_with_its_internal_resistance() -> None:
    """T11 #2: a cell's internal resistance made "another circuit", and nothing was drawn."""
    block: dict[str, Any] = {
        "kind": "circuit",
        "arrangement": "series",
        "supply": "6 V",
        "internal": "0.5 Ω",
        "resistors": ["2.5 Ω"],
    }
    (spec,) = _drawn(block, "draw the circuit", [_CELL])
    circuit = spec["circuit"]
    assert circuit["source"]["label"] == "ε = 6 V"
    labels = [part["label"] for part in circuit["load"]["series"]]
    assert labels == ["r = 0.5 Ω", "R = 2.5 Ω"]
    assert circuit["current"] == "I = 2 A"
    # The internal resistance where the words put it, and every resistance drawn.
    swapped = {**block, "internal": "2.5 Ω", "resistors": ["0.5 Ω"]}
    assert _drawn(swapped, "draw the circuit", [_CELL]) == []
    another = _CELL.replace("a 2.5 Ω resistor", "a 2.5 Ω resistor and a 4 Ω lamp")
    assert _drawn(block, "draw the circuit", [another]) == []


@pytest.mark.parametrize(
    ("problem", "rises"), [(_BLOCK, False), (_BALLOON, True)], ids=["floats", "rises"]
)
def test_a_body_in_a_fluid_has_its_weight_and_the_upthrust(problem: str, rises: bool) -> None:
    """T15 #4 and #13: a floating block and a balloon had no free-body picture."""
    body = "balloon" if rises else "block"
    block: dict[str, Any] = {"kind": "forces", "body": body, "forces": ["weight", "buoyancy"]}
    (spec,) = _drawn(block, f"show the forces on the {body}", [problem])
    sizes = {vector["label"]: vector["dy"] for vector in spec["vectors"]}
    assert sizes["mg"] == -1.0
    assert sizes["upthrust"] > 1.0 if rises else sizes["upthrust"] == 1.0


@pytest.mark.parametrize(
    "words",
    [
        "a block of wood is held under water by a string. draw the forces on the block",
        "a block of wood is in water. draw the forces on the block",
    ],
)
def test_a_body_in_a_fluid_with_another_force_or_none_said_draws_nothing(words: str) -> None:
    assert force_picture(words) is None


def test_a_head_on_hit_of_a_body_at_rest_is_drawn() -> None:
    """T6 #3: "hits 3 kg at rest head-on" was refused as two bodies meeting head-on."""
    block: dict[str, Any] = {
        "kind": "scene",
        "scene": "collision",
        "values": {"mass1": "2 kg", "speed1": "5 m/s", "mass2": "3 kg"},
        "elastic": True,
    }
    (spec,) = _drawn(block, "animate it", [_ELASTIC])
    assert spec["type"] == "collision"
    both = "a 2 kg cart at 5 m/s and a 3 kg cart at 2 m/s collide head-on elastically."
    moving = {**block, "values": {**block["values"], "speed2": "2 m/s"}}
    assert _drawn(moving, "animate it", [both]) == []


def test_a_diverging_lens_has_its_ray_diagram() -> None:
    """T10 #7: "draw the ray diagram" after a diverging lens's image drew nothing."""
    problem = shown_physics_problem("draw the ray diagram", _LENS)
    assert problem is not None
    intent = extract_physics_intent(problem)
    assert intent is not None and intent.physics_op == "image_place_and_size"
    (spec,) = solve_physics(intent).simulation_specs
    optics = spec.optics
    assert optics is not None and optics.element == "diverging_lens"
    assert (
        optics.image is not None and optics.image.virtual and optics.image.x == pytest.approx(-10)
    )
    assert optics.object is not None and optics.image.height < optics.object.height


@pytest.mark.parametrize(
    ("line", "asks"),
    [
        ("draw the ray diagram", True),
        ("draw the circuit", True),
        ("show the forces on the block", True),
        ("draw the path", True),
        ("show the field lines around the wire", True),
        ("draw the heating curve", True),
        ("draw the forces on a 5 kg box", False),
        ("draw a triangle", False),
        ("show me the steps", False),
        # A picture of its own (review of #3120, round 2): an image or a photo to find.
        ("draw a beach scene", False),
        ("draw a sunset scene", False),
        ("show me cute cat pictures", False),
        ("show me a funny figure", False),
    ],
)
def test_a_request_naming_only_a_kind_of_picture_asks_to_see_the_chats(
    line: str, asks: bool
) -> None:
    assert asks_to_see(line) is asks


def test_a_decay_curve_holds_the_sample_said_again_and_the_mass_asked_about() -> None:
    """T16 #8: "that 80 g sample" and the 5 g asked about were read as other samples."""
    block: dict[str, Any] = {
        "kind": "relation",
        "law": "decay",
        "values": {"amount": "80 g", "half_life": "8 days"},
        "x": "time",
    }
    (spec,) = _drawn(block, "draw the decay curve for that 80 g sample", _DECAY)
    assert spec["points"][0] == [0.0, 80.0]
    assert spec["points"][-1][0] == 32.0


def test_a_problems_lines_end_at_the_last_the_read_keeps() -> None:
    """T16 #8: two new problems after the sample were read with it."""
    users = [*_DECAY, "energy released when 1 g of mass is converted completely, in kWh"]
    assert figure_turn.topic_lines(users, _DECAY[0], _DECAY[1]) == _DECAY
    assert figure_turn.topic_lines(users, _DECAY[0]) == users


@pytest.mark.asyncio
async def test_the_referent_read_names_the_problems_last_message() -> None:
    rows = [
        SimpleNamespace(role=role, content=content)
        for role, content in [
            ("user", _DECAY[0]),
            ("assistant", "10 g."),
            ("user", _DECAY[1]),
            ("assistant", "32 days."),
            ("user", "energy released when 1 g of mass is converted completely, in kWh"),
            ("assistant", "25 GWh."),
        ]
    ]
    model = AsyncMock(return_value=ReferentPick(message=1, last=2))
    with patch.object(referent_read, "pick_referent", model):
        referent = await read_referent(Settings(), "draw it", rows)
    assert referent == Referent(_DECAY[0], _DECAY[1])
    assert '"last"' in referent_read._SYSTEM and "newest" in referent_read._SYSTEM


# Review of #3120.
def test_a_balloon_said_to_be_at_rest_has_balanced_forces() -> None:
    from app.modules.physics.force_floating import floating_picture

    drawn = floating_picture("A helium balloon floats at rest in air. Draw the forces on it")
    assert drawn is not None
    assert [vector.dy for vector in drawn[0].vectors] == [1.0, -1.0]


@pytest.mark.parametrize("focal", ["15 cm", "-15 cm"])
def test_a_diverging_lens_with_no_height_is_drawn_from_its_own_reading(focal: str) -> None:
    question = (
        f"An object is 30 cm from a diverging lens of focal length {focal}. Draw the ray diagram"
    )
    block = {"kind": "scene", "scene": "lens", "values": {"focal_length": focal,
                                                          "object_distance": "30 cm"}}  # fmt: skip
    (spec,) = _drawn(block, question, [])
    assert spec["optics"]["element"] == "diverging_lens"
    assert spec["optics"]["image"]["virtual"] is True
    assert spec["optics"]["image"]["x"] == pytest.approx(-10)


def test_the_internal_resistance_is_the_first_value_after_its_words() -> None:
    question = "A 6 V cell: internal resistance 0.5 Ω, load 2.5 Ω. Draw the circuit"
    swapped: dict[str, Any] = {
        "kind": "circuit",
        "arrangement": "series",
        "supply": "6 V",
        "internal": "2.5 Ω",
        "resistors": ["0.5 Ω"],
    }
    assert _drawn(swapped, question, []) == []
    right = {**swapped, "internal": "0.5 Ω", "resistors": ["2.5 Ω"]}
    assert len(_drawn(right, question, [])) == 1


def test_a_second_measurement_equal_to_the_first_is_a_point_the_curve_holds() -> None:
    question = (
        "At constant temperature a gas goes from 2 L at 100 kPa to 1 L at 100 kPa. Draw its "
        "P-V curve"
    )
    block = {
        "kind": "relation",
        "law": "boyle",
        "values": {"pressure": "100 kPa", "volume": "2 L", "volume2": "1 L"},
    }
    assert _drawn(block, question, []) == []


def test_a_named_kind_of_picture_takes_only_a_scene_of_that_kind() -> None:
    from app.modules.physics import build_verified_physics_block
    from app.modules.physics.fence import scene_reply
    from app.services.solving import VerifiedPhysicsBlock

    intent = extract_physics_intent("A ball is thrown at 20 m/s at 30 degrees. How far does it go?")
    assert intent is not None
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert isinstance(block, VerifiedPhysicsBlock)
    assert scene_reply(block, "draw it") is not None
    assert scene_reply(block, "show the forces on the ball") is None
    # The finished reply too (review of #3120, round 2): the range's card and flight are no
    # answer to the forces asked for, and neither is appended.
    from app.modules.physics.fence import validate_physics_fences

    reply = "The forces on the ball in flight: its weight, straight down."
    finished = validate_physics_fences(
        reply, verified=block, user_text="show the forces on the ball"
    )
    assert "```answer" not in finished and "```simulation" not in finished
    kept = validate_physics_fences(reply, verified=block, user_text="draw it")
    assert "```simulation" in kept


@pytest.mark.parametrize(
    "question",
    [
        # Two cells, drawn as one, with the server's current for one (review of #3120, round 2).
        "Two cells, each of emf 6 V and internal resistance 0.5 Ω, are connected in series to "
        "a 2.5 Ω resistor. Draw the circuit",
        # A terminal voltage is no emf, and the emf asked for is unknown.
        "A cell with internal resistance 0.5 Ω drives a current through a 2.5 Ω resistor; the "
        "p.d. across its terminals is 5 V. Find the emf. Draw the circuit",
    ],
)
def test_a_supply_that_is_no_one_cells_emf_draws_no_cell(question: str) -> None:
    block = {
        "kind": "circuit",
        "arrangement": "series",
        "supply": "6 V" if "Two" in question else "5 V",
        "internal": "0.5 Ω",
        "resistors": ["2.5 Ω"],
    }
    assert _drawn(block, question, []) == []


def test_a_setup_after_a_claim_lead_is_still_the_setup() -> None:
    """Review of #3120, round 2: "My textbook says" before the setup's own values left none
    stated, and the circuit base drew was drawn no more. A claimed result (T11 #10) is held
    out by the circuit reader itself (``apparatus._circuit``)."""
    question = (
        "My textbook says R1 = 6 Ω and R2 = 3 Ω are in series with a 12 V battery. Draw the circuit"
    )
    block = {"kind": "circuit", "arrangement": "series", "supply": "12 V",
             "resistors": ["6 Ω", "3 Ω"]}  # fmt: skip
    assert len(_drawn(block, question, [])) == 1
