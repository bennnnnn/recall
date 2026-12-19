"""Live talk's spoken reply: the sentences it is cut into as it streams, the words each is
said in, and the clips made side by side and sent in order (``sentences``,
``spoken_reply``, ``speech_queue``)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.speech.live_turn import SpokenReply
from app.modules.speech.speech_queue import Clip, SpeechQueue
from app.services.spoken.sentences import SentenceSplitter
from app.services.spoken.spoken_reply import spoken


def _split(text: str, step: int = 3) -> list[str]:
    """``text`` streamed ``step`` characters at a time, as a model's tokens arrive."""
    splitter = SentenceSplitter()
    pieces: list[str] = []
    for at in range(0, len(text), step):
        pieces += splitter.feed(text[at : at + step])
    return pieces + splitter.flush()


@pytest.mark.parametrize("step", [1, 3, 7, 1000])
@pytest.mark.parametrize(
    "text, pieces",
    [
        ("Sure! It is Canberra.", ["Sure!", "It is Canberra."]),
        # A decimal point, an abbreviation and a web address end nothing.
        (
            "It is 3.5 times faster, e.g. Dr. Smith walks. See example.com now.",
            ["It is 3.5 times faster, e.g. Dr. Smith walks.", "See example.com now."],
        ),
        # A stop before a word in lower case ("p.m. today") ends nothing either.
        ("Come at 5 p.m. today. Then rest.", ["Come at 5 p.m. today.", "Then rest."]),
        # An initial is no sentence.
        ("J. K. Rowling wrote it. Yes.", ["J. K. Rowling wrote it.", "Yes."]),
        # A list's number ends nothing; each line ends a piece.
        ("Steps:\n1. Mix it.\n2. Bake it.", ["Steps:", "1. Mix it.", "2. Bake it."]),
        # Units and a speed are one sentence.
        ("Speed is 45 km/h. Done.", ["Speed is 45 km/h.", "Done."]),
        # Maths between dollars is never cut; money is no maths.
        ("Solve $x = 4.5$ now. It costs $5. Ok.", ["Solve $x = 4.5$ now.", "It costs $5.", "Ok."]),
        # Display maths' "$$" is one mark: a full stop inside it cuts nothing.
        ("So $$a = 1. b = 2$$ fine. Next.", ["So $$a = 1. b = 2$$ fine.", "Next."]),
        # Display maths on its own lines stays one piece: cut at its newlines, the voice
        # said "$$" and "\\frac{1}{2}" raw.
        ("It is:\n$$\nx = 1\n$$\nDone.", ["It is:", "$$ x = 1 $$", "Done."]),
        ("It is:\n\\[\ny = 3\n\\]\nDone.", ["It is:", "\\[ y = 3 \\]", "Done."]),
        # Ethiopic and Devanagari stops.
        ("ሰላም። እንዴት ነህ? ठीक है।", ["ሰላም።", "እንዴት ነህ?", "ठीक है।"]),
    ],
)
def test_sentence_splitter_cuts_whole_sentences(text: str, pieces: list[str], step: int) -> None:
    assert _split(text, step) == pieces


def test_sentence_splitter_cuts_the_first_long_sentence_at_a_clause() -> None:
    """The reply's first piece ends at a clause once it is long enough, so the first audio
    starts sooner; later pieces wait for their stop."""
    text = (
        "The speed of the train, which leaves at noon and travels quite far, is high. "
        "Later, it slows down."
    )
    assert _split(text) == [
        "The speed of the train, which leaves at noon and travels quite far,",
        "is high.",
        "Later, it slows down.",
    ]


def test_sentence_splitter_leaves_out_code_and_tables_but_says_the_answer_card() -> None:
    text = (
        "Here it is:\n```python\nx = 1.5\n```\n| a | b |\n|---|---|\n"
        "$12 \\times 15$\n\n```answer\nverified: true\n180\n```\nWant another?"
    )
    assert _split(text) == ["Here it is:", "$12 \\times 15$", "\\(180\\).", "Want another?"]


def test_sentence_splitter_keeps_an_unfinished_sentence_until_the_end() -> None:
    splitter = SentenceSplitter()
    assert splitter.feed("It is Canberra.") == []
    assert splitter.feed(" And") == ["It is Canberra."]
    assert splitter.flush() == ["And"]


