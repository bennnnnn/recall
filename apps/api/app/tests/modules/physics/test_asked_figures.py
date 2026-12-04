"""Pictures a physics student asked to see, drawn from the figure read's block (STEM round,
2026-12-03: about 20 asked pictures came back "I couldn't draw this diagram", the read
naming the right kind and the server building nothing). Each case is a real turn's words
and the block the read wrote for it; each look-alike a picture that must stay undrawn."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences

_STONE = (
    "A stone is thrown horizontally at 12 m/s from the top of a 30 m cliff. How long is it "
    "in the air, how far from the base does it land, and how fast is it going when it lands?"
)
_BALL = (
    "Show me the path of a ball launched at 25 m/s at 60° above level ground — draw it and "
    "give the range and max height."
)
_PENDULUM = (
    "Show me a pendulum swinging: 0.8 m long, released from 10°. What's its period and its "
    "maximum speed?"
)
_LENS = (
    "A converging lens has a focal length of 10 cm. A 4 cm tall object is placed 30 cm from "
    "it. (a) Where is the image? (b) What is the magnification? (c) How tall is the image?"
)
_MIRROR = (
    "An object is placed 25 cm in front of a concave mirror of focal length 15 cm. (a) Find "
    "the image distance. (b) Find the magnification. (c) Is the image real or virtual, "
    "upright or inverted?"
)
_STRING = (
    "A guitar string 1.2 m long is fixed at both ends and the wave speed on it is 180 m/s. "
    "(a) What is the fundamental frequency? (b) What is the frequency of the third harmonic? "
    "(c) What is the wavelength of the third harmonic?"
)


def _drawn(question: str, earlier: list[str], *blocks: dict[str, Any]) -> list[dict[str, Any]]:
    from app.modules.physics.scene_drawing.figure_read import normalized

    fences = problem_fences(
        [json.dumps(normalized(block)) for block in blocks], question, earlier, True
    )
    return [json.loads(fence.split("\n", 1)[1].rsplit("```", 1)[0]) for fence in fences]


_NEW_BALL = {
    "kind": "scene",
    "scene": "projectile",
    "values": {"speed": "25 m/s", "angle": "60°"},
}


@pytest.mark.parametrize(
    ("question", "earlier"),
    [
        # An earlier problem is never left out: it may hold a condition the later lines
        # leave unsaid (review of #2782: an Earth path drawn for a ball on the Moon).
        (
            "ok now with 25 m/s at 60 degrees. draw it",
            ["On the Moon, a ball is thrown at 20 m/s at 30°. Find the range."],
        ),
        # Review of #2782, round 2: lines the readers leave unread still hold the problem
        # (another world, a cliff): a value of a kind the block uses is never passed.
        (
            "ok now with 25 m/s at 60 degrees. draw it",
            ["On the Moon, a ball is thrown at 20 m/s at 30°. range and max height pls"],
        ),
        (
            "ok now with 25 m/s at 60 degrees. draw it",
            ["A ball is thrown from the top of a 45 m cliff at 20 m/s at 30°. range and max "
             "height pls"],
        ),
        # p-a#13: so a new problem after another is drawn only when they check together.
        (
            "no i meant a new ball, 25 m/s at 60 degrees. range and max height pls, and draw it",
            [_STONE, _BALL],
        ),
        # Review of #2782, round 3: a line with no value may set the world.
        (
            "A ball is launched at 25 m/s at 60°. Find the range and draw it.",
            ["Imagine we're on Jupiter."],
        ),
    ],
)  # fmt: skip
def test_an_earlier_problem_is_never_left_out_of_the_picture(
    question: str, earlier: list[str]
) -> None:
    assert _drawn(question, earlier, _NEW_BALL) == []


def test_an_earlier_line_holding_the_body_is_never_left_out() -> None:
    """Review of #2782, round 3: a boat tied to the dock is no boat the water alone holds
    up, whichever line says so."""
    block = {"kind": "forces", "body": "boat", "forces": ["weight", "upthrust"]}
    earlier = ["A boat floats on a lake, tied to the dock by a rope."]
    assert _drawn("draw the forces on the floating boat", earlier, block) == []


def test_a_condition_in_a_request_to_see_is_kept() -> None:
    """Review of #2782, round 2: "Draw its path on the Moon." is the Moon's path."""
    block = {"kind": "scene", "scene": "projectile", "values": {"speed": "20 m/s", "angle": "30°"}}
    (spec,) = _drawn("A ball is kicked at 20 m/s at 30°. Draw its path on the Moon.", [], block)
    assert "12.35 s" in spec["alt"] or "213.8" in spec["alt"]
    assert (
        _drawn("A ball is kicked at 20 m/s at 30°. Draw its path with air drag.", [], block) == []
    )


