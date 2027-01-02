"""Pictures a physics student asked for that came back "I couldn't draw this graph/diagram"
(STEM round, 2026-12-06, kofi n13, 14, 63, 64, 96, 101, 107, 108, 116, 131). Each case is
the turn's own words and a block the figure read writes for it; each look-alike a picture
that must stay undrawn, as no picture is better than a wrong one."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.physics.force_drawn import force_picture_block
from app.modules.physics.scene_drawing.contract import RELATION_VOCABULARY
from app.modules.physics.scene_drawing.figure_read import _prompt, problem_fences
from app.modules.turn_reading.see_request import without_picture_requests

_CAR = (
    "A car moving at 10 m/s accelerates uniformly to 30 m/s in 5 s, keeps that speed for 10 s, "
    "then decelerates uniformly to rest in 6 s. Draw the velocity-time graph and find the total "
    "distance."
)
_SERIES = (
    "Resistors of 2, 3 and 5 ohm are in series across 20 V. Draw the circuit and find the "
    "current and the voltage across each."
)
_PARALLEL = (
    "A 6 ohm and a 3 ohm resistor are in parallel across 12 V. Find the equivalent resistance, "
    "total current and the current in each. Draw the circuit."
)
_GLASS = (
    "Light goes from air into glass (n = 1.5) at 40 degrees incidence. Find the angle of "
    "refraction and draw the ray."
)
_BLOCKS = (
    "Two blocks of 4 kg and 6 kg are tied by a light rope on a frictionless floor. A 50 N force "
    "pulls the 6 kg block. Find the acceleration and the rope tension. Draw the free-body "
    "diagram of each block."
)
_RESISTOR = "Draw the current-voltage graph for a 5 ohm resistor from 0 to 10 V."
_DECAY = (
    "A sample of 80 g has a half-life of 5 days. How much is left after 20 days? Can you also "
    "draw the decay graph?"
)
_GAS = (
    "A gas occupies 2 L at 100 kPa. It is compressed at constant temperature to 0.5 L. Find the "
    "new pressure, and sketch the P-V graph."
)

_CAR_STAGES = {
    "kind": "motion",
    "graphs": ["velocity"],
    "stages": [
        {"from": "10 m/s", "to": "30 m/s", "time": "5 s"},
        {"speed": "30 m/s", "time": "10 s"},
        {"from": "30 m/s", "to": "0", "time": "6 s"},
    ],
}
_SERIES_BLOCK = {
    "kind": "circuit",
    "arrangement": "series",
    "supply": "20 V",
    "resistors": ["2 Ω", "3 Ω", "5 Ω"],
}


def _drawn(question: str, earlier: list[str], *blocks: dict[str, Any]) -> list[dict[str, Any]]:
    fences = problem_fences([json.dumps(block) for block in blocks], question, earlier, True)
    return [json.loads(fence.split("\n", 1)[1].rsplit("```", 1)[0]) for fence in fences]


def test_refused_pictures_a_motion_that_comes_to_rest() -> None:
    """n13 and n14: "decelerates uniformly to rest" puts the body at rest as "from rest"
    does: its last stage ends at 0."""
    (graph,) = _drawn(_CAR, [], _CAR_STAGES)
    assert graph["type"] == "trajectory"
    assert graph["x_max"] == 21.0
    assert graph["points"][0] == [0.0, 10.0]
    assert graph["points"][-1] == [21.0, 0.0]
    follow_up = "can you please draw the velocity-time graph for it? my teacher wants the graph"
    assert _drawn(follow_up, [_CAR], _CAR_STAGES)


def test_refused_pictures_a_stop_nobody_states_stays_undrawn() -> None:
    """A motion whose words never stop the body draws no stage that ends at 0."""
    question = (
        "A car speeds up from 10 m/s to 30 m/s in 5 s, then slows to 20 m/s in 4 s. Draw the "
        "velocity-time graph."
    )
    block = {
        "kind": "motion",
        "graphs": ["velocity"],
        "stages": [
            {"from": "10 m/s", "to": "30 m/s", "time": "5 s"},
            {"from": "30 m/s", "to": "0", "time": "4 s"},
        ],
    }
    assert _drawn(question, [], block) == []


@pytest.mark.parametrize(
    ("question", "earlier", "block", "alt"),
    [
        # n63: a list of values sharing one unit, and a question that asks two things.
        (_SERIES, [], _SERIES_BLOCK, "A 20 V battery across resistors of 2 Ω, 3 Ω, 5 Ω"),
        # n64: the follow-up, drawn from the problem it points back to.
        (
            "please draw the circuit diagram, battery and the three resistors",
            [_SERIES],
            _SERIES_BLOCK,
            "in series: 10 Ω in total, driving 2 A",
        ),
        # n116: three things asked, which no one solve answers.
        (
            _PARALLEL,
            [],
            {
                "kind": "circuit",
                "arrangement": "parallel",
                "supply": "12 V",
                "resistors": ["6 ohm", "3 ohm"],
            },
            "in parallel: 2 Ω in total, driving 6 A",
        ),
    ],
)
def test_refused_pictures_a_stated_network(
    question: str, earlier: list[str], block: dict[str, Any], alt: str
) -> None:
    (circuit,) = _drawn(question, earlier, block)
    assert circuit["type"] == "circuit"
    assert alt in circuit["alt"]


@pytest.mark.parametrize(
    "block",
    [
        # Wired the other way.
        {**_SERIES_BLOCK, "arrangement": "parallel"},
        # A resistor the question does not state.
        {**_SERIES_BLOCK, "resistors": ["2 Ω", "3 Ω", "6 Ω"]},
        # A resistor left out.
        {**_SERIES_BLOCK, "resistors": ["2 Ω", "3 Ω"]},
        # Another supply.
        {**_SERIES_BLOCK, "supply": "12 V"},
        # The supply left out.
        {key: value for key, value in _SERIES_BLOCK.items() if key != "supply"},
    ],
)
def test_refused_pictures_a_network_that_is_not_the_question_s(block: dict[str, Any]) -> None:
    assert _drawn(_SERIES, [], block) == []


@pytest.mark.parametrize(
    "part",
    [
        "The battery has an internal resistance.",
        "An ammeter measures the current.",
        "A switch is open.",
        "A 2 µF capacitor is added.",
        "A lamp is added in series.",
        # Review of #2898: any determiner or count before a part with no value.
        "The bulb is in series with them.",
        "Two lamps are added in series.",
        "A light bulb is added in series.",
        "A kettle is added in series.",
    ],
)
def test_refused_pictures_a_network_with_another_part_is_another_circuit(part: str) -> None:
    question = (
        "Resistors of 2, 3 and 5 ohm are in series across 20 V. "
        f"{part} Find the current in each and draw the circuit."
    )
    assert _drawn(question, [], _SERIES_BLOCK) == []


def test_refused_pictures_a_series_parallel_network_is_not_read_as_one_wiring() -> None:
    question = (
        "A 4 ohm resistor is in series with a parallel pair of 6 ohm and 12 ohm across 24 V. "
        "Draw the circuit and find the current in each."
    )
    block = {
        "kind": "circuit",
        "arrangement": "series",
        "supply": "24 V",
        "resistors": ["4 Ω", "6 Ω", "12 Ω"],
    }
    assert _drawn(question, [], block) == []


def test_refused_pictures_refraction_asked_with_its_ray() -> None:
    """n96: "Find the angle of refraction and draw the ray." The solve declines the request
    to draw beside its card; the picture reads the setup without it."""
    block = {
        "kind": "scene",
        "scene": "refraction",
        "values": {"angle": "40 degrees", "index": "1.5"},
    }
    (rays,) = _drawn(_GLASS, [], block)
    assert rays["type"] == "rays"
    wrong = {"kind": "scene", "scene": "refraction", "values": {"angle": "30°", "index": "1.5"}}
    assert _drawn(_GLASS, [], wrong) == []


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        (_GLASS, _GLASS.removesuffix(" and draw the ray.") + "."),
        (
            _CAR,
            _CAR.removesuffix("Draw the velocity-time graph and find the total distance.")
            + "Find the total distance.",
        ),
        ("Please draw the free-body diagram. What is the tension?", "What is the tension?"),
        # A request that states a condition, a span or the setup itself stays.
        (
            "A spring. Plot x from t = 0 to 2.5 s and find the period.",
            "A spring. Plot x from t = 0 to 2.5 s and find the period.",
        ),
        (
            "A ball is kicked at 20 m/s at 30°. Draw its path on the Moon.",
            "A ball is kicked at 20 m/s at 30°. Draw its path on the Moon.",
        ),
        (
            "Draw the circuit: a 6 V battery with a 2 Ω and a 4 Ω resistor in series.",
            "Draw the circuit: a 6 V battery with a 2 Ω and a 4 Ω resistor in series.",
        ),
        (
            "A ball is thrown at 20 m/s at 30°. Find its range.",
            "A ball is thrown at 20 m/s at 30°. Find its range.",
        ),
        # Review of #2898, round 2: a condition the request states stays with it.
        (
            "A ball is kicked at 20 m/s at 30° above the horizontal. Find its range and sketch "
            "its path including drag.",
            "A ball is kicked at 20 m/s at 30° above the horizontal. Find its range and sketch "
            "its path including drag.",
        ),
        (
            "A ball is kicked at 20 m/s at 30°. Find its range and draw it ignoring air "
            "resistance.",
            "A ball is kicked at 20 m/s at 30°. Find its range and draw it ignoring air "
            "resistance.",
        ),
    ],
)
def test_refused_pictures_without_picture_requests(text: str, plain: str) -> None:
    assert without_picture_requests(text) == plain


def test_refused_pictures_each_of_two_joined_blocks() -> None:
    """n108: a free-body diagram of each block, F on the pulled one and the rope's tension
    toward the other on both."""
    blocks = (
        {"kind": "forces", "body": "block", "forces": ["weight", "normal", "tension"]},
        {"kind": "forces", "body": "block", "forces": ["weight", "normal", "tension", "push"]},
    )
    back, front = _drawn(_BLOCKS, [], *blocks)
    assert {v["label"] for v in back["vectors"]} == {"m₁g", "N", "T"}
    assert {v["label"] for v in front["vectors"]} == {"m₂g", "N", "T", "F"}
    tension = next(v for v in back["vectors"] if v["label"] == "T")
    assert tension["dx"] > 0
    tension = next(v for v in front["vectors"] if v["label"] == "T")
    assert tension["dx"] < 0
    rough = _BLOCKS.replace("frictionless floor", "rough floor")
    with_friction = (
        {
            "kind": "forces",
            "body": "block",
            "forces": ["weight", "normal", "tension", "push", "friction"],
        },
    )
    back, front = _drawn(rough, [], *with_friction)
    assert "f" in {v["label"] for v in back["vectors"]}
    assert "f" in {v["label"] for v in front["vectors"]}


@pytest.mark.parametrize(
    "question",
    [
        # Over a pulley: the table rig's, never two blocks on a floor.
        "Two blocks of 4 kg and 6 kg are tied by a rope over a pulley at the edge of a table. "
        "A 50 N force pulls the 4 kg block. Draw the free-body diagram of each block.",
        # On a slope.
        "Two blocks are tied by a rope on a ramp. A force pulls the top block up the slope. "
        "Draw the free-body diagram of each block.",
        # Touching, no rope.
        "Two blocks of 4 kg and 6 kg sit side by side on a floor. A 50 N force pushes the "
        "4 kg block. Draw the free-body diagram of each block.",
    ],
)
def test_refused_pictures_joined_blocks_look_alikes(question: str) -> None:
    block = {"kind": "forces", "body": "block", "forces": ["weight", "normal", "tension", "push"]}
    assert _drawn(question, [], block) == []


@pytest.mark.parametrize(
    ("question", "block", "first", "last", "title"),
    [
        # n107, as the read wrote it: the axis from a bare "0".
        (
            _RESISTOR,
            {
                "kind": "relation",
                "law": "ohm",
                "values": {"resistance": "5 ohm"},
                "x": "voltage",
                "from": "0",
                "to": "10 V",
            },
            [0.0, 0.0],
            [10.0, 2.0],
            "I–V",
        ),
        # n101
        (
            _DECAY,
            {
                "kind": "relation",
                "law": "decay",
                "values": {"amount": "80 g", "half_life": "5 days", "time": "20 days"},
                "x": "time",
            },
            [0.0, 80.0],
            [20.0, 5.0],
            "m–t",
        ),
        # n107, read again with "x": "current" and its ends in volts: the ends say voltage.
        (
            _RESISTOR,
            {
                "kind": "relation",
                "law": "ohm",
                "values": {"resistance": "5 ohm"},
                "x": "current",
                "from": "0",
                "to": "10 V",
            },
            [0.0, 0.0],
            [10.0, 2.0],
            "I–V",
        ),
        # n131
        (
            _GAS,
            {
                "kind": "relation",
                "law": "boyle",
                "values": {"pressure": "100 kPa", "volume": "2 L", "volume2": "0.5 L"},
                "x": "volume",
                "from": "0.5 L",
                "to": "2 L",
            },
            [0.5, 400.0],
            [2.0, 100.0],
            "P–V",
        ),
    ],
)
def test_refused_pictures_a_law_s_curve(
    question: str, block: dict[str, Any], first: list[float], last: list[float], title: str
) -> None:
    (graph,) = _drawn(question, [], block)
    assert graph["type"] == "trajectory"
    assert graph["title"] == title
    assert graph["points"][0] == pytest.approx(first)
    assert graph["points"][-1] == pytest.approx(last)


@pytest.mark.parametrize(
    ("question", "block"),
    [
        # A resistance the question does not state.
        (
            _RESISTOR,
            {"kind": "relation", "law": "ohm", "values": {"resistance": "10 ohm"}, "to": "10 V"},
        ),
        # A filament lamp is no ohmic resistor.
        (
            "Draw the current-voltage graph for a 5 ohm filament lamp from 0 to 10 V.",
            {"kind": "relation", "law": "ohm", "values": {"resistance": "5 ohm"}, "to": "10 V"},
        ),
        # A gas at no constant temperature is no Boyle's law.
        (
            "A gas occupies 2 L at 100 kPa. It is heated to 4 L. Sketch the P-V graph.",
            {
                "kind": "relation",
                "law": "boyle",
                "values": {"pressure": "100 kPa", "volume": "2 L"},
            },
        ),
        # A second state that does not keep PV.
        (
            "At constant temperature a gas goes from 2 L at 100 kPa to 0.5 L at 300 kPa. "
            "Sketch the P-V graph.",
            {
                "kind": "relation",
                "law": "boyle",
                "values": {
                    "pressure": "100 kPa",
                    "volume": "2 L",
                    "pressure2": "300 kPa",
                    "volume2": "0.5 L",
                },
            },
        ),
        # No half-life in the words.
        (
            "A sample of 80 g decays to 5 g in 20 days. Draw the decay graph.",
            {
                "kind": "relation",
                "law": "decay",
                "values": {"amount": "80 g", "half_life": "5 days"},
            },
        ),
        # An axis end the question does not state.
        (
            _RESISTOR,
            {
                "kind": "relation",
                "law": "ohm",
                "values": {"resistance": "5 ohm"},
                "from": "0 V",
                "to": "12 V",
            },
        ),
    ],
)
def test_refused_pictures_a_law_s_curve_that_does_not_hold(
    question: str, block: dict[str, Any]
) -> None:
    assert _drawn(question, [], block) == []


def test_refused_pictures_a_changed_resistor_is_another_circuit() -> None:
    """Review of #2898: the 10 ohm the question brings in is no resistor of the 2/3/5 ohm
    block, on the request-free path too."""
    question = (
        "Resistors of 2, 3 and 5 ohm are in series across 20 V. If the 5 ohm resistor is "
        "changed to 10 ohm, find the new current. Draw the circuit."
    )
    assert _drawn(question, [], _SERIES_BLOCK) == []


def test_refused_pictures_a_lamp_beside_a_pair_is_another_circuit() -> None:
    """Review of #2898: the request-free reading reads the plain pair; the lamp is still
    there."""
    question = (
        "Resistors of 4 Ω and 6 Ω are in series with a lamp across 12 V. Find the current and "
        "draw the circuit."
    )
    block = {
        "kind": "circuit",
        "arrangement": "series",
        "supply": "12 V",
        "resistors": ["4 Ω", "6 Ω"],
    }
    assert _drawn(question, [], block) == []


def test_refused_pictures_a_motion_that_comes_almost_to_rest() -> None:
    """Review of #2898: "almost to rest" states no final speed."""
    for near in ("almost to rest", "close to rest", "nearly to a stop", "until it nearly stops"):
        question = _CAR.replace("uniformly to rest", near)
        assert _drawn(question, [], _CAR_STAGES) == [], near


