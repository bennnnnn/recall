"""Pictures a physics student asked to see: a concave mirror's image, real or virtual, a
lens's virtual image, a circuit with a resistor in series with a parallel pair, and a
floating body's weight and upthrust (STEM round, 2026-12-03: each came back "I couldn't draw
this diagram"). Each case is a turn's words and the block the read wrote for it; each
look-alike a picture that must stay undrawn. Split from #2782.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.physics.scene_drawing.build import physics_fences
from app.modules.physics.scene_drawing.figure_read import normalized, problem_text

_LENS = (
    "A converging lens has a focal length of 10 cm. A 4 cm tall object is placed 30 cm from "
    "it. (a) Where is the image? (b) What is the magnification? (c) How tall is the image?"
)
_MIRROR = (
    "An object is placed 25 cm in front of a concave mirror of focal length 15 cm. (a) Find "
    "the image distance. (b) Find the magnification. (c) Is the image real or virtual, "
    "upright or inverted?"
)
_SERIES = {"kind": "circuit", "arrangement": "series", "supply": "6 V", "resistors": ["2 Ω", "4 Ω"]}


def _drawn(question: str, earlier: list[str], *blocks: dict[str, Any]) -> list[dict[str, Any]]:
    """The pictures the figure read's blocks draw, as ``draw_physics_figure`` builds them."""
    fences = physics_fences(
        [json.dumps(normalized(block)) for block in blocks],
        [problem_text(question, earlier), question],
        None,
        True,
        True,
    )
    return [json.loads(fence.split("\n", 1)[1].rsplit("```", 1)[0]) for fence in fences]


def test_a_mixed_circuit_described_as_series_draws_nothing() -> None:
    question = (
        "Draw the circuit: a 6 Ω and a 3 Ω resistor are in parallel, and that pair is in "
        "series with a 4 Ω resistor across a 12 V battery. What is the current from the battery?"
    )
    block = {"kind": "circuit", "arrangement": "series", "supply": "12 V",
             "resistors": ["6 Ω", "3 Ω", "4 Ω"]}  # fmt: skip
    assert _drawn(question, [], block) == []


def test_a_lens_read_as_its_image_height_is_drawn() -> None:
    block = {"kind": "lens", "focal_length": "10 cm", "object_distance": "30 cm",
             "object_height": "4 cm"}  # fmt: skip
    (spec,) = _drawn("show the ray diagram", [_LENS], block)
    assert spec["optics"]["element"] == "converging_lens"
    assert spec["optics"]["image"]["label"] == "dᵢ = 15 cm"


def test_a_concave_mirror_follow_up_is_drawn() -> None:
    block = {"kind": "concave_mirror", "focal_length": "15 cm", "object_distance": "25 cm"}
    (spec,) = _drawn("show the ray diagram for that mirror", [_MIRROR], block)
    assert spec["optics"]["element"] == "concave_mirror"
    assert spec["optics"]["image"]["label"] == "dᵢ = 37.50 cm"


@pytest.mark.parametrize(
    "question",
    [
        "An object is placed 25 cm in front of a convex mirror of focal length 15 cm. "
        "Where is the image?",
        # Review of #2782: a convex mirror the reader does read; the guard refuses it.
        "An object is placed 25 cm in front of a convex mirror of focal length 15 cm. "
        "Where is the image and what is the magnification?",
        "An object is placed 25 cm in front of a converging lens of focal length 15 cm. "
        "Where is the image?",
    ],
)
def test_a_concave_mirror_block_draws_no_other_element(question: str) -> None:
    block = {"kind": "concave_mirror", "focal_length": "15 cm", "object_distance": "25 cm"}
    assert _drawn(question, [], block) == []


def test_a_lens_block_draws_no_mirror() -> None:
    block = {"kind": "lens", "focal_length": "15 cm", "object_distance": "25 cm"}
    assert _drawn("show the ray diagram", [_MIRROR], block) == []


def test_a_lens_scene_never_agrees_with_a_mirror_reading() -> None:
    """The lens guard refuses a mirror's words first; the claim check holds a lens to a
    reading with no mirror on its own too."""
    from app.modules.physics.scene_drawing.describe import _claims_agree, _Scene

    lens = _Scene(kind="scene", scene="lens")
    assert _claims_agree(lens, {}, {"focal_length": 15.0}, {})
    assert not _claims_agree(lens, {}, {"focal_length": 15.0, "mirror": 1.0}, {})
    mirror = _Scene(kind="scene", scene="concave_mirror")
    assert _claims_agree(mirror, {}, {"focal_length": 15.0}, {})
    assert not _claims_agree(mirror, {}, {"diverging": 1.0}, {})