@pytest.mark.parametrize(
    "question",
    [
        "can you draw a projectile launched at 20 m/s at 30 degrees?",
        "Can you show me the path of a ball kicked at 20 m/s at 30°?",
    ],
)
def test_a_request_in_one_question_is_its_own_setup(question: str) -> None:
    """Review of #2782: a one-sentence request with a "?" was left with no statement."""
    block = {"kind": "scene", "scene": "projectile", "values": {"speed": "20 m/s", "angle": "30°"}}
    (spec,) = _drawn(question, [], block)
    assert spec["type"] == "projectile_motion"


def test_a_follow_up_beside_a_line_with_other_values_draws_nothing() -> None:
    """p-a#80: a line no part of the problem is never told from one that is, so its value,
    which the picture does not show, draws nothing rather than another setting's picture
    (review of #2782, round 3)."""
    quiz = (
        "for the exercise i got 0.314 s, option b. but it says the check step is wrong?? confused"
    )
    block = {"kind": "pendulum", "length": "0.8 m"}
    assert _drawn("can you animate it though? the pendulum", [quiz, _PENDULUM], block) == []
    (spec,) = _drawn("can you animate it though? the pendulum", [_PENDULUM], block)
    assert spec["type"] == "pendulum"


def test_a_bare_draw_it_never_gets_typical_values_over_a_problem() -> None:
    # The problem states its values: an illustration of the lens would be another picture.
    assert _drawn("show the ray diagram", [_LENS], {"kind": "illustration", "of": "lens"}) == []


def test_a_follow_up_with_no_values_draws_no_illustration() -> None:
    """The message alone states no value, so it alone would take typical values: a 1 m
    pendulum under a 0.8 m one. The problem states its values, so nothing is drawn."""
    block = {"kind": "illustration", "of": "pendulum"}
    assert _drawn("can you animate it though? the pendulum", [_PENDULUM], block) == []


@pytest.mark.parametrize(
    ("question", "block"),
    [
        (
            "draw the circuit: a 6 V battery with a 2 Ω and a 4 Ω resistor in series. Find the "
            "current and the voltage across each resistor.",
            {"kind": "circuit", "arrangement": "series", "supply": "6 V",
             "resistors": ["2 Ω", "4 Ω"]},
        ),
        (
            "Draw the circuit: a 6 Ω and a 3 Ω resistor are in parallel, and that pair is in "
            "series with a 4 Ω resistor across a 12 V battery. (a) What is the total "
            "resistance? (b) What is the current from the battery? (c) What is the current "
            "through the 3 Ω resistor?",
            {"kind": "circuit", "arrangement": "series_parallel", "supply": "12 V",
             "resistors": ["6 Ω", "3 Ω", "4 Ω"]},
        ),
    ],
)  # fmt: skip
def test_a_circuit_asked_with_asks_the_readers_do_not_read_is_drawn(
    question: str, block: dict[str, Any]
) -> None:
    (spec,) = _drawn(question, [], block)
    assert spec["type"] == "circuit"
    assert spec["circuit"]["source"]["label"] == block["supply"]


def test_a_circuit_with_no_supply_asked_for_its_voltages_is_drawn() -> None:
    """Review of #2782: no supply, so only the resistance ask reads the network."""
    question = (
        "Draw the circuit: a 2 Ω and a 4 Ω resistor in series. Find the voltage across each "
        "resistor."
    )
    block = {"kind": "circuit", "arrangement": "series", "resistors": ["2 Ω", "4 Ω"]}
    (spec,) = _drawn(question, [], block)
    assert spec["type"] == "circuit"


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


