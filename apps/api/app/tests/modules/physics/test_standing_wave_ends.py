"""A standing wave's ends, read once for the resonance law and the waves extractor alike, and
checked only when they are unmistakable.

"A standing wave forms in a pipe 0.6 m long closed at one end" was read by the extractor as
open at both ends, so 283 Hz was shown checked for 141.7 Hz (review of #2782). Every round of
phrases after it found a new wording, so the table is narrow (``catalog.waves.STANDING_ENDS``):
any other wording of an end gets no checked answer, and the model's own answer stands.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.catalog.waves import standing_mode_factor
from app.tests.modules.physics.support import answer_number

_SETTINGS = Settings(math_tools_enabled=True)


def _checked(question: str) -> str | None:
    intent = extract_physics_intent(question)
    if intent is None or intent.physics_op != "resonance_frequency":
        return None
    block = build_verified_physics_block(intent, _SETTINGS)
    return None if block is None else block.canonical_answer


@pytest.mark.parametrize(
    ("question", "hertz"),
    [
        # A pipe closed (or open) at one end: f_n = n v / 4L, odd n only.
        ("A standing wave forms in a pipe 0.6 m long closed at one end. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 141.67),
        ("A pipe 0.6 m long is closed at one end. The speed of sound is 340 m/s. Find the "
         "fundamental frequency.", 141.67),
        ("A standing wave forms in a pipe 0.6 m long closed at one end. The speed of sound is "
         "340 m/s. Find the frequency of the third harmonic.", 425.0),
        ("A standing wave forms in a tube 0.6 m long open at one end. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 141.67),
        ("A standing wave forms in a closed-open pipe 0.6 m long. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 141.67),
        ("A standing wave forms in a stopped pipe 0.6 m long. The speed of sound is 340 m/s. "
         "Find the fundamental frequency.", 141.67),
        ("A closed pipe is 0.6 m long. The speed of sound is 340 m/s. Find the fundamental "
         "frequency.", 141.67),
        # Both ends alike: f_n = n v / 2L.
        ("A standing wave forms in a pipe 0.6 m long open at both ends. The speed of sound is "
         "340 m/s. Find the fundamental frequency.", 283.33),
        ("A standing wave forms in a pipe 0.6 m long closed at both ends. The speed of sound "
         "is 340 m/s. Find the fundamental frequency.", 283.33),
        ("An open pipe is 0.6 m long. The speed of sound is 340 m/s. Find the fundamental "
         "frequency.", 283.33),
        ("An open organ pipe is 0.6 m long. The speed of sound is 340 m/s. Find the fundamental "
         "frequency.", 283.33),
        ("A standing wave on a string 0.6 m long fixed at both ends has a wave speed of "
         "340 m/s. Find the fundamental frequency.", 283.33),
        ("A standing wave is set up on a 1.2 m wire. The wave speed is 240 m/s. Find the "
         "fundamental frequency.", 100.0),
        ("A standing wave forms in a 1.2 m long metal rod with free ends. The speed of sound "
         "in the rod is 5000 m/s. Find the fundamental frequency.", 2083.33),
    ],
)  # fmt: skip
def test_unmistakable_ends_are_solved(question: str, hertz: float) -> None:
    answer = _checked(question)
    assert answer is not None, question
    assert answer_number(answer) == pytest.approx(hertz, rel=5e-3)


@pytest.mark.parametrize(
    "question",
    [
        # Each wording a round of phrases misread (reviews of #2819): no checked answer.
        "An organ pipe 0.6 m long has one of its ends closed. The speed of sound is 340 m/s. "
        "Find the fundamental frequency.",
        "A standing wave forms in a pipe 0.6 m long closed at one of its ends. The speed of "
        "sound is 340 m/s. Find the fundamental frequency.",
        "A standing wave on a string 0.6 m long fixed at one end, the other end being free. "
        "The wave speed is 340 m/s. Find the fundamental frequency.",
        "A standing wave forms on a string 0.6 m long. One end of the string is free. The wave "
        "speed is 340 m/s. Find the fundamental frequency.",
        "A guitar string is stopped at a fret so that its vibrating length is 0.5 m. Waves "
        "travel along it at 300 m/s. Find the fundamental frequency.",
        "A standing wave forms on a string 1.2 m long fixed at one end that passes over a "
        "pulley at the other. The wave speed is 60 m/s. Find the fundamental frequency.",
        "A standing wave forms in a half-open pipe 0.6 m long. The speed of sound is 340 m/s. "
        "Find the fundamental frequency.",
        "A standing wave forms in a 0.6 m pipe with one open end. The speed of sound is "
        "340 m/s. Find the fundamental frequency.",
        "A standing wave forms in a 1.2 m long metal rod clamped at its middle. The speed of "
        "sound in the rod is 5000 m/s. Find the fundamental frequency.",
        "A standing wave forms in a 1.2 m long metal rod free at each end. The speed of sound "
        "in the rod is 5000 m/s. Find the fundamental frequency.",
        # A pipe whose ends the words do not say.
        "A standing wave forms in a pipe 0.6 m long. The speed of sound is 340 m/s. Find the "
        "fundamental frequency.",
        # Two readings at once.
        "A standing wave forms in a pipe 0.6 m long closed at one end and open at both ends. "
        "The speed of sound is 340 m/s. Find the fundamental frequency.",
    ],
)
def test_any_other_wording_of_an_end_gets_no_checked_answer(question: str) -> None:
    assert _checked(question) is None, question


def test_a_closed_pipe_has_no_even_harmonic() -> None:
    question = (
        "A standing wave forms in a pipe 0.6 m long closed at one end. The speed of sound is "
        "340 m/s. Find the frequency of the second harmonic."
    )
    assert _checked(question) is None


@pytest.mark.parametrize(
    ("words", "factor"),
    [
        ("a pipe closed at one end", 4.0),
        ("a tube open at one end", 4.0),
        ("a closed-open pipe", 4.0),
        ("a closed–open tube", 4.0),
        ("a stopped pipe", 4.0),
        ("a pipe open at both ends", 2.0),
        ("a pipe closed at both ends", 2.0),
        ("an open-open pipe", 2.0),
        ("a closed-closed pipe", 2.0),
        ("an open pipe", 2.0),
        ("an open organ pipe", 2.0),
        # A textbook's bare "closed pipe" is closed at one end.
        ("a closed pipe", 4.0),
        ("a closed organ pipe", 4.0),
        ("a 0.5 m closed pipe", 4.0),
        ("a string fixed at both ends", 2.0),
        ("a wire clamped at both ends", 2.0),
        ("a string 0.6 m long", 2.0),
        ("a wire 0.6 m long", 2.0),
        ("a rod free at both ends", 2.0),
        ("a rod with free ends", 2.0),
        # A wording said of the wrong holder.
        ("a string closed at one end", None),
        ("a rod fixed at both ends", None),
        # Any other word about an end.
        ("a string fixed at one end", None),
        ("a string tied at both ends to two posts", None),
        ("a pipe", None),
        # A word before a bare "closed pipe" says more than the textbook's one closed end.
        ("a fully closed pipe", None),
        ("a completely closed tube", None),
        ("a half open pipe", None),
        ("a half open organ pipe", None),
        ("a fully open pipe", None),
        # At the start of the text.
        ("closed pipe of length 0.6 m", 4.0),
        ("open organ pipe, 0.6 m long", 2.0),
    ],
)
def test_the_ends_are_read_once(words: str, factor: float | None) -> None:
    assert standing_mode_factor(words) == factor
