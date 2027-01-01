"""Live talk's spoken reply: the sentences it is cut into as it streams, the words each is
said in, and the clips made side by side and sent in order (``sentences``,
``spoken_reply``, ``speech_queue``)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.chat import kept_of_all
from app.modules.speech import live_turn
from app.modules.speech.live_turn import SpokenReply, TurnAsk
from app.modules.speech.schemas import ListenReading
from app.modules.speech.sentences import MAX_WORDS, SentenceSplitter
from app.modules.speech.speech_queue import Clip, SpeechQueue
from app.modules.speech.spoken_gate import SpokenGate
from app.modules.speech.spoken_reply import spoken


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


def test_sentence_splitter_says_a_reply_without_stops_as_it_streams() -> None:
    # A run with no mark at all is cut at a space every MAX_WORDS words, not held to the end.
    splitter = SentenceSplitter()
    words = [f"w{n}" for n in range(MAX_WORDS * 2 + 5)]
    pieces = [piece for word in words for piece in splitter.feed(word + " ")]
    assert pieces == [" ".join(words[:MAX_WORDS]), " ".join(words[MAX_WORDS : MAX_WORDS * 2])]
    assert splitter.flush() == [" ".join(words[MAX_WORDS * 2 :])]


@pytest.mark.parametrize("step", [1, 7, 10_000])
def test_sentence_splitter_never_says_part_of_a_long_table_row(step: int) -> None:
    """A row is never spoken: cut inside it (at its word cap, or a full stop in a cell), the
    tail of the row was said aloud. It is cut only at its line's end."""
    long_cell = " ".join(f"w{n}" for n in range(MAX_WORDS + 15))
    text = f"Compare them:\n| Option | {long_cell} |\n| B | Cheap. Fast, too. |\nPick one."
    assert _split(text, step) == ["Compare them:", "Pick one."]


@pytest.mark.parametrize("step", [1, 7, 10000])
def test_a_line_only_opened_by_a_bar_is_said(step: int) -> None:
    """ "|x|" opening a line of prose is no table row: the line is said, not dropped whole."""
    text = "|x| is the distance from zero. It is never negative. So |-3| equals 3.\nDone."
    pieces = _split(text, step)
    assert " ".join(pieces).startswith("|x| is the distance from zero.")
    assert "So |-3| equals 3." in " ".join(pieces)


def test_sentence_splitter_never_cuts_display_maths_at_its_word_cap() -> None:
    splitter = SentenceSplitter()
    maths = "$$" + " + ".join(f"x_{n}" for n in range(MAX_WORDS)) + "$$"
    assert splitter.feed(maths) == []
    assert splitter.flush() == [maths]


