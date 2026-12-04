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
    ],
)  # fmt: skip
def test_an_earlier_problem_is_never_left_out_of_the_picture(
    question: str, earlier: list[str]
) -> None:
    assert _drawn(question, earlier, _NEW_BALL) == []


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


def test_a_follow_up_beside_an_unrelated_line_draws_its_problem() -> None:
    quiz = (
        "for the exercise i got 0.314 s, option b. but it says the check step is wrong?? confused"
    )
    (spec,) = _drawn(
        "can you animate it though? the pendulum",
        [quiz, _PENDULUM],
        {"kind": "pendulum", "length": "0.8 m"},
    )
    assert spec["type"] == "pendulum"


def test_a_bare_draw_it_never_gets_typical_values_over_a_problem() -> None:
    # The problem states its values: an illustration of the lens would be another picture.
    assert _drawn("show the ray diagram", [_LENS], {"kind": "illustration", "of": "lens"}) == []


def test_a_later_window_with_no_values_draws_no_illustration() -> None:
    """The message alone states no value, so its window alone would take typical values: a
    1 m pendulum under a 0.8 m one. Only the whole window may be illustrated, and it states
    the problem's values, so nothing is drawn."""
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
    assert any(ray.get("virtual") for ray in spec["optics"]["rays"])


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
        ("A tube open at one end is 0.6 m long. Draw its fundamental.", "closed_pipe",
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