_ROUGH_CRATES = (
    "Two crates tied together with a rope on the floor; the front crate is pulled. Show the "
    "forces acting on the crates."
)


@pytest.mark.parametrize(
    "question",
    [
        # Review of #2898: a pull at an angle, a block over the edge, a pull on the rope or
        # on the rear block.
        "Two blocks of 4 kg and 6 kg are tied by a light rope on a frictionless floor. A 50 N "
        "force at 30° to the horizontal pulls the 6 kg block. Draw the free-body diagram of "
        "each block.",
        "Two blocks are connected: a 3 kg block on a frictionless table is tied by a string to "
        "a 2 kg block hanging over the edge. Draw the free-body diagram of each block.",
        "Two blocks of 4 kg and 6 kg are tied by a light rope on a frictionless floor. A 50 N "
        "force pulls the rope between them. Draw the free-body diagram of each block.",
        "Two blocks of 4 kg and 6 kg are tied by a light rope on a frictionless floor. The rear "
        "block is pulled by a 50 N force. Draw the free-body diagram of each block.",
        # Round 2: a spring, pulls both ways, nothing pulling, an angle in words, an edge.
        "Two blocks of 4 kg and 6 kg are tied by a light rope on a frictionless floor. A 50 N "
        "force pulls the 6 kg block, and the 4 kg block is attached to a spring fixed to the "
        "wall. Draw the free-body diagram of each block.",
        "Two blocks of 4 kg and 6 kg are tied by a light rope on a frictionless floor. One is "
        "pulled to the right with 20 N and the other is pulled to the left with 10 N. Draw the "
        "free-body diagram of each block.",
        "Two blocks of 4 kg and 6 kg are tied by a rope and rest on a rough floor; nothing "
        "pulls them. Draw the free-body diagram of each block.",
        "Two blocks are tied by a light rope on a frictionless floor. A force F pulls the front "
        "block at an angle θ above the horizontal. Draw the free-body diagram of each block.",
        "Two blocks: a 3 kg block on a smooth table is tied by a string that passes over the "
        "edge of the table to a 2 kg block, which pulls it. Draw the free-body diagram of each "
        "block.",
    ],
)
def test_refused_pictures_joined_blocks_pulled_another_way(question: str) -> None:
    block = {"kind": "forces", "body": "block", "forces": ["weight", "normal", "tension", "push"]}
    drawn = _drawn(question, [], block)
    assert not any("joined to the other by a rope" in fence.get("alt", "") for fence in drawn)