@pytest.mark.parametrize(
    ("question", "element", "image_x"),
    [
        (
            "Show the ray diagram for an object 8 cm from a converging lens of focal length "
            "12 cm, and find where the image is.",
            "converging_lens",
            -24.0,
        ),
        (
            "Show the ray diagram for an object 10 cm in front of a concave mirror of focal "
            "length 15 cm.",
            "concave_mirror",
            30.0,
        ),
    ],
)
def test_an_object_inside_f_draws_its_virtual_upright_image(
    question: str, element: str, image_x: float
) -> None:
    name = "lens" if element == "converging_lens" else "concave_mirror"
    focal = "12 cm" if name == "lens" else "15 cm"
    distance = "8 cm" if name == "lens" else "10 cm"
    block = {"kind": name, "focal_length": focal, "object_distance": distance}
    (spec,) = _drawn(question, [], block)
    image = spec["optics"]["image"]
    assert spec["optics"]["element"] == element
    assert image["virtual"] is True and image["height"] > spec["optics"]["object"]["height"] > 0
    assert image["x"] == pytest.approx(image_x)
    # The magnification: image height over object height is image distance over object's.
    u = float(distance.split()[0])
    height = spec["optics"]["object"]["height"]
    assert image["height"] / height == pytest.approx(abs(image["x"]) / u)
    rays = spec["optics"]["rays"]
    # Each dashed ray is traced back to the image's tip (review of #2782).
    dashed = [ray["points"] for ray in rays if ray.get("virtual")]
    assert len(dashed) == 2
    assert all(points[-1] == pytest.approx([image["x"], image["height"]]) for points in dashed)
    # The ray in parallel to the axis leaves through the focus: +f past a lens, -f in front
    # of a mirror.
    (parallel,) = [
        ray["points"] for ray in rays if not ray.get("virtual") and ray["points"][1][1] != 0.0
    ]
    (x0, y0), (x1, y1) = parallel[1], parallel[2]
    assert parallel[0][1] == y0
    crossing = x0 - y0 * (x1 - x0) / (y1 - y0)
    focal_cm = float(focal.split()[0])
    assert crossing == pytest.approx(focal_cm if name == "lens" else -focal_cm)


def test_a_floating_ship_draws_its_weight_and_upthrust() -> None:
    earlier = ["Why does a steel ship float when a steel bolt sinks?"]
    block = {"kind": "forces", "body": "ship", "forces": ["weight", "upthrust"]}
    (spec,) = _drawn("can you draw the forces on the floating ship", earlier, block)
    assert sorted(vector["label"] for vector in spec["vectors"]) == ["U", "mg"]
    assert spec["solids"][0]["kind"] == "fluid"


@pytest.mark.parametrize(
    ("question", "body", "forces"),
    [
        # Held under by a string: a third force.
        ("A cork floats but is held under water by a string. Draw the forces on the cork.",
         "cork", ["weight", "upthrust"]),
        # The bolt sinks: the ship floats, the bolt does not.
        ("Why does a steel ship float when a steel bolt sinks? Draw the forces on the bolt.",
         "bolt", ["weight", "upthrust"]),
        # A force beside the two.
        ("Draw the forces on the floating boat.", "boat", ["weight", "upthrust", "drag"]),
        # Review of #2782: it says it sinks; a balloon floats in air, not water; a push.
        ("Does the steel bolt float? No, it sinks. Draw the forces on the bolt.",
         "bolt", ["weight", "upthrust"]),
        ("A helium balloon floats in the air. Draw the forces on the balloon.",
         "balloon", ["weight", "upthrust"]),
        ("A floating log is pushed down by a hand. Draw the forces on the log.",
         "log", ["weight", "upthrust"]),
        # Review of #2782, round 2: "doesn't float", "can't float", and one body's "floats"
        # given to the next.
        ("Why doesn't a steel block float? Draw the forces on the block.",
         "block", ["weight", "upthrust"]),
        ("Why can't a solid steel block float in water?", "block", ["weight", "upthrust"]),
        ("A cork floats but a stone dropped in water goes to the bottom. Draw the forces on "
         "the stone.", "stone", ["weight", "upthrust"]),
    ],
)  # fmt: skip
def test_a_body_the_water_does_not_hold_up_alone_draws_no_floating_picture(
    question: str, body: str, forces: list[str]
) -> None:
    block = {"kind": "forces", "body": body, "forces": forces}
    assert _drawn(question, [], block) == []


