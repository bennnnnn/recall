"""A standing wave's ends, read once for the resonance law and the waves extractor alike.

"A standing wave forms in a pipe 0.6 m long closed at one end" was read by the extractor as
open at both ends, so 283 Hz was shown checked for 141.7 Hz (review of #2782): only the
literal "closed pipe" gave the quarter wave. Both now read ``catalog.waves.STANDING_ENDS``.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.catalog.waves import standing_mode_factor
from app.tests.modules.physics.support import answer_number

_SETTINGS = Settings(math_tools_enabled=True)


@pytest.mark.parametrize(
    ("question", "hertz"),
    [
        # Closed at one end: f_n = n v / 4L, odd n only.
        ("A standing wave forms in a pipe 0.6 m long closed at one end. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 141.67),
        ("A pipe 0.6 m long is closed at one end. The speed of sound is 340 m/s. Find the "
         "fundamental frequency.", 141.67),
        ("A closed pipe is 0.6 m long. The speed of sound is 340 m/s. What is its fundamental "
         "frequency?", 141.67),
        ("A standing wave forms in a closed pipe 0.6 m long. The speed of sound is 340 m/s. "
         "Find the frequency of the third harmonic.", 425.0),
        ("A standing wave forms in a 0.6 m pipe with one open end. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 141.67),
        ("A standing wave forms in a half-open pipe 0.6 m long. The speed of sound is 340 m/s. "
         "Find the fundamental frequency.", 141.67),
        # Both ends alike: f_n = n v / 2L.
        ("A standing wave forms in a pipe 0.6 m long open at both ends. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 283.33),
        ("An open pipe is 0.6 m long. The speed of sound is 340 m/s. Find the fundamental "
         "frequency.", 283.33),
        ("A standing wave on a string 0.6 m long fixed at both ends has a wave speed of "
         "340 m/s. Find the fundamental frequency.", 283.33),
        # A string free at one end is a quarter wave too.
        ("A standing wave on a string 0.6 m long fixed at one end and free at the other has a "
         "wave speed of 340 m/s. Find the fundamental frequency.", 141.67),
        # Review of #2819: ends named together are alike, whatever they are called.
        ("A standing wave forms in a 1.2 m long metal rod with free ends. The speed of sound "
         "in the rod is 5000 m/s. Find the fundamental frequency.", 2083.33),
        ("A standing wave forms in a 1.2 m long metal rod free at each end. The speed of "
         "sound in the rod is 5000 m/s. Find the fundamental frequency.", 2083.33),
        # A string with a pulley at its other end is still a node there (review of #2819).
        ("A standing wave forms on a string 1.2 m long fixed at one end that passes over a "
         "pulley at the other. The wave speed is 60 m/s. Find the fundamental frequency.",
         25.0),
        ("A standing wave forms in a closed-open pipe 0.6 m long. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 141.67),
        ("A standing wave forms in an open organ pipe 0.6 m long. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 283.33),
        ("A standing wave is set up on a 1.2 m wire. The wave speed is 240 m/s. Find the "
         "fundamental frequency.", 100.0),
    ],
)  # fmt: skip
def test_a_standing_wave_is_solved_with_its_own_ends(question: str, hertz: float) -> None:
    intent = extract_physics_intent(question)
    assert intent is not None and intent.physics_op == "resonance_frequency", question
    block = build_verified_physics_block(intent, _SETTINGS)
    assert block is not None and block.canonical_answer is not None, question
    assert answer_number(block.canonical_answer) == pytest.approx(hertz, rel=5e-3)


def test_a_closed_pipe_has_no_even_harmonic() -> None:
    question = (
        "A standing wave forms in a pipe 0.6 m long closed at one end. The speed of sound is "
        "340 m/s. Find the frequency of the second harmonic."
    )
    intent = extract_physics_intent(question)
    block = None if intent is None else build_verified_physics_block(intent, _SETTINGS)
    assert block is None or block.canonical_answer is None


@pytest.mark.parametrize(
    "question",
    [
        # Ends the words do not say.
        "A standing wave forms in a pipe 0.6 m long. The speed of sound is 340 m/s. Find the "
        "fundamental frequency.",
        # A rod clamped at its middle: alike ends with odd harmonics only, which the law
        # does not hold (review of #2819).
        "A standing wave forms in a 1.2 m long metal rod clamped at its middle. The speed of "
        "sound in the rod is 5000 m/s. Find the fundamental frequency.",
        # One end apart and both ends alike at once.
        "A standing wave forms in a pipe 0.6 m long closed at one end, with both ends "
        "polished. The speed of sound is 340 m/s. Find the fundamental frequency.",
    ],
)
def test_ends_the_words_do_not_settle_are_no_answer(question: str) -> None:
    intent = extract_physics_intent(question)
    if intent is not None and intent.physics_op == "resonance_frequency":
        block = build_verified_physics_block(intent, _SETTINGS)
        assert block is None or block.canonical_answer is None, question


@pytest.mark.parametrize(
    ("words", "factor"),
    [
        ("a pipe closed at one end", 4.0),
        ("a pipe open at one end", 4.0),
        ("a half-open pipe", 4.0),
        ("a pipe with one closed end", 4.0),
        ("a stopped pipe", 4.0),
        ("a string with one free end", 4.0),
        ("a string with the other end free", 4.0),
        ("a string fixed at one end and free at the other", 4.0),
        # A fixed, tied or clamped end alone is a node: a string over a pulley or on a
        # vibrator at its other end (review of #2819).
        ("a string fixed at one end that passes over a pulley at the other", 2.0),
        ("a string attached to a vibrator at one end and fixed at the other", 2.0),
        ("a string tied at one end", 2.0),
        ("a rod clamped at one end", None),
        ("a closed-open pipe", 4.0),
        ("a closed\u2013open tube", 4.0),
        ("a closed-closed pipe", 2.0),
        ("an open organ pipe", 2.0),
        ("an open-ended pipe", 2.0),
        ("a wire 0.6 m long", 2.0),
        ("a rope tied at both ends", 2.0),
        ("a rod free at both ends", 2.0),
        ("a rod with free ends", 2.0),
        ("a rod free at each end", 2.0),
        ("a pipe with closed ends", 2.0),
        ("a rod clamped at its middle with free ends", None),
        ("a pipe closed at both ends", 2.0),
        ("an open pipe", 2.0),
        ("a string fixed at both ends", 2.0),
        ("a pipe", None),
    ],
)
def test_the_ends_are_read_once(words: str, factor: float | None) -> None:
    assert standing_mode_factor(words) == factor