def test_the_third_harmonic_on_the_string_is_drawn_from_its_length() -> None:
    block = {"kind": "standing_wave", "holder": "string", "length": "1.2 m", "harmonics": [3]}
    (spec,) = _drawn("can you draw the third harmonic on the string?", [_STRING], block)
    assert spec["type"] == "wave" and spec["wave"]["ends"] == ["fixed", "fixed"]
    assert [vector["label"] for vector in spec["vectors"]] == ["L = 1.2 m", "λ = 0.80 m"]


def test_harmonics_with_no_values_are_an_illustration() -> None:
    earlier = ["Why can a guitar string only form standing waves at certain frequencies?"]
    block = {"kind": "standing_wave", "holder": "string", "harmonics": [1, 2, 3]}
    specs = _drawn("can you draw the first three harmonics?", earlier, block)
    assert [spec["title_key"] for spec in specs] == ["illustration"] * 3
    assert all(not spec.get("vectors") for spec in specs)


@pytest.mark.parametrize(
    "block",
    [
        # A pipe is not the string the words name.
        {"kind": "standing_wave", "holder": "open_pipe", "length": "1.2 m", "harmonics": [3]},
        # A length the question does not state.
        {"kind": "standing_wave", "holder": "string", "length": "1.5 m", "harmonics": [3]},
        # No length beside a stated one: never typical values over the question's.
        {"kind": "standing_wave", "holder": "string", "harmonics": [3]},
    ],
)
def test_a_standing_wave_that_does_not_check_draws_nothing(block: dict[str, Any]) -> None:
    assert _drawn("can you draw it?", [_STRING], block) == []


def test_a_closed_pipe_has_no_even_harmonic() -> None:
    question = "A pipe 0.6 m long is closed at one end. Draw its second harmonic."
    block = {"kind": "standing_wave", "holder": "closed_pipe", "length": "0.6 m",
             "harmonics": [2]}  # fmt: skip
    assert _drawn(question, [], block) == []


@pytest.mark.parametrize(
    ("question", "holder", "ends", "wavelength"),
    [
        ("A pipe 0.6 m long is closed at one end. Draw its fundamental.", "closed_pipe",
         ["closed", "open"], "λ = 2.40 m"),
        # Review of #2782: one end open is the other closed.
        ("A pipe open at one end is 0.6 m long. Draw its fundamental.", "closed_pipe",
         ["closed", "open"], "λ = 2.40 m"),
        ("A pipe 0.6 m long is open at both ends. Draw its fundamental.", "open_pipe",
         ["open", "open"], "λ = 1.20 m"),
    ],
)  # fmt: skip
def test_a_pipe_is_drawn_with_its_own_ends(
    question: str, holder: str, ends: list[str], wavelength: str
) -> None:
    block = {"kind": "standing_wave", "holder": holder, "length": "0.6 m", "harmonics": [1]}
    (spec,) = _drawn(question, [], block)
    assert spec["wave"]["ends"] == ends
    # λ is marked only where it fits in the pipe: a closed pipe's 2.40 m is said in its alt.
    labels = [vector["label"] for vector in spec["vectors"]]
    assert wavelength in labels or wavelength.removeprefix("λ = ") in spec["alt"]


@pytest.mark.parametrize(
    ("question", "holder"),
    [
        ("A tube open at one end is 0.6 m long. Draw its fundamental.", "open_pipe"),
        # Review of #2782, round 3: the solver reads a tube that is no "pipe" as a string
        # free at one end, so no pipe is drawn of it.
        ("A tube open at one end is 0.6 m long. Draw its fundamental.", "closed_pipe"),
        ("A pipe 0.6 m long is closed at both ends. Draw its fundamental.", "closed_pipe"),
        # Review of #2782, round 2: a string free at one end is no string fixed at both.
        ("A string 0.6 m long is fixed at one end and free at the other. Draw the "
         "fundamental.", "string"),
    ],
)  # fmt: skip
def test_a_holder_the_words_do_not_hold_draws_nothing(question: str, holder: str) -> None:
    block = {"kind": "standing_wave", "holder": holder, "length": "0.6 m", "harmonics": [1]}
    assert _drawn(question, [], block) == []