def test_a_concave_mirror_read_as_its_image_height_is_drawn() -> None:
    """Review of #2782: the reader reads the image's height with no mirror flag."""
    problem = (
        "A 4 cm tall object is placed 25 cm in front of a concave mirror of focal length 15 "
        "cm. (a) Where is the image? (b) How tall is the image?"
    )
    block = {"kind": "concave_mirror", "focal_length": "15 cm", "object_distance": "25 cm",
             "object_height": "4 cm"}  # fmt: skip
    (spec,) = _drawn("show the ray diagram", [problem], block)
    assert spec["optics"]["element"] == "concave_mirror"


@pytest.mark.parametrize("mirror", ["concave shaving mirror", "concave spherical mirror"])
def test_a_concave_mirror_named_with_another_word_is_drawn(mirror: str) -> None:
    question = (
        f"An object is placed 25 cm in front of a {mirror} of focal length 15 cm. "
        "Where is the image?"
    )
    block = {"kind": "concave_mirror", "focal_length": "15 cm", "object_distance": "25 cm"}
    (spec,) = _drawn(question, [], block)
    assert spec["optics"]["element"] == "concave_mirror"


@pytest.mark.parametrize(
    ("question", "earlier", "block"),
    [
        # Review of #2782, round 4: every resistance and voltage stated is the network's.
        ("what if the battery were 12 V? draw it",
         ["A 6 V battery is connected to a 2 Ω and a 4 Ω resistor in series. Find the "
          "voltage across each resistor."], _SERIES),
        ("A 6 V battery is connected to a 2 Ω and a 4 Ω resistor in series. Draw the circuit. "
         "How would the current change if the 4 Ω were replaced by an 8 Ω resistor?", [],
         _SERIES),
        ("Draw the circuit: a 2 Ω and a 4 Ω resistor in parallel connected to a 12 V battery. "
         "Find the current in each.", [],
         {"kind": "circuit", "arrangement": "parallel", "resistors": ["2 Ω", "4 Ω"]}),
    ],
)  # fmt: skip
def test_a_circuit_leaving_out_a_stated_value_draws_nothing(
    question: str, earlier: list[str], block: dict[str, Any]
) -> None:
    assert _drawn(question, earlier, block) == []


def test_a_concave_mirror_beside_a_lens_draws_nothing() -> None:
    question = (
        "A concave mirror of focal length 15 cm and a converging lens of focal length 10 cm "
        "face each other. An object is placed 25 cm in front of the mirror. Where is the image?"
    )
    block = {"kind": "concave_mirror", "focal_length": "15 cm", "object_distance": "25 cm"}
    assert _drawn(question, [], block) == []


@pytest.mark.parametrize(
    "question",
    [
        # Review of #2782, round 4: the commonest wordings of the question this picture is for.
        "Why does a steel ship float and not sink? Draw the forces on the ship.",
        "How can a heavy ship float without sinking? Draw the forces on the ship.",
    ],
)
def test_a_ship_said_not_to_sink_is_drawn_floating(question: str) -> None:
    block = {"kind": "forces", "body": "ship", "forces": ["weight", "upthrust"]}
    (spec,) = _drawn(question, [], block)
    assert sorted(vector["label"] for vector in spec["vectors"]) == ["U", "mg"]


@pytest.mark.parametrize(
    ("question", "body"),
    [
        ("A boat floats on a lake while a man stands in it. Draw the forces on the boat.", "boat"),
        ("A wooden block floats with a 50 g coin resting on top. Draw the forces on the block.",
         "block"),
    ],
)  # fmt: skip
def test_a_floating_body_carrying_a_load_draws_nothing(question: str, body: str) -> None:
    block = {"kind": "forces", "body": body, "forces": ["weight", "upthrust"]}
    assert _drawn(question, [], block) == []