@pytest.mark.parametrize(
    "piece, language, said",
    [
        (
            "The bus goes **180 km** in 4 hours, so its speed is 45 km/h.",
            "en",
            "The bus goes 180 kilometres in 4 hours, so its speed is 45 kilometres per hour.",
        ),
        ("It falls at 9.8 m/s².", "en", "It falls at 9.8 metres per second squared."),
        (
            "Area $= \\frac{1}{2} \\times 6$ cm².",
            "en",
            "Area equals 1 over 2 times 6 square centimetres.",
        ),
        ("$x^2 + 3 = 7$", "en", "x squared plus 3 equals 7"),
        ("It is 20% off, 5 - 3 = 2.", "en", "It is 20 percent off, 5 minus 3 equals 2."),
        ("It costs $5 and $10.", "en", "It costs $5 and $10."),
        ("- **Step 1:** see [the docs](https://x.com) 🎉", "en", "Step 1: see the docs"),
        ("## Answer", "en", "Answer"),
        ("\\(45\\,\\mathrm{km/h}\\).", "en", "45 kilometres per hour."),
        # Another language keeps its signs and units: its own voice says them.
        ("La velocidad es **45 km/h**.", "es", "La velocidad es 45 km/h."),
        ("$\\frac{a+b}{2}$", "ru", "(a+b)/2"),
        # A command is read whole: \\left is never \\le ("is at most ft"), \\sin is said, and a
        # root inside a fraction folds (review of #3111).
        ("$\\left(x + 1\\right)^{2}$", "en", "(x plus 1) squared"),
        ("$\\sin\\left(x\\right)$", "en", "sin (x)"),
        ("$\\frac{\\sqrt{3}}{2}$", "en", "(the square root of (3)) over 2"),
        ("\\(v = 20\\ \\text{m/s}\\)", "en", "v equals 20 metres per second"),
        ("$x \\to \\infty$", "en", "x to infinity"),
        ("$30^\\circ$", "es", "30°"),
        # A slash between numbers is a fraction, never a date's nor "24/7".
        ("Open 24/7.", "en", "Open twenty-four seven."),
        ("Due 12/25/2026.", "en", "Due 12/25/2026."),
        ("Take 3/4 cup.", "en", "Take 3 over 4 cup."),
    ],
)
def test_spoken_says_maths_and_units_as_words(piece: str, language: str, said: str) -> None:
    assert spoken(piece, language) == said


async def test_speech_queue_sends_clips_in_order_when_they_finish_out_of_order() -> None:
    """The second clip is made first; the first still goes out first."""
    gates = {"one": asyncio.Event(), "two": asyncio.Event()}
    sent: list[Clip] = []

    async def synthesize(text: str) -> tuple[bytes, str] | None:
        await gates[text].wait()
        return text.encode(), "audio/mpeg"

    async def send(clip: Clip) -> None:
        sent.append(clip)

    queue = SpeechQueue(synthesize, send, parallel=2)
    queue.add("one")
    queue.add("two")
    gates["two"].set()
    await asyncio.sleep(0.01)
    assert sent == []
    gates["one"].set()
    await queue.finish()
    assert [(clip.seq, clip.text) for clip in sent] == [(0, "one"), (1, "two")]
    assert queue.first_sent_at is not None


async def test_speech_queue_skips_a_clip_no_engine_made() -> None:
    sent: list[str] = []

    async def synthesize(text: str) -> tuple[bytes, str] | None:
        if text == "bad":
            return None
        return b"x", "audio/wav"

    async def send(clip: Clip) -> None:
        sent.append(f"{clip.seq}:{clip.text}")

    queue = SpeechQueue(synthesize, send)
    for text in ("a", "bad", "b"):
        queue.add(text)
    await queue.finish()
    assert sent == ["0:a", "1:b"]


async def test_speech_queue_cancel_stops_clips_in_flight_and_sends_nothing_more() -> None:
    started: list[str] = []
    cancelled: list[str] = []
    sent: list[str] = []

    async def synthesize(text: str) -> tuple[bytes, str] | None:
        started.append(text)
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.append(text)
            raise
        return b"x", "audio/wav"

    async def send(clip: Clip) -> None:
        sent.append(clip.text)

    queue = SpeechQueue(synthesize, send, parallel=3)
    for text in ("a", "b", "c"):
        queue.add(text)
    await asyncio.sleep(0.01)
    await queue.cancel()
    queue.add("d")
    await asyncio.sleep(0.01)
    assert sorted(cancelled) == ["a", "b", "c"]
    assert sent == []
    assert "d" not in started


async def test_speech_queue_makes_at_most_parallel_clips_at_once() -> None:
    running = 0
    peak = 0

    async def synthesize(text: str) -> tuple[bytes, str] | None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        return b"x", "audio/wav"

    async def send(clip: Clip) -> None:
        return None

    queue = SpeechQueue(synthesize, send, parallel=2)
    for index in range(6):
        queue.add(str(index))
    await queue.finish()
    assert peak == 2
    assert queue.sent == 6


@pytest.mark.parametrize("lang", ["answer", "result", "final"])
def test_a_cards_header_lines_are_not_said(lang: str) -> None:
    """A chemistry card's "notation: chemistry" was read aloud, and a result or final card
    was dropped as code (review of #3111)."""
    text = f"Here it is:\n\n```{lang}\nverified: true\nnotation: chemistry\nNaCl\n```\nDone."
    assert _split(text) == ["Here it is:", "\\(NaCl\\).", "Done."]


async def test_a_cut_made_while_the_voice_was_being_charged_is_given_back() -> None:
    """The interrupt landed during the charge's Redis write, found no refund yet, and the
    whole reply's voice stayed charged (review of #3111)."""
    reply = object.__new__(SpokenReply)
    reply.over = False
    reply.seconds = 30.0
    reply._cut_at = None
    reply._charged = 0.0
    reply._refund = None
    reply.queue = SimpleNamespace(first_sent_at=100.0, cancel=AsyncMock())  # type: ignore[assignment]
    reply._cut_at = 104.0  # the cut, before ``charged`` ran
    given: list[float] = []

    async def refund(seconds: float) -> None:
        given.append(seconds)

    await reply.charged(30.0, refund)
    assert given == [pytest.approx(26.0)]
    await reply.cut()
    assert given == [pytest.approx(26.0)]  # never twice