def test_harmonics_are_held_to_the_question_s_parts_too() -> None:
    """Review of #2782, round 2: a length the parts state is no illustration's 1 m."""
    question = (
        "A guitar string is plucked. (a) Draw the first three harmonics. (b) If the string is "
        "0.65 m long and the wave speed is 130 m/s, what is the fundamental frequency?"
    )
    block = {"kind": "standing_wave", "holder": "string", "harmonics": [1, 2, 3]}
    assert _drawn(question, [], block) == []


@pytest.mark.parametrize(
    ("question", "earlier"),
    [
        # Review of #2782: a later window may not illustrate over the problem's 1.2 m.
        ("can you draw the third harmonic on the string?", [_STRING]),
        # Nor over a stated value of another kind.
        ("A guitar string vibrates at 440 Hz. Draw the third harmonic.", []),
    ],
)
def test_harmonics_over_stated_values_are_no_illustration(
    question: str, earlier: list[str]
) -> None:
    block = {"kind": "standing_wave", "holder": "string", "harmonics": [3]}
    assert _drawn(question, earlier, block) == []


def test_harmonics_are_drawn_only_when_asked_to_be_seen() -> None:
    from app.modules.physics.scene_drawing.figure_read import normalized

    block = {"kind": "standing_wave", "holder": "string", "length": "1.2 m", "harmonics": [3]}
    question = "can you draw the third harmonic on the string?"
    assert problem_fences([json.dumps(normalized(block))], question, [_STRING], False) == []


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
    ("question", "holder"),
    [
        # Review of #2782, round 3: a string free at one end, however the words put it.
        ("A string 0.6 m long has one end fixed and the other end free. Draw its "
         "fundamental.", "string"),
        ("A 0.6 m string with one free end. Draw its fundamental.", "string"),
        ("A 0.6 m string is fixed at one end and free at the other. Draw its fundamental.",
         "string"),
        # A pipe with one end open is closed at the other: never drawn open at both.
        ("A 0.6 m pipe has one open end. Draw its fundamental.", "open_pipe"),
        ("A half-open pipe is 0.6 m long. Draw its fundamental.", "open_pipe"),
        ("A 0.6 m pipe is open at its upper end. Draw its fundamental.", "open_pipe"),
        # A pipe closed at both ends, which the solver reads as open at both.
        ("A 0.6 m pipe is closed at both ends. Draw its fundamental.", "open_pipe"),
    ],
)  # fmt: skip
def test_ends_the_solver_reads_otherwise_draw_nothing(question: str, holder: str) -> None:
    block = {"kind": "standing_wave", "holder": holder, "length": "0.6 m", "harmonics": [1]}
    assert _drawn(question, [], block) == []


@pytest.mark.parametrize(
    ("question", "holder", "ends"),
    [
        ("A 0.6 m pipe is open at both ends. Draw its fundamental.", "open_pipe",
         ["open", "open"]),
        ("An open pipe is 0.6 m long. Draw its fundamental.", "open_pipe", ["open", "open"]),
        ("A 0.6 m pipe is closed at one end. Draw its fundamental.", "closed_pipe",
         ["closed", "open"]),
        ("A closed pipe is 0.6 m long. Draw its fundamental.", "closed_pipe",
         ["closed", "open"]),
        ("A string 0.6 m long is fixed at both ends. Draw its fundamental.", "string",
         ["fixed", "fixed"]),
    ],
)  # fmt: skip
def test_ends_the_solver_reads_alike_are_drawn(question: str, holder: str, ends: list[str]) -> None:
    block = {"kind": "standing_wave", "holder": holder, "length": "0.6 m", "harmonics": [1]}
    (spec,) = _drawn(question, [], block)
    assert spec["wave"]["ends"] == ends