def test_refused_pictures_joined_blocks_on_a_floor_not_said_smooth_rub() -> None:
    """Review of #2898: a pulled body on a real surface rubs unless the question calls it
    smooth, as one body does; a read without friction disagrees."""
    with_friction = {
        "kind": "forces",
        "body": "crate",
        "forces": ["weight", "normal", "tension", "push", "friction"],
    }
    back, front = _drawn(_ROUGH_CRATES, [], with_friction)
    assert "f" in {v["label"] for v in back["vectors"]}
    assert "f" in {v["label"] for v in front["vectors"]}
    without = {"kind": "forces", "body": "crate", "forces": ["weight", "normal", "tension", "push"]}
    assert _drawn(_ROUGH_CRATES, [], without) == []


def test_refused_pictures_joined_blocks_pull_read_as_tension() -> None:
    """Review of #2898: the vocabulary calls a pull tension; a read of n108 that names no push
    draws both blocks."""
    block = {"kind": "forces", "body": "block", "forces": ["weight", "normal", "tension"]}
    back, front = _drawn(_BLOCKS, [], block)
    assert {v["label"] for v in front["vectors"]} == {"m₂g", "N", "T", "F"}
    assert {v["label"] for v in back["vectors"]} == {"m₁g", "N", "T"}


def test_refused_pictures_joined_blocks_asked_in_words_carry_both_fences() -> None:
    """Review of #2898: the asked path (no solver answers n108) shows each block."""
    block = force_picture_block(_BLOCKS)
    assert block is not None and block.canonical_fence is not None
    fences = [block.canonical_fence, *block.canonical_fences]
    assert [fence["alt"].split(",")[0] for fence in fences] == [
        "The back block",
        "The front block",
    ]