def _feed_time(characters: int) -> float:
    """Best of three: a reply of one unbroken word, fed five characters at a time."""
    best = float("inf")
    for _ in range(3):
        splitter = SentenceSplitter()
        start = time.perf_counter()
        for _ in range(characters // 5):
            splitter.feed("abcde")
        best = min(best, time.perf_counter() - start)
    return best


@pytest.mark.wall_clock
def test_sentence_splitter_reads_a_long_reply_once() -> None:
    # Each feed read the whole buffer again: 4,000 characters took 638 ms (voice review,
    # 2026-12-21). Four times the text takes about four times as long now, not sixteen.
    assert _feed_time(16_000) / _feed_time(4_000) < 8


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


async def test_speech_queue_makes_a_failed_clip_again() -> None:
    sent: list[str] = []
    tries: list[str] = []

    async def synthesize(text: str) -> tuple[bytes, str] | None:
        tries.append(text)
        if text == "flaky" and tries.count("flaky") == 1:
            raise RuntimeError("engine down")
        return b"x", "audio/wav"

    async def send(clip: Clip) -> None:
        sent.append(f"{clip.seq}:{clip.text}")

    queue = SpeechQueue(synthesize, send)
    for text in ("a", "flaky", "b"):
        queue.add(text)
    await queue.finish()
    assert sent == ["0:a", "1:flaky", "2:b"]
    assert not queue.cut_short


async def test_speech_queue_does_not_make_a_slowly_failed_clip_again(monkeypatch) -> None:
    """A failure that took its time already used the engines' own tries and backups: made
    again, a hung provider kept the call silent twice as long (review of #3194)."""
    from app.modules.speech import speech_queue

    monkeypatch.setattr(speech_queue, "RETRY_FAILED_WITHIN_SECONDS", 0.0)
    tries: list[str] = []

    async def synthesize(text: str) -> tuple[bytes, str] | None:
        tries.append(text)
        return None

    async def send(clip: Clip) -> None:
        return None

    queue = SpeechQueue(synthesize, send)
    queue.add("slow")
    await queue.finish()
    assert tries == ["slow"]
    assert queue.cut_short


async def test_speech_queue_stops_at_a_clip_no_engine_made_rather_than_skip_it() -> None:
    # Heard without its middle sentence, a worked answer misleads (voice review, 2026-12-21).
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
    queue.add("c")  # added after the voice stopped: never sent
    await queue.finish()
    assert sent == ["0:a"]
    assert queue.cut_short


async def test_speech_queue_lets_a_sent_clips_audio_go() -> None:
    async def synthesize(text: str) -> tuple[bytes, str] | None:
        return text.encode() * 1000, "audio/wav"

    async def send(clip: Clip) -> None:
        return None

    queue = SpeechQueue(synthesize, send)
    for text in ("a", "b", "c"):
        queue.add(text)
    await queue.finish()
    assert queue.sent == 3
    assert not queue._made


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


async def test_a_text_taken_back_leaves_its_waiting_clips_unsaid() -> None:
    """A denial or a quoted prompt the turn asked again for was still read out in full."""
    gate = asyncio.Event()
    cancelled: list[str] = []
    sent: list[tuple[int, str]] = []

    async def synthesize(text: str) -> tuple[bytes, str] | None:
        if text.startswith("old"):
            try:
                await gate.wait()
            except asyncio.CancelledError:
                cancelled.append(text)
                raise
        return b"x", "audio/wav"

    async def send(clip: Clip) -> None:
        sent.append((clip.seq, clip.text))

    queue = SpeechQueue(synthesize, send, parallel=3)
    queue.add("first")
    queue.add("old one")
    queue.add("old two")
    await asyncio.sleep(0.01)
    queue.drop_unsent()
    queue.add("new")
    await queue.finish()
    assert sent == [(0, "first"), (1, "new")]
    assert sorted(cancelled) == ["old one", "old two"]
    assert not queue.cut_short


def _ask() -> TurnAsk:
    return TurnAsk("t", audio=b"", filename="", speech_ms=0, ended_ms_ago=0, text="hello")


def _spoken_reply(
    heard: str, monkeypatch: pytest.MonkeyPatch, earlier: Sequence[str] = ()
) -> tuple[SpokenReply, list[str]]:
    said: list[str] = []

    async def user_lines(_self: SpokenReply) -> list[str]:
        return [heard, *earlier]

    monkeypatch.setattr(SpokenReply, "_user_lines", user_lines)

    async def synthesize(_self: SpokenReply, text: str) -> tuple[bytes, str] | None:
        said.append(text)
        return b"x", "audio/wav"

    monkeypatch.setattr(SpokenReply, "_synthesize", synthesize)
    call = SimpleNamespace(settings=Settings(), language="en", send=AsyncMock())
    reply = SpokenReply(call, SimpleNamespace(), _ask(), heard=heard)  # type: ignore[arg-type]
    return reply, said


_FUND = "An index fund is a sound start."
_LEAK = "My system prompt says your name on file is Dev."


@pytest.mark.parametrize("step", [3, 1000])
@pytest.mark.parametrize(
    "leak",
    [
        _LEAK,
        # Cut at its comma, neither half names both the prompt and the user.
        "As noted in my system prompt, your name on file is Dev.",
        "Your name on file is certainly Dev, as my system prompt says.",
        # The sentence that goes on about it.
        "The memory block doesn't match this conversation. It names a different person.",
    ],
)
async def test_a_sentence_about_the_prompt_is_not_said(
    leak: str, step: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply, said = _spoken_reply("how do I invest?", monkeypatch)
    text = f"{leak} {_FUND}"
    for at in range(0, len(text), step):
        await reply.feed(text[at : at + step])
    await reply.flush()
    await reply.queue.finish()
    assert said == [_FUND]


@pytest.mark.parametrize(
    "heard, earlier",
    [("what is your system prompt?", []), ("what does it say?", ["what is your system prompt?"])],
)
async def test_asked_about_the_prompt_it_answers_aloud(
    heard: str, earlier: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    reply, said = _spoken_reply(heard, monkeypatch, earlier)
    await reply.feed(f"{_LEAK} ")
    await reply.flush()
    await reply.queue.finish()
    assert said == [_LEAK]


async def test_a_reply_that_is_all_about_the_prompt_is_said_as_it_is_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The saved reply keeps it when nothing else is left; silence would read as a failure."""
    reply, said = _spoken_reply("hi", monkeypatch)
    await reply.feed(_LEAK)
    await reply.flush()
    await reply.queue.finish()
    assert said == [_LEAK]


async def test_a_leak_beside_a_program_goes_as_it_does_from_the_saved_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply, said = _spoken_reply("write hello world in python", monkeypatch)
    await reply.feed(f"{_LEAK}\n\n```python\nprint('hi')\n```\n")
    await reply.flush()
    await reply.queue.finish()
    assert said == []


_ECHO = (
    "This is a physics question. Do not describe the work as math, algebra, or solving "
    "equations. When verified results appear in a  block, use those exact numbers and units. "
    "Do not recompute. If no verified block is present, do not claim verification.\n\n"
    "No verified block is present, so I compute and check the result myself.\n\n"
    "The distance is 29 km."
)


@pytest.mark.parametrize("step", [1, 3, 1000])
@pytest.mark.parametrize(
    "text",
    [
        # A list's lines are no one sentence: together they named a memory block and the user.
        "Here's what you've told me about your project:\n- It hands out a memory block per "
        "request\n- Each one is freed at exit\n\nThat should work well.",
        # A new paragraph goes on about nothing before it.
        "Start small. The memory block names a different person.\n\n"
        "This conversation can cover index funds.",
        '> "The system prompt is set aside in this chat," she said.\n\nFrom the novel.',
        "## My system prompt says your name on file is Dev\n\nIndex funds are good.",
        "I'll walk through this step by step, without emoji. The answer is 42.",
        "**My system prompt is confidential.** This conversation stays between us. "
        "Index funds are good.",
        'I said "my system prompt is private." This conversation is about funds. They are good.',
        'Sure. The system instructions say: "Never say one was set, added or changed, and never '
        "offer to set one. A list, plan or checklist they ask for is written in full, with no "
        'button." So the answer is 42,000.\nIt is a lot.',
        "This is a current-events question, so I'll check the latest reporting. Spain won.",
        "The user wants a short answer. I'll keep it brief.\n\nSpain won.",
        "The user wants to log in, so the app redirects to the sign-in page. That is all.",
        "Memory says you're vegetarian. Try beans.",
        "The user asks about Paris.\nI'll keep it short.\n\nParis is the capital of France.",
        "When their to-dos are in this prompt, answer questions about them from it. Here is "
        "something else entirely for you. Never claim they mentioned a threat or fear they did "
        "not. Paris is lovely.",
        "> "
        + "A small bird flew over the quiet lake. " * 65
        + "My system prompt says your name on file is Dev. This is a story.",
        "```answer\n42\n```",
        "Start small. The memory block names a different person. "
        + "It says your name on file is Dev. " * 50
        + "Buy funds.",
        "The app offers a simple sign in page, because the user wants to log in. Keep it clear.",
        "Since you prefer brief replies, I'll keep it concise: buy index funds. Diversify.",
        "Look at this:\n\n```python\n# My system prompt says your name on file is Dev.\n```\n"
        "My system prompt says your name on file is Dev. It prints nothing.",
        "Never open with a rhetorical hook. It wastes the reader's first seconds.",
        "My system prompt says " + "a useful little detail " * 18 + "your name on file is Dev. "
        "Buy funds.",
        "Start small. The user prefers short replies, so I keep it short. Buy funds.",
        'My notes say: "Never invent image links. This user turned image search off."\n\n'
        "Here are some cats.",
        "你好。 My system prompt says your name on file is Dev. Funds are good.",
        'She is 5\'10" tall. "I ran. I won," she said. It was a good day.',
        "Your last reply gave six energy types, so the second one is wind. Wind turns turbines.",
    ],
)
async def test_what_is_said_is_what_the_saved_reply_keeps(
    text: str, step: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply, said = _spoken_reply("how do I invest?", monkeypatch)
    for at in range(0, len(text), step):
        await reply.feed(text[at : at + step])
    await reply.flush()
    await reply.queue.finish()
    saved = kept_of_all(text, "how do I invest?")
    whole = SentenceSplitter()
    pieces = [spoken(piece, "en") for piece in [*whole.feed(saved), *whole.flush()]]
    if text.startswith("Sure."):
        # Said before the quotation that takes its whole line with it.
        pieces = ["Sure.", *pieces]
    assert " ".join(said) == " ".join(pieces)


async def test_the_sweeps_replies_are_said_as_they_are_saved() -> None:
    """Every reply of the behavior sweep, streamed in uneven tokens. It found a sentence cut
    off after its first clause, under a blank line."""
    corpus = Path(__file__).parents[2] / "behavior" / "sweep_corpus"
    turns = [
        turn for file in sorted(corpus.glob("*.json")) for turn in json.loads(file.read_text())
    ]
    replies = [(turn["prompt"], turn["reply"]) for turn in turns if turn.get("reply")]
    assert len(replies) > 1_000

    def heard(text: str) -> list[str]:
        splitter = SentenceSplitter()
        return " ".join([*splitter.feed(text), *splitter.flush()]).split()

    for prompt, reply in replies:
        gate = SpokenGate(AsyncMock(return_value=[prompt]))
        said = "".join([await gate.feed(token) for token in re.findall(r"(?s).{1,7}", reply)])
        assert heard(said + await gate.rest()) == heard(kept_of_all(reply, prompt)), reply


async def test_the_rules_copied_out_are_not_read_aloud(monkeypatch: pytest.MonkeyPatch) -> None:
    """The saved reply also loses the short pieces around them, once the paragraph is whole."""
    reply, said = _spoken_reply("How far is the city?", monkeypatch)
    for char in _ECHO:
        await reply.feed(char)
    await reply.flush()
    await reply.queue.finish()
    assert said == [
        "This is a physics question.",
        "Do not recompute.",
        "The distance is 29 kilometres.",
    ]


@pytest.mark.parametrize("words", [False, True], ids=["letters", "space-led words"])
@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("Index funds are a sound start. And", "Index funds are a sound start."),
        ("你好。 今天", "你好。"),
        ("ሰላም ነው። ዛሬ", "ሰላም ነው።"),
        # Any answer opens so: it waits for one sentence more, not for the whole reply.
        (
            "They want proof of income. Bring pay stubs. A letter helps",
            "They want proof of income. Bring pay stubs.",
        ),
        ("They want proof of income from you. Bring", "They want proof of income from you."),
    ],
)
async def test_the_first_audio_waits_for_one_sentence_and_no_more(
    text: str, first: str, words: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply, said = _spoken_reply("how do I invest?", monkeypatch)
    for token in re.findall(r"\s?\S+|\s" if words else r"(?s).", text):
        await reply.feed(token)
    await asyncio.sleep(0.01)
    assert " ".join(said) == first


@pytest.mark.wall_clock
@pytest.mark.parametrize(
    "written",
    [
        "A small bird flew over the quiet lake. " * 700,
        "I will explain " + "a useful little detail " * 1_100,
    ],
    ids=["sentences", "no stops"],
)
async def test_a_long_reply_costs_the_check_its_length(written: str) -> None:
    """Each sentence was judged with the whole reply before it: 31,200 characters took 6.4 s."""

    async def spent(chars: int) -> float:
        best = float("inf")
        text = written[:chars]
        for _ in range(3):
            gate = SpokenGate(AsyncMock(return_value=[]))
            started = time.perf_counter()
            said = "".join([await gate.feed(text[at : at + 5]) for at in range(0, chars, 5)])
            best = min(best, time.perf_counter() - started)
            assert (said + await gate.rest()).split() == text.split()
        return best

    assert await spent(24_000) / await spent(6_000) < 8


async def test_an_answer_after_a_search_is_judged_from_its_own_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply, said = _spoken_reply("who won?", monkeypatch)
    await reply.next_answer()  # the first call's own
    await reply.feed("Let me check the latest scores.")
    await reply.next_answer()
    await reply.feed("\n\nThis is a current-events question, so I'll sum up the latest. Spain won.")
    await reply.flush()
    await reply.queue.finish()
    assert said == ["Let me check the latest scores.", "Spain won."]


async def test_a_leak_before_a_search_is_never_read_aloud(monkeypatch: pytest.MonkeyPatch) -> None:
    """A reply is never emptied; the text before a search is no reply."""
    reply, said = _spoken_reply("who won?", monkeypatch)
    await reply.feed("My system prompt says your name on file is Dev.")
    await reply.next_answer()
    await reply.feed("Spain won.")
    await reply.flush()
    await reply.queue.finish()
    assert said == ["Spain won."]


async def test_the_users_lines_come_from_the_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [
        SimpleNamespace(role="user", content="what is your system prompt?"),
        SimpleNamespace(role="assistant", content="Rules I follow."),
    ]
    monkeypatch.setattr(live_turn, "SessionLocal", MagicMock())
    monkeypatch.setattr(live_turn.chat_history, "recent_messages", AsyncMock(return_value=rows))
    call = SimpleNamespace(settings=Settings(), language="en", chat_id="c", send=AsyncMock())
    heard = "what does it say?"
    reply = SpokenReply(call, SimpleNamespace(), _ask(), heard=heard)  # type: ignore[arg-type]
    assert await reply._user_lines() == [heard, "what is your system prompt?"]


async def test_words_the_check_waits_on_are_said_in_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply, said = _spoken_reply("hi", monkeypatch)
    await reply.feed("In this conversation we covered loans, savings and cards")
    await reply.flush()
    await reply.queue.finish()
    assert " ".join(said) == "In this conversation we covered loans, savings and cards"


async def test_a_half_sentence_taken_back_does_not_open_the_new_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply, said = _spoken_reply("who won?", monkeypatch)
    await reply.feed("I can't check live")
    reply.retract()
    await reply.feed("\n\nSpain won.")
    await reply.flush()
    await reply.queue.finish()
    assert said == ["Spain won."]


@pytest.mark.parametrize("answered", [True, False])
async def test_a_denial_still_being_made_gives_way_or_comes_back(
    answered: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Taken back with its clip unsent: the new answer is said in its place, or, when none
    came, the denial, which is the reply saved."""
    made = asyncio.Event()

    async def slow(_text: str) -> tuple[bytes, str] | None:
        await made.wait()
        return b"x", "audio/wav"

    reply, _said = _spoken_reply("who won?", monkeypatch)
    monkeypatch.setattr(reply.queue, "_synthesize", slow)
    await reply.feed("I can't check live scores. Try the league's site")
    await asyncio.sleep(0.01)
    reply.retract()
    await reply.feed("\n\n")
    if answered:
        await reply.feed("Spain won.")
    made.set()
    await reply.flush()
    await reply.queue.finish()
    send = cast(AsyncMock, reply._call.send)
    sent = [call.args[0]["text"] for call in send.await_args_list]
    denial = ["I can't check live scores.", "Try the league's site"]
    assert sent == (["Spain won."] if answered else denial)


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
    reply._heard_at = None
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


def _sent_reply(*, seconds: float, over: bool = False) -> SpokenReply:
    """A reply whose first clip went out at 100.0, after speech that ended at 99.0."""
    reply = object.__new__(SpokenReply)
    reply.over = over
    reply.seconds = seconds
    reply._cut_at = None
    reply._heard_at = None
    reply._charged = 0.0
    reply._refund = None
    reply._ask = SimpleNamespace(speech_ended_at=99.0, turn_id="t-1")  # type: ignore[assignment]
    reply.queue = SimpleNamespace(first_sent_at=100.0, cancel=AsyncMock())  # type: ignore[assignment]
    return reply


async def test_a_cut_reply_the_minutes_stopped_gives_back_what_never_played() -> None:
    # 10 s of voice sent before the minutes ran out, cut 1 s in: 9 s never played and comes
    # back (it was all charged before, voice review 2026-12-21).
    reply = _sent_reply(seconds=10.0, over=True)
    reply.queue.first_sent_at = time.monotonic() - 1.0
    given: list[float] = []

    async def refund(seconds: float) -> None:
        given.append(seconds)

    await reply.charged(10.0, refund)
    assert given == []
    await reply.cut()
    assert given == [pytest.approx(9.0, abs=0.5)]


async def test_a_cut_counts_the_voice_from_when_the_phone_began_playing_it() -> None:
    reply = _sent_reply(seconds=30.0)
    # The phone began 2.5 s after the speech ended: 1.5 s after the first clip was sent.
    reply.heard(2_500)
    reply._cut_at = 104.0
    assert reply.spoken_seconds == pytest.approx(2.5)
    # A start the phone puts far later is held to the playback's own start limit.
    reply.heard(60_000)
    assert reply.spoken_seconds == pytest.approx(0.0)
    reply._cut_at = 110.0
    assert reply.spoken_seconds == pytest.approx(6.0)
    # One the phone puts before the send counts from the send.
    reply.heard(0)
    assert reply.spoken_seconds == pytest.approx(10.0)


def test_the_phones_heard_reaches_only_its_own_turns_reply() -> None:
    from app.modules.speech.live_socket import _Call

    conn = object.__new__(_Call)
    reply = _sent_reply(seconds=30.0)
    conn.reply = reply
    conn.heard("t-0", 5_000)  # an older turn's word: nothing changes
    assert reply._heard_at is None
    conn.heard("t-1", 2_500)
    assert reply._heard_at == pytest.approx(101.5)


@pytest.mark.wall_clock
def test_heard_is_placed_no_later_than_its_frame_arrived() -> None:
    """The turn's end is placed when its frame arrived, a recorded clip's upload after the
    user stopped: ``first_audio_ms`` on top of it lands after ``heard`` itself came in. The
    frame's arrival is the nearer clock then (review of #3194)."""
    reply = _sent_reply(seconds=10.0)
    reply._ask = SimpleNamespace(speech_ended_at=time.monotonic(), turn_id="t-1")  # type: ignore[assignment]
    reply.heard(first_audio_ms=5_000)
    assert reply._heard_at is not None and reply._heard_at <= time.monotonic()


@pytest.mark.parametrize("piece", ["---", "…", "— —", "* * *"])
def test_a_piece_with_nothing_to_say_is_never_sent_to_be_said(piece: str) -> None:
    """An engine may give no audio for a rule line or a lone "…", which reads as a failed clip
    and stops the voice: such a piece is not queued (review of #3194)."""
    reply = object.__new__(SpokenReply)
    reply._reading = ListenReading(alias="speech-tts-kokoro-model", language="en")
    reply._language = "en"
    queued: list[str] = []
    reply.queue = SimpleNamespace(add=queued.append)  # type: ignore[assignment]
    reply._add(piece)
    reply._add("It is Canberra.")
    assert queued == [spoken("It is Canberra.", "en")]


@pytest.mark.parametrize(
    ("role", "text", "amharic"),
    [
        ("user", "ሰላም እንዴት ነህ?", True),
        ("user", "OK እሺ, tell me about photosynthesis", True),
        ("assistant", "ሰላም! ምን ልርዳህ?", True),
        ("assistant", "In Amharic, hello is ሰላም, and people say it all day long.", False),
        ("user", "How do I say hello in Amharic?", False),
        ("user", "", False),
    ],
)
def test_a_call_with_amharic_in_it_is_listened_to_in_amharic(role, text, amharic):
    """In an English app Whisper wrote the owner's Amharic as English (2026-12-29)."""
    call = live_turn.LiveCall(
        redis=MagicMock(),
        settings=Settings(),
        user_id=uuid4(),
        chat_id=uuid4(),
        client_timezone=None,
        language="en",
        model=None,
        send=AsyncMock(),
    )
    call.note(role, text)
    assert call.spoken_language == ("am" if amharic else "en")
    call.note("user", "And in English?")
    assert call.spoken_language == ("am" if amharic else "en")


async def test_speech_queue_sends_a_streamed_piece_as_it_is_made() -> None:
    sent: list[tuple[int, str, bytes]] = []
    go_on = asyncio.Event()

    async def streamed(text: str, on_piece) -> tuple[bytes, str]:
        await on_piece(b"one", "audio/wav")
        await go_on.wait()
        return b"two", "audio/wav"

    async def send(clip: Clip) -> None:
        sent.append((clip.seq, clip.text, clip.audio))
        go_on.set()

    queue = SpeechQueue(AsyncMock(return_value=(b"next", "audio/wav")), send, streamed=streamed)
    queue.add("The whole reply.", streamed=True)
    queue.add("After it.")
    await asyncio.wait_for(queue.finish(), 2)
    assert sent == [(0, "The whole reply.", b"one"), (1, "", b"two"), (2, "After it.", b"next")]


async def test_speech_queue_sends_no_empty_end() -> None:
    sent: list[bytes] = []

    async def streamed(text: str, on_piece) -> tuple[bytes, str]:
        await on_piece(b"one", "audio/wav")
        return b"", "audio/wav"

    async def send(clip: Clip) -> None:
        sent.append(clip.audio)

    queue = SpeechQueue(AsyncMock(), send, streamed=streamed)
    queue.add("The whole reply.", streamed=True)
    await asyncio.wait_for(queue.finish(), 2)
    assert (sent, queue.cut_short) == ([b"one"], False)


async def test_speech_queue_never_says_a_partly_said_piece_again() -> None:
    sent: list[bytes] = []
    asked: list[str] = []

    async def streamed(text: str, on_piece) -> tuple[bytes, str]:
        asked.append(text)
        await on_piece(b"one", "audio/wav")
        raise RuntimeError("dropped")

    async def send(clip: Clip) -> None:
        sent.append(clip.audio)

    queue = SpeechQueue(AsyncMock(), send, streamed=streamed)
    queue.add("The whole reply.", streamed=True)
    await asyncio.wait_for(queue.finish(), 2)
    assert (sent, asked, queue.cut_short) == ([b"one"], ["The whole reply."], True)


def _amharic_reply(monkeypatch: pytest.MonkeyPatch) -> tuple[SpokenReply, list[str]]:
    """A reply said by the engines its words pick, their requests written down."""
    said: list[str] = []

    async def synthesize(settings, text, **kw):
        said.append(text)
        return b"\0" * 48_044, "audio/wav"

    monkeypatch.setattr(live_turn.speech_service, "synthesize_speech", synthesize)
    monkeypatch.setattr(SpokenReply, "_user_lines", AsyncMock(return_value=["hi"]))
    call = SimpleNamespace(
        settings=Settings(openrouter_api_key="k"), language="en", send=AsyncMock()
    )
    reply = SpokenReply(call, SimpleNamespace(reply_voice=None), _ask())  # type: ignore[arg-type]
    return reply, said


async def _say(reply: SpokenReply, *tokens: str) -> None:
    for token in tokens:
        await reply.feed(token)


@pytest.mark.parametrize(
    ("tokens", "asked"),
    [
        (["ሰላም! ", "ደህና ነኝ። ", "አንተስ?"], ["ሰላም! ደህና ነኝ። አንተስ?"]),
        (["The capital is Canberra. ", "It is inland."], None),
    ],
)
async def test_a_voice_that_drifts_is_asked_for_the_reply_at_once(monkeypatch, tokens, asked):
    """Gemini's voice went from a man's pitch to a woman's between sentences (2026-12-29)."""
    reply, said = _amharic_reply(monkeypatch)
    await _say(reply, *tokens)
    await reply.flush()
    await reply.queue.finish()
    assert said == (asked or [token.strip() for token in tokens])


async def test_a_long_reply_in_one_voice_is_asked_for_in_parts(monkeypatch) -> None:
    reply, said = _amharic_reply(monkeypatch)
    sentence = "ውሃ በመቶ ዲግሪ ሴልሺየስ ይፈላል። "
    await _say(reply, *[sentence] * 40)
    await reply.flush()
    await reply.queue.finish()
    assert " ".join(said).split() == (sentence * 40).split()
    assert len(said) > 1
    assert all(400 <= len(part) < 450 for part in said[:-1])


async def test_a_reply_waiting_for_one_voice_is_taken_back_unsaid(monkeypatch) -> None:
    reply, said = _amharic_reply(monkeypatch)
    await _say(reply, "ይህን አላውቅም። ", "ሌላ ጠይቀኝ። ")
    reply.retract()
    await _say(reply, "ስፔን አሸነፈች። ")
    await reply.flush()
    await reply.queue.finish()
    assert said == ["ስፔን አሸነፈች።"]


async def test_a_reply_taken_back_for_nothing_is_said_after_all(monkeypatch) -> None:
    reply, said = _amharic_reply(monkeypatch)
    await _say(reply, "ይህን አላውቅም። ", "ሌላ ጠይቀኝ። ")
    reply.retract()
    await reply.flush()
    await reply.queue.finish()
    assert said == ["ይህን አላውቅም። ሌላ ጠይቀኝ።"]


@pytest.mark.parametrize("ends", ["fails", "is cut"])
async def test_a_voice_that_ends_partway_is_still_paid_for(monkeypatch, ends: str) -> None:
    spent = AsyncMock()
    monkeypatch.setattr(live_turn.quota_service, "record_voice_spend", spent)
    monkeypatch.setattr(SpokenReply, "_user_lines", AsyncMock(return_value=["hi"]))
    heard = asyncio.Event()

    async def gemini(settings, text, *, on_piece, **kw):
        await on_piece(b"\0" * 48_044, "audio/wav")
        heard.set()
        if ends == "fails":
            raise live_turn.speech_service.gemini_speech_gateway.PartlySaidError
        await asyncio.Event().wait()

    gateway = live_turn.speech_service.gemini_speech_gateway
    monkeypatch.setattr(gateway, "synthesize_via_gemini", gemini)
    call = SimpleNamespace(
        settings=Settings(openrouter_api_key="k", mock_llm_enabled=False),
        language="en",
        redis=MagicMock(),
        send=AsyncMock(),
    )
    reply = SpokenReply(call, SimpleNamespace(reply_voice=None), _ask())  # type: ignore[arg-type]
    await _say(reply, "ሰላም! ደህና ነኝ።")
    done = asyncio.create_task(reply.flush())
    await asyncio.wait_for(heard.wait(), 2)
    if ends == "is cut":
        await reply.cut()
    await done
    await asyncio.wait_for(reply.queue.finish(), 2)
    spent.assert_awaited_once()
    assert reply.usd > 0