@pytest.mark.parametrize(
    ("question", "earlier", "body"),
    [
        # Review of #2782: a sink or float word is read in the clause that names the body.
        ("A steel ship floats on water. Why doesn't the ship sink? Draw the forces on the ship.",
         [], "ship"),
        ("draw the forces on the floating ship",
         ["Why does a steel ship float when a steel bolt does not float?"], "ship"),
        ("A wooden block of mass 2 kg floats in water. Draw the forces on the block.", [],
         "block"),
    ],
)  # fmt: skip
def test_a_floating_body_is_read_in_its_own_clause(
    question: str, earlier: list[str], body: str
) -> None:
    block = {"kind": "forces", "body": body, "forces": ["weight", "upthrust"]}
    (spec,) = _drawn(question, earlier, block)
    assert sorted(vector["label"] for vector in spec["vectors"]) == ["U", "mg"]


def test_a_resistor_in_series_with_a_parallel_pair_is_drawn_so() -> None:
    question = (
        "A 6 Ω and a 3 Ω resistor are in parallel, and that pair is in series with a 4 Ω "
        "resistor across a 12 V battery. What is the current from the battery? Draw the "
        "circuit."
    )
    block = {"kind": "circuit", "arrangement": "series_parallel", "supply": "12 V",
             "resistors": ["6 Ω", "3 Ω", "4 Ω"]}  # fmt: skip
    (spec,) = _drawn(question, [], block)
    assert spec["type"] == "circuit"
    # Never three in series.
    assert _drawn(question, [], {**block, "arrangement": "series"}) == []


def test_a_circuit_drops_a_value_it_would_leave_out() -> None:
    """Review of #2820: the guard alone refuses the 8 Ω the network leaves out."""
    statement = (
        "A 6 V battery is connected to a 2 Ω and a 4 Ω resistor in series. Find the current."
    )
    (spec,) = _drawn(f"{statement} Draw the circuit.", [], _SERIES)
    assert spec["type"] == "circuit"
    swapped = f"{statement} What if the 4 Ω were replaced by an 8 Ω resistor? Draw the circuit."
    assert _drawn(swapped, [], _SERIES) == []


def test_a_total_resistance_reading_draws_the_stated_supply_s_circuit() -> None:
    """Review of #2820: the readers read only the total resistance, which carries no V."""
    question = (
        "Resistors of 2 Ω and 4 Ω are in parallel across a 12 V battery. (a) Find the total "
        "resistance. (b) Find the current in each resistor. Draw the circuit."
    )
    block = {"kind": "circuit", "arrangement": "parallel", "supply": "12 V",
             "resistors": ["2 Ω", "4 Ω"]}  # fmt: skip
    (spec,) = _drawn(question, [], block)
    assert spec["type"] == "circuit"


@pytest.mark.parametrize(
    ("question", "earlier", "body"),
    [
        # Review of #2820: a yes/no question only asks whether it floats.
        ("A block of mass 5 kg has a volume of 0.002 m³. Will the block float in water? Draw "
         "the forces on the block.", [], "block"),
        ("Does a steel block float in water? Draw the forces on the block.", [], "block"),
        # Another body floats.
        ("The ship weighs 5000 N. The cork floats. Draw the forces on the ship.", [], "ship"),
        ("The stone and the cork: which one floats? Draw the forces on the stone.", [], "stone"),
        # A curly apostrophe, as a phone sends it.
        ("Why doesn’t a steel block float? Draw the forces on the block.", [], "block"),
    ],
)  # fmt: skip
def test_a_body_not_said_to_float_draws_nothing(
    question: str, earlier: list[str], body: str
) -> None:
    block = {"kind": "forces", "body": body, "forces": ["weight", "upthrust"]}
    assert _drawn(question, earlier, block) == []


@pytest.mark.parametrize(
    ("question", "earlier"),
    [
        ("Why doesn't the ship sink? Draw the forces on the ship.", []),
        # An earlier turn typed without punctuation ends at its line.
        ("can you draw the forces on the floating ship",
         ["why does a steel ship float when a steel bolt sinks"]),
    ],
)  # fmt: skip
def test_a_ship_said_not_to_sink_floats(question: str, earlier: list[str]) -> None:
    block = {"kind": "forces", "body": "ship", "forces": ["weight", "upthrust"]}
    (spec,) = _drawn(question, earlier, block)
    assert sorted(vector["label"] for vector in spec["vectors"]) == ["U", "mg"]