def test_refused_pictures_the_relation_block_is_offered_only_when_asked() -> None:
    assert RELATION_VOCABULARY in _prompt(True)
    assert RELATION_VOCABULARY not in _prompt(False)


@pytest.mark.parametrize(
    ("question", "block"),
    [
        # Review of #2898: a second state the block leaves out.
        (
            "At constant temperature a gas goes from 2 L at 100 kPa to 0.5 L at 300 kPa. "
            "Sketch the P-V graph.",
            {
                "kind": "relation",
                "law": "boyle",
                "values": {"pressure": "100 kPa", "volume": "2 L"},
                "x": "volume",
            },
        ),
        # An amount the curve does not start from.
        (
            "A sample of 80 g decays to 5 g. Its half-life is 5 days. Draw the decay graph.",
            {
                "kind": "relation",
                "law": "decay",
                "values": {"amount": "5 g", "half_life": "5 days"},
            },
        ),
        # A cell's own line falls: V = E - Ir.
        (
            "A cell has an emf of 12 V and an internal resistance of 0.5 Ω. As the load "
            "changes, the current rises to 24 A. Draw the V-I graph.",
            {
                "kind": "relation",
                "law": "ohm",
                "values": {"resistance": "0.5 Ω"},
                "x": "current",
                "to": "24 A",
            },
        ),
        # Round 2: a non-ohmic part, by its hyphen.
        (
            "A non-ohmic component has a resistance of 5 Ω when 10 V is across it. Draw its "
            "I-V graph.",
            {
                "kind": "relation",
                "law": "ohm",
                "values": {"resistance": "5 Ω"},
                "to": "10 V",
            },
        ),
        # An axis whose stated start is its end.
        (
            _RESISTOR,
            {
                "kind": "relation",
                "law": "ohm",
                "values": {"resistance": "5 ohm"},
                "x": "voltage",
                "from": "10 V",
            },
        ),
    ],
)
def test_refused_pictures_a_law_s_curve_against_the_question(
    question: str, block: dict[str, Any]
) -> None:
    assert _drawn(question, [], block) == []