def test_a_harmonic_the_words_do_not_name_draws_nothing() -> None:
    """Review of #2782: "the third harmonic" is never drawn as the second."""
    earlier = ["A string 1.2 m long is fixed at both ends."]
    question = "can you draw the third harmonic on the string?"
    block = {"kind": "standing_wave", "holder": "string", "length": "1.2 m", "harmonics": [2]}
    assert _drawn(question, earlier, block) == []
    (spec,) = _drawn(question, earlier, {**block, "harmonics": [3]})
    assert spec["type"] == "wave"
    listed = "Draw the 2nd and 3rd harmonics of a 1.2 m string fixed at both ends."
    assert len(_drawn(listed, [], {**block, "harmonics": [2, 3]})) == 2


_PENDULUM_BLOCK = {"kind": "pendulum", "length": "0.8 m"}
_LAUNCH_BLOCK = {
    "kind": "scene",
    "scene": "projectile",
    "values": {"speed": "20 m/s", "angle": "30°"},
}
_SERIES = {"kind": "circuit", "arrangement": "series", "supply": "6 V", "resistors": ["2 Ω", "4 Ω"]}


@pytest.mark.parametrize(
    ("question", "block"),
    [
        # Review of #2782, round 4: an asking sentence that holds more than its ask (a world,
        # a drag, a source's resistance) is never dropped for the picture.
        ("A 0.8 m pendulum is released from 10°. What is its period on Jupiter? Draw it.",
         _PENDULUM_BLOCK),
        ("A 0.8 m pendulum is released from 10°. What is its period on the Moon? Draw it.",
         _PENDULUM_BLOCK),
        ("A ball is kicked at 20 m/s at 30°. How far does it go on Jupiter? Draw it.",
         _LAUNCH_BLOCK),
        ("A ball is kicked at 20 m/s at 30°. What is the drag force on it? Draw its path.",
         _LAUNCH_BLOCK),
        ("Draw the circuit: a 6 V battery with a 2 Ω and a 4 Ω resistor in series. What is the "
         "power in each resistor if the battery has internal resistance?", _SERIES),
        # A condition in the statement: a lift falling freely is no swing on the ground.
        ("A 0.8 m pendulum is released from 10° in a lift falling freely. Draw it.",
         _PENDULUM_BLOCK),
    ],
)  # fmt: skip
def test_a_stated_condition_the_picture_leaves_out_draws_nothing(
    question: str, block: dict[str, Any]
) -> None:
    assert _drawn(question, [], block) == []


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


def test_a_circuit_no_one_asked_to_see_is_not_read_again() -> None:
    """Only a picture asked for reads its setup with the picture's own question."""
    from app.modules.physics.scene_drawing.figure_read import normalized

    question = (
        "A 6 V battery with a 2 Ω and a 4 Ω resistor in series. Find the current and the "
        "voltage across each resistor."
    )
    assert problem_fences([json.dumps(normalized(_SERIES))], question, [], False) == []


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


def test_the_harmonics_the_message_counts_are_drawn() -> None:
    """Review of #2782, round 4: the problem named the 1st and 3rd; the message asks for the
    first three."""
    block = {"kind": "standing_wave", "holder": "string", "length": "1.2 m",
             "harmonics": [1, 2, 3]}  # fmt: skip
    assert len(_drawn("can you draw the first three harmonics?", [_STRING], block)) == 3


@pytest.mark.parametrize(
    ("question", "harmonics"),
    [
        ("Draw the 2nd and 3rd harmonics on a guitar string.", [2, 3]),
        ("Draw the 3rd harmonic on a string fixed at both ends.", [3]),
    ],
)
def test_ordinals_are_no_stated_values(question: str, harmonics: list[int]) -> None:
    block = {"kind": "standing_wave", "holder": "string", "harmonics": harmonics}
    specs = _drawn(question, [], block)
    assert [spec["title_key"] for spec in specs] == ["illustration"] * len(harmonics)


def test_an_overtone_draws_nothing() -> None:
    block = {"kind": "standing_wave", "holder": "string", "length": "1.2 m", "harmonics": [3]}
    question = "Draw the third overtone of a guitar string 1.2 m long fixed at both ends."
    assert _drawn(question, [], block) == []
