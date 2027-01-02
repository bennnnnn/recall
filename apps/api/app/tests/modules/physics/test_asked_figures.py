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
_STRING = (
    "A guitar string 1.2 m long is fixed at both ends and the wave speed on it is 180 m/s. "
    "(a) What is the fundamental frequency? (b) What is the frequency of the third harmonic? "
    "(c) What is the wavelength of the third harmonic?"
)


def _drawn(question: str, earlier: list[str], *blocks: dict[str, Any]) -> list[dict[str, Any]]:
    fences = problem_fences([json.dumps(block) for block in blocks], question, earlier, True)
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


def test_a_bare_draw_it_never_gets_typical_values_over_a_problem() -> None:
    # The problem states its values: an illustration of the lens would be another picture.
    assert _drawn("show the ray diagram", [_LENS], {"kind": "illustration", "of": "lens"}) == []


def test_a_follow_up_with_no_values_draws_no_illustration() -> None:
    """The message alone states no value, so it alone would take typical values: a 1 m
    pendulum under a 0.8 m one. The problem states its values, so nothing is drawn."""
    block = {"kind": "illustration", "of": "pendulum"}
    assert _drawn("can you animate it though? the pendulum", [_PENDULUM], block) == []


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
    block = {"kind": "standing_wave", "holder": "string", "length": "1.2 m", "harmonics": [3]}
    question = "can you draw the third harmonic on the string?"
    assert problem_fences([json.dumps(block)], question, [_STRING], False) == []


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


@pytest.mark.parametrize("extra", [{}, {"g": "10 m/s²"}])
def test_implicit_gravity_unit_is_shared_with_fall_scenes(extra: dict[str, str]) -> None:
    question = "A ball is dropped from a height of 20 m. Find the time to ground. Use g=10."
    block = {"kind": "scene", "scene": "free_fall", "values": {"height": "20 m", **extra}}
    (scene,) = _drawn(question, [], block)
    assert scene["type"] == "projectile_motion"
    assert not _drawn(question.replace("g=10", "n=10"), [], block)


def test_animation_uses_the_stated_fall_and_does_not_answer_a_different_question() -> None:
    from app.modules.physics.extract import extract_physics_intent

    question = (
        "Animate a ball dropped from rest from 20 m above level ground. "
        "Ignore drag and use g = 10 m/s². Show its motion during the first second."
    )
    block = {"kind": "scene", "scene": "free_fall", "values": {"height": "20 m", "g": "10 m/s²"}}
    assert extract_physics_intent(question) is None
    (scene,) = _drawn(question, [], block)
    assert scene["type"] == "projectile_motion"
    path = scene["bodies"][0]["path"]
    assert path[0][1] - path[-1][1] == pytest.approx(5)
    for checkpoints in ("at 1 s and at 2 s", "at 2 s and at 1 s"):
        through_impact = question.replace(
            "Show its motion during the first second", f"Show its position {checkpoints}"
        )
        (full,) = _drawn(through_impact, [], block)
        full_path = full["bodies"][0]["path"]
        assert full_path[0][1] - full_path[-1][1] == pytest.approx(20)
    assert not _drawn(question.replace("first second", "first 5 seconds"), [], block)
    assert not _drawn(
        question.replace("Ignore drag", "Include significant air resistance"), [], block
    )
    assert not _drawn(question.replace("20 m", "30 m"), [], block)


def test_motion_question_keeps_the_pendulum_without_answering_with_its_period() -> None:
    from app.modules.physics.extract import extract_physics_intent

    question = (
        "Show a pendulum swinging in motion. Its length is 50 cm. "
        "It is released from a small angle. Where is its speed greatest?"
    )
    assert extract_physics_intent(question) is None
    (scene,) = _drawn(question, [], {"kind": "pendulum", "length": "50 cm"})
    assert scene["type"] == "pendulum"


def test_colliding_carts_accept_a_nested_sticking_flag_only_when_the_words_agree() -> None:
    question = (
        "Animate two carts on a level air track, showing before and after impact. "
        "A 2 kg cart moving right at 3 m/s sticks to a 1 kg cart initially at rest."
    )
    values = {"mass1": "2 kg", "mass2": "1 kg", "speed1": "3 m/s", "sticks": "true"}
    block = {"kind": "collision", "values": values}
    (scene,) = _drawn(question, [], block)
    assert scene["type"] == "collision"
    assert not _drawn(question, [], {**block, "sticks": False})
    assert not _drawn(question, [], {**block, "values": {**values, "mass1": "9 kg"}})


@pytest.mark.parametrize(
    ("question", "block"),
    [
        ("Animate a simple pendulum.", {"kind": "pendulum"}),
        (
            "Animate two carts sticking together.",
            {"kind": "scene", "scene": "collision", "values": {"sticks": True}},
        ),
    ],
)
def test_flat_and_nested_descriptions_reach_illustrations(
    question: str, block: dict[str, Any]
) -> None:
    (scene,) = _drawn(question, [], block)
    assert scene["title_key"] == "illustration"


@pytest.mark.parametrize("name", ["u", "v0", "initial velocity"])
def test_labelled_zero_at_rest(name: str) -> None:
    block = {"kind": "scene", "scene": "free_fall", "values": {"height": "20 m"}}
    text = (
        f"A ball is dropped from rest ({name} = 0) from a height of 20 m. Find the time to ground."
    )
    assert _drawn(text, [], block)
    assert not _drawn(text.replace(name + " =", "n ="), [], block)
    assert not _drawn(text.replace("= 0", "= 2"), [], block)


def test_release_uses_the_same_initial_speed_as_a_rest_statement() -> None:
    block = {"kind": "scene", "scene": "free_fall", "values": {"height": "20 m"}}
    text = "A ball is dropped. Given v0 = 0 and h0 = 20 m, how long until it hits?"
    assert _drawn(text, [], block)
    assert not _drawn(text.replace("v0 = 0", "v0 = 6"), [], block)