@pytest.mark.parametrize(
    "change",
    [
        "If the voltage is doubled, find the new current.",
        "If the 5 Ω resistor is removed, find the new current.",
        "The 5 Ω resistor is shorted out. Find the current.",
        "The 5 Ω resistor is replaced by a wire. Find the current.",
    ],
)
def test_refused_pictures_a_question_that_changes_the_circuit(change: str) -> None:
    """Review of #2898, round 2: the circuit reader's own reading is of the circuit as first
    set out, not the one asked about."""
    question = (
        f"Resistors of 2 Ω, 3 Ω and 5 Ω are in series across 20 V. {change} Draw the circuit."
    )
    assert _drawn(question, [], _SERIES_BLOCK) == []


@pytest.mark.parametrize(
    "question",
    [
        "A 6 Ω lamp and a 3 Ω resistor are connected in series to a 9 V battery. Find the "
        "current in the circuit. Draw the circuit with the lamp.",
        "Two lamps, 6 Ω and 3 Ω, are connected in series to a 9 V battery. Find the current. "
        "Draw the circuit.",
    ],
)
def test_refused_pictures_a_lamp_with_its_own_resistance_is_drawn(question: str) -> None:
    """Review of #2898, round 2: a lamp the question gives a resistance is one of the
    resistors (the base drew both)."""
    block = {
        "kind": "circuit",
        "arrangement": "series",
        "supply": "9 V",
        "resistors": ["6 Ω", "3 Ω"],
    }
    (circuit,) = _drawn(question, [], block)
    assert circuit["type"] == "circuit"


def test_refused_pictures_a_stop_near_a_place_still_ends_at_rest() -> None:
    """Review of #2898, round 2: "near the station" is a place, and "stops" still ends the
    stage at 0."""
    block = {
        "kind": "motion",
        "graphs": ["velocity"],
        "stages": [{"from": "30 m/s", "to": "0", "time": "20 s"}],
    }
    for question in (
        "A train travelling at 30 m/s near the station stops in 20 s. Draw the velocity-time "
        "graph.",
        "A train travelling at 30 m/s close to the platform stops in 20 s. Draw the "
        "velocity-time graph.",
    ):
        (graph,) = _drawn(question, [], block)
        assert graph["points"][-1] == [20.0, 0.0], question


def test_refused_pictures_joined_blocks_keep_the_question_s_names() -> None:
    """Review of #2898, round 2: "pulls m₁" makes m₁ the pulled front block."""
    question = (
        "Two blocks, m₁ = 4 kg and m₂ = 6 kg, are tied by a light rope on a frictionless floor. "
        "A 50 N force pulls m₁. Draw the free-body diagram of each block."
    )
    block = {"kind": "forces", "body": "block", "forces": ["weight", "normal", "tension", "push"]}
    back, front = _drawn(question, [], block)
    assert {v["label"] for v in front["vectors"]} == {"m₁g", "N", "T", "F"}
    assert {v["label"] for v in back["vectors"]} == {"m₂g", "N", "T"}


@pytest.mark.parametrize(
    ("question", "block", "first", "last", "y_label"),
    [
        # Round 2: an axis that starts at 0.5 V, not at 0.
        (
            "Draw the current-voltage graph for a 5 ohm resistor from 0.5 V to 10 V.",
            {
                "kind": "relation",
                "law": "ohm",
                "values": {"resistance": "5 ohm"},
                "x": "voltage",
                "from": "0.5V",
                "to": "10 V",
            },
            [0.5, 0.1],
            [10.0, 2.0],
            "I (A)",
        ),
        # A small current is drawn in µA, never a staircase of rounded amperes.
        (
            "Draw the current-voltage graph for a 1 MΩ resistor from 0 to 10 V.",
            {
                "kind": "relation",
                "law": "ohm",
                "values": {"resistance": "1 MΩ"},
                "x": "voltage",
                "to": "10 V",
            },
            [0.0, 0.0],
            [10.0, 10.0],
            "I (µA)",
        ),
    ],
)
def test_refused_pictures_a_law_s_axis(
    question: str, block: dict[str, Any], first: list[float], last: list[float], y_label: str
) -> None:
    (graph,) = _drawn(question, [], block)
    assert graph["points"][0] == pytest.approx(first)
    assert graph["points"][-1] == pytest.approx(last)
    assert graph["y_label"] == y_label


def test_refused_pictures_boyle_s_asked_state_is_on_the_axis() -> None:
    """Round 2: a state given by its pressure alone puts its volume on the axis."""
    question = (
        "A gas at 100 kPa occupies 2 L. At constant temperature it is compressed until its "
        "pressure is 400 kPa. Find the new volume and sketch the P-V graph."
    )
    block = {
        "kind": "relation",
        "law": "boyle",
        "values": {"pressure": "100 kPa", "volume": "2 L", "pressure2": "400 kPa"},
        "x": "volume",
    }
    (graph,) = _drawn(question, [], block)
    assert graph["x_min"] <= 0.5 and graph["x_max"] >= 2.0


@pytest.mark.parametrize(
    "request_text", ["Animate it against air resistance.", "Simulate it subject to drag."]
)
def test_the_visual_request_can_supply_a_force(request_text: str) -> None:
    base = "A ball is launched from level ground at 20 m/s at 30 degrees above horizontal. Find its range."
    block = {
        "kind": "scene",
        "scene": "projectile",
        "values": {"speed": "20 m/s", "angle": "30 degrees"},
    }
    assert _drawn(base, [], block)
    question = base + " " + request_text
    assert without_picture_requests(question) == question
    assert not _drawn(question, [], block)
