"""A practice card only on a turn that asked for one (``practice_asked_for``).

The messages are the STEM chat's (2026-12-03/04): each posed a problem of its own after a
reply's "Want to try a similar problem?", the read took it for a yes, and the reply appended
a card nobody asked for.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.practice_asked_for import asked_for_practice
from app.modules.chat.practice_offer import offer_practice
from app.modules.chat.practice_offer_line import OFFERS
from app.modules.chat.practice_sections import without_cards
from app.modules.chat.prompt_constants.practice import practice_asked_notes
from app.modules.chat.prompt_constants.teaching import LESSON_CONTRACT
from app.modules.chat.quiz_cards import practice_cards
from app.modules.chat.quiz_check import hold_quiz_cards

_OFFERED = [
    SimpleNamespace(
        role="assistant", content="**Answer**\n\n12 m\n\nWant to try a similar problem?"
    )
]
_CARD = (
    '```quiz\n{"label": "Exercise 1", "question": "What is 2 + 2?", "options": ["3", "4", "5"], '
    '"answer": 1, "explanation": "2 + 2 = 4"}\n```'
)
_SET = [SimpleNamespace(role="assistant", content=f"Here's one.\n\n{_CARD}")]


class _Done:
    """The turn's read, settled: what ``settled_result`` reads, with no event loop."""

    def __init__(self, decision: TurnDecision) -> None:
        self._decision = decision

    def done(self) -> bool:
        return True

    def cancelled(self) -> bool:
        return False

    def exception(self) -> None:
        return None

    def result(self) -> TurnDecision:
        return self._decision


def _read(follow: str) -> _Done:
    return _Done(
        TurnDecision.model_validate(
            {"live": False, "subject": "physics", "think": False, "follow": follow, "work": True}
        )
    )


def _ctx(content: str, follow: str | None, recent: list[Any], **fields: Any) -> Any:
    return SimpleNamespace(
        user_message_content=content,
        recent_messages=recent,
        live_read=None if follow is None else _read(follow),
        verified_subject=fields.get("verified_subject"),
    )


@pytest.mark.parametrize(
    "content",
    [
        # p-a#32, m-b#78, p-a#77: a problem of its own, read as practice.
        "A block starts from rest and slides 5.0 m down a 30° slope with μk = 0.2. Find its "
        "acceleration and its speed at the bottom.",
        "Find the volume of a cone with base radius 6 cm and height 10 cm.",
        "A 0.4 kg mass oscillates on a spring with k = 160 N/m. Find the period and the frequency.",
    ],
)
def test_a_problem_of_its_own_asks_no_card(content: str) -> None:
    # The read takes a problem the message states for no practice (#2798): "solve" or "none".
    assert not asked_for_practice(_ctx(content, "solve", _OFFERED))
    assert not asked_for_practice(_ctx(content, "none", _OFFERED))


def test_a_problem_the_server_solved_asks_no_card() -> None:
    # m-b#87 and m-a#30, solved by the server.
    for content in (
        "Differentiate y = sin(x³).",
        "Solve 2x² − 3x − 4 = 0, answers to 2 decimal places",
    ):
        ctx = _ctx(content, "solve", _OFFERED, verified_subject=object())
        assert not asked_for_practice(ctx)


@pytest.mark.parametrize("content", ["yes", "sure, give me one", "another one pls"])
def test_a_yes_to_the_offer_asks_a_card(content: str) -> None:
    assert asked_for_practice(_ctx(content, "practice", _OFFERED))
    assert asked_for_practice(_ctx(content, "accept", _OFFERED))


def test_a_worked_answer_with_no_offer_taken_asks_no_card() -> None:
    assert not asked_for_practice(_ctx("what about at 45 degrees?", "answer", _OFFERED))


@pytest.mark.parametrize(
    "content", ["quiz me on projectile motion", "give me 5 multiple choice questions on forces"]
)
def test_a_quiz_asked_in_words_asks_cards(content: str) -> None:
    assert asked_for_practice(_ctx(content, "none", []))


def test_an_answer_to_a_set_may_get_its_next_card() -> None:
    assert asked_for_practice(_ctx("b", "answer", _SET))


def test_no_read_keeps_the_card() -> None:
    # Dropping a card is the confident case only: with no read, nothing says it was unasked.
    assert asked_for_practice(_ctx("yes", None, _OFFERED))
    problem = "Find the volume of a cone with base radius 6 cm and height 10 cm."
    assert asked_for_practice(_ctx(problem, None, _OFFERED))


# p-a#32 as it was shown: a worked answer, then an unasked card under its own heading.
_WORKED = (
    "**Answer**\n\n```answer\nverified: false\n3.21\\,\\mathrm{m/s}^{2}, 5.66\\,\\mathrm{m/s}\n```"
)
_P_A_32 = f"{_WORKED}\n\n### Your turn\n\nHere's one to try on your own.\n\n{_CARD}\n"


def test_an_unasked_card_goes_with_its_heading_and_lead_in() -> None:
    assert without_cards(_P_A_32) == f"{_WORKED}\n"


def test_a_section_with_more_than_the_card_keeps_it() -> None:
    text = f"### Why\n\nFriction is 0.2 × 9.81 × cos 30° per kg.\n\n{_CARD}\n"
    assert without_cards(text) == "### Why\n\nFriction is 0.2 × 9.81 × cos 30° per kg.\n"


# Review of #2785: a section's words above the card are its answer, and the offer stays.
_OFFER = "Want to try a similar problem?"


def test_a_conclusion_over_a_card_stays() -> None:
    conclusion = "### Conclusion\n\nThe image is real, inverted and smaller than the object."
    text = f"{conclusion}\n\n{_OFFER}\n\n{_CARD}\n"
    assert without_cards(text) == f"{conclusion}\n\n{_OFFER}\n"
    # Review of #2785: with nothing after the card either.
    assert without_cards(f"{conclusion}\n\n{_CARD}\n") == f"{conclusion}\n"
    more = f"{conclusion}\n\n{_CARD}\n\nA real image can be caught on a screen.\n"
    assert without_cards(more) == f"{conclusion}\n\nA real image can be caught on a screen.\n"


@pytest.mark.parametrize(
    "section",
    [
        "### Tu turno\n\nAquí tienes uno para practicar.",
        "### Your turn\n\nHere's one to try on your own.\n\nTake your time.",
    ],
)
def test_a_practice_section_in_any_words_goes_with_its_card(section: str) -> None:
    assert without_cards(f"{_WORKED}\n\n{section}\n\n{_CARD}\n") == f"{_WORKED}\n"


def test_a_part_left_with_only_its_card_goes_before_the_final_answer() -> None:
    text = f"## Part (a)\n\n{_CARD}\n\n## Part (b)\n\n{_WORKED}\n"
    assert without_cards(text) == f"## Part (b)\n\n{_WORKED}\n"


def test_an_answer_in_words_never_empties_the_reply() -> None:
    answer = (
        "Oxygen runs out first, so it limits the reaction.\n\n**Answer**\n\n```answer\n"
        "Oxygen is the limiting reagent\n```"
    )
    text = f"{answer}\n\n{_OFFER}\n\n{_CARD}\n"
    assert without_cards(text) == f"{answer}\n\n{_OFFER}\n"


def test_a_lead_in_on_a_colon_goes_with_its_card() -> None:
    text = f"{_WORKED}\n\nTry this one yourself:\n\n{_CARD}\n"
    assert without_cards(text) == f"{_WORKED}\n"


def _state(text: str, ctx: Any) -> Any:
    ctx.instant_reply = None
    ctx.user = SimpleNamespace(locale="en", custom_instructions=None)
    ctx.worked_language = None
    ctx.regenerate_backup = None
    return SimpleNamespace(
        ctx=ctx,
        text=text,
        cut_off=False,
        user_stopped=False,
        open_questions=(),
        was_cancelled=False,
        settings=SimpleNamespace(quiz_check_enabled=False),
    )


@pytest.mark.asyncio
async def test_p_a_32_gets_no_card_and_no_second_offer() -> None:
    """No card nobody asked for; and the last reply's offer still stands, so this answer
    ends on its own (one offer until it is taken, turned down or three replies old: jordan#27,
    #129, round-2 chat test, 2026-12-06)."""
    content = (
        "A block starts from rest and slides 5.0 m down a 30° slope with μk = 0.2. Find its "
        "acceleration and its speed at the bottom."
    )
    state = _state(_P_A_32, _ctx(content, "solve", _OFFERED))
    state.text = await hold_quiz_cards(state)
    assert "```quiz" not in state.text and "Your turn" not in state.text
    assert not offer_practice(state).rstrip().endswith(OFFERS["en"])


@pytest.mark.asyncio
async def test_a_yes_keeps_its_card() -> None:
    reply = f"{_WORKED}\n\n### Your turn\n\n{_CARD}\n"
    state = _state(reply, _ctx("yes", "practice", _OFFERED))
    assert "```quiz" in await hold_quiz_cards(state)


def test_an_answer_with_a_quantity_in_a_set_keeps_the_next_card() -> None:
    # Review of #2785, p-a#33: an answer to the last card states a quantity; it is no problem
    # of its own, so the set's next card stands.
    message = "for the exercise i get 5.18 m/s², 9.81 x 0.5279. thats not one of the options"
    assert asked_for_practice(_ctx(message, "answer", _SET))


def test_a_regenerate_reads_the_window_the_message_answered() -> None:
    redone = SimpleNamespace(role="assistant", content="Right! Nothing more.", id="r1")
    ctx = _ctx("b", "answer", [*_SET, SimpleNamespace(role="user", content="b"), redone])
    ctx.regenerate_backup = SimpleNamespace(message_id="r1")
    assert asked_for_practice(ctx)


# Review of #2785, round 2.


@pytest.mark.parametrize(
    "content",
    [
        "Solve 2x + 3 = 11, then give me a practice problem like it",
        "Solve 2x + 3 = 11 and give me one to practice",
        "Solve 2x + 3 = 11, then a similar question to try",
        "Resuelve 2x + 3 = 11 y dame un ejercicio parecido para practicar",
    ],
)
def test_practice_asked_beside_a_problem_keeps_its_card(content: str) -> None:
    # The read says practice for a problem asked for to try, in any words or language, a
    # problem of the message's own beside it included (review of #2785) ...
    assert asked_for_practice(_ctx(content, "practice", _SET))
    # ... and a chat's first message, read against nothing, says "none": its card stays.
    assert asked_for_practice(_ctx(content, "none", []))


@pytest.mark.parametrize(
    "section",
    [
        "### Practice Problem\n\nHere's one for you to try.",
        "### Your Turn!\n\nHere's one for you to try.",
        "**Your turn**\n\nHere's one for you to try.",
        "### Practice\n\nTry this one:",
        "### Práctica\n\nAquí tienes uno.",
        "### Ejercicio de práctica\n\nAquí tienes uno.",
        "### Your turn\n\nTry this one with a 2 kg block:",
    ],
)
def test_a_practice_section_however_titled_goes_with_its_card(section: str) -> None:
    assert without_cards(f"{_WORKED}\n\n{section}\n\n{_CARD}\n") == f"{_WORKED}\n"


def test_blank_lines_away_from_the_card_stay() -> None:
    code = "```python\ndef a():\n    pass\n\n\ndef b():\n    pass\n```"
    text = f"{code}\n\n{_WORKED}\n\n### Your turn\n\n{_CARD}\n"
    assert without_cards(text) == f"{code}\n\n{_WORKED}\n"


def test_nothing_after_the_card_goes() -> None:
    # Owner's call on #2800: a line after the card (a closing word, a summary) stays, and
    # keeps its section's heading; only the card goes.
    section = "### Your turn\n\nHere's one to try on your own."
    summary = "In summary, friction always reduces the acceleration down the slope."
    for closing in ("Let me know what you get!", summary):
        text = f"{_WORKED}\n\n{section}\n\n{_CARD}\n\n{closing}\n"
        assert without_cards(text) == f"{_WORKED}\n\n{section}\n\n{closing}\n"


_LESSON = "### Lesson 2: Friction\n\nFriction opposes sliding.\n\n### Your turn\n\n" + _CARD


@pytest.mark.parametrize(
    ("content", "recent"),
    [
        # A lesson running: "b" after Lesson 2's card.
        ("b", [SimpleNamespace(role="assistant", content=_LESSON)]),
        # A teach-me and a walkthrough start one.
        ("teach me friction on a slope", []),
        ("walk me through friction on a slope step by step", []),
    ],
)
@pytest.mark.asyncio
async def test_a_lesson_keeps_its_card_beside_a_worked_answer(
    content: str, recent: list[Any]
) -> None:
    # Review of #2785: no test held the lesson branches.
    reply = f"{_WORKED}\n\n### Your turn\n\n{_CARD}\n"
    state = _state(reply, _ctx(content, "none", recent))
    assert "```quiz" in await hold_quiz_cards(state)


# Review of #2800.


def test_a_yes_beside_a_problem_of_its_own_is_no_practice() -> None:
    content = (
        "A block starts from rest and slides 5.0 m down a 30° slope with μk = 0.2. Find its "
        "acceleration and its speed at the bottom."
    )
    assert not asked_for_practice(_ctx(content, "accept", _OFFERED))
    assert asked_for_practice(_ctx("yes", "accept", _OFFERED))


def test_a_new_problem_in_a_set_gets_no_card_and_an_answer_does() -> None:
    problem = "Find the volume of a cone with base radius 6 cm and height 10 cm."
    assert not asked_for_practice(_ctx(problem, "solve", _SET))
    assert asked_for_practice(_ctx("4", "answer", _SET))


def test_two_cards_in_one_section_take_it_with_them() -> None:
    text = f"{_WORKED}\n\n### Your turn\n\nTry these:\n\n{_CARD}\n\n{_CARD}\n"
    assert without_cards(text) == f"{_WORKED}\n"


@pytest.mark.parametrize(
    ("section", "kept"),
    [
        # "pratique" is practical: no practice title.
        ("### Application pratique\n\nVoici un cas concret avec 2 kg.", True),
        ("### Ejercicio de práctica\n\nAquí tienes uno.", False),
    ],
)
def test_only_a_whole_practice_title_goes(section: str, kept: bool) -> None:
    held = without_cards(f"{_WORKED}\n\n{section}\n\n{_CARD}\n")
    assert (section.split("\n")[0] in held) is kept


def test_a_closing_line_with_the_answer_stays() -> None:
    closing = "The answer to the original problem was 5.66 m/s."
    text = f"{_WORKED}\n\n### Your turn\n\n{_CARD}\n\n{closing}\n"
    assert closing in without_cards(text)


@pytest.mark.asyncio
async def test_new_practice_writes_no_fresh_card_for_cards_that_go(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.chat import practice_asked
    from app.modules.chat.lesson import lesson_calls

    calls: list[Any] = []

    async def fake(**kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(lesson_calls, "complete_structured", fake)
    problem = "Find the volume of a cone with base radius 6 cm and height 10 cm."
    state = _state(_P_A_32, _ctx(problem, "solve", _OFFERED))
    state.server_text = False
    # The card is listed as asked before: without the skip, a fresh card would be written.
    [card] = practice_cards(_CARD)
    notes = practice_asked_notes([card.line])
    state.ctx.prompt_messages = [{"role": "system", "content": note} for note in notes]
    assert await practice_asked.hold_new_practice(state) == _P_A_32
    assert calls == []


@pytest.mark.parametrize(
    ("follow", "asked"), [("change", True), ("none", False), ("explain", False)]
)
def test_ok_let_me_try_after_the_offer_takes_it(follow: str, asked: bool) -> None:
    # The read takes "ok let me try" for a change (#2798 could not move it): after the offer,
    # on no problem of its own, a change takes it, as a yes does; none or a question does not.
    assert asked_for_practice(_ctx("ok let me try", follow, _OFFERED)) is asked


# Review of #2800, round 2.


def test_a_problem_after_the_offer_read_as_practice_gets_no_card() -> None:
    # ``taken_offer`` rewrites the read's yes to the offer as practice: p-a#32's own problem.
    content = (
        "A block starts from rest and slides 5.0 m down a 30° slope with μk = 0.2. Find its "
        "acceleration and its speed at the bottom."
    )
    assert not asked_for_practice(_ctx(content, "practice", _OFFERED))
    assert asked_for_practice(_ctx("yes", "practice", _OFFERED))


@pytest.mark.parametrize(
    ("content", "follow"),
    [
        ("nah im good. how long is it in the air tho", "decline"),
        ("thanks", "react"),
        ("draw it", "draw"),
    ],
)
def test_a_no_a_thanks_or_a_picture_takes_no_offer(content: str, follow: str) -> None:
    assert not asked_for_practice(_ctx(content, follow, _OFFERED))


@pytest.mark.parametrize(
    "heading",
    [
        "### Now you try",
        "### Try one yourself",
        "### Practice: Kinematics",
        "### Your turn (practice)",
    ],
)
def test_a_practice_word_at_a_titles_head_or_tail_names_it(heading: str) -> None:
    text = f"{_WORKED}\n\n{heading}\n\nHere's one for you:\n\n{_CARD}\n"
    assert without_cards(text) == f"{_WORKED}\n"


# Review of #2800, confirming run.


def test_a_yes_with_an_answer_in_a_set_keeps_the_next_card() -> None:
    assert asked_for_practice(_ctx("yes, I got 5.18 m/s²", "accept", _SET))


def test_a_section_over_labelled_cards_goes_whole() -> None:
    cards = f"**Problem 1**\n\n{_CARD}\n\n**Problem 2**\n\n{_CARD}"
    text = f"{_WORKED}\n\n### Your turn\n\nTry these:\n\n{cards}\n"
    assert without_cards(text) == f"{_WORKED}\n"


# Live chat, 2026-12-07, turn 28: an explanation asked for in a chat that had run a lesson got
# a "Quick Check" card nobody asked for.
_MOLE = (
    "A mole is just a **specific number** used to count tiny things like atoms or molecules, "
    "because counting them one by one would take forever.\n\n"
    "## The Mole Concept\n\n"
    "1. **It's a Dozen on Steroids**\n"
    "    - Think of a dozen: it means **12** of something (like 12 eggs).\n"
    "    - A mole means $6.022 \\times 10^{23}$ of something.\n"
    "2. **The Weight Connection**\n"
    "    - One mole of carbon atoms weighs exactly **12 grams**.\n"
    "    - One mole of water molecules weighs about **18 grams**.\n"
    "3. **Why It Matters**\n"
    "    - Chemical equations tell you the ratio of moles, not grams.\n"
    "    - Once you're in moles, the math becomes simple multiplication and division.\n\n"
)
_MOLE_ASK = "hey can u explain what a mole actually is, like in normal words"
# The chat ran a lesson earlier; its last reply answered something else.
_TODOS = [
    SimpleNamespace(role="assistant", content=f"### Lesson 3: Moles\n\nText.\n\n{_CARD}"),
    SimpleNamespace(role="user", content="whats on my to do list"),
    SimpleNamespace(role="assistant", content="Nothing scheduled."),
]


@pytest.mark.asyncio
async def test_an_explanation_nobody_asked_practice_on_gets_no_card() -> None:
    state = _state(f"{_MOLE}{_CARD}\n", _ctx(_MOLE_ASK, "none", _TODOS))
    held = await hold_quiz_cards(state)
    assert "```quiz" not in held
    assert held.startswith("A mole is just") and "simple multiplication" in held


@pytest.mark.asyncio
async def test_an_explanation_with_a_quiz_asked_keeps_its_card() -> None:
    content = f"{_MOLE_ASK}, then quiz me on it"
    state = _state(f"{_MOLE}{_CARD}\n", _ctx(content, "none", _TODOS))
    assert "```quiz" in await hold_quiz_cards(state)


@pytest.mark.asyncio
async def test_a_lesson_the_prompt_asked_for_keeps_its_card() -> None:
    # The read asked for the lesson in words no reader of the message finds: the prompt's
    # contract says it is one (review of #2956: no word reader catches this message).
    ctx = _ctx(_MOLE_ASK, "none", _TODOS)
    ctx.prompt_messages = [{"role": "system", "content": f"Rules.\n\n{LESSON_CONTRACT}"}]
    state = _state(f"{_MOLE}### Your turn\n\n{_CARD}\n", ctx)
    assert "```quiz" in await hold_quiz_cards(state)


@pytest.mark.asyncio
async def test_a_reply_that_only_sets_cards_is_left_to_the_read() -> None:
    state = _state(f"Here's one to try.\n\n{_CARD}\n\nWant another?\n", _ctx("hm", "none", _TODOS))
    assert "```quiz" in await hold_quiz_cards(state)


@pytest.mark.asyncio
async def test_an_explanation_in_a_chat_with_no_cards_keeps_its_card() -> None:
    # "explícame qué es un mol y ponme un quiz": only English words say a quiz is asked, so a
    # chat's first card stands (review of #2956).
    first = [SimpleNamespace(role="assistant", content="Nothing scheduled.")]
    content = "explícame qué es un mol y ponme un quiz"
    state = _state(f"{_MOLE}{_CARD}\n", _ctx(content, "none", first))
    assert "```quiz" in await hold_quiz_cards(state)


@pytest.mark.parametrize(
    ("section", "closing"),
    [
        # The lesson's shape copied: its preview after the card (review 2 of #2956).
        ("### Your turn", "Next time we'll look at molar mass."),
        # A practice set's shape copied: its line after the last card.
        ("**Quick Check**", "Want another round?"),
    ],
)
@pytest.mark.asyncio
async def test_an_explanations_card_takes_its_heading_and_closing_line(
    section: str, closing: str
) -> None:
    reply = f"{_MOLE}{section}\n\n{_CARD}\n\n{closing}\n"
    held = await hold_quiz_cards(_state(reply, _ctx(_MOLE_ASK, "none", _TODOS)))
    assert "```quiz" not in held and section not in held and closing not in held
    assert held.rstrip().endswith("simple multiplication and division.")


def test_a_worked_answers_card_leaves_the_line_after_it() -> None:
    # A worked answer's line after its card is the practice offer: it stays.
    reply = f"{_WORKED}\n\n### Your turn\n\n{_CARD}\n\nWant to try a similar problem?\n"
    held = without_cards(reply)
    assert "```quiz" not in held and "Want to try a similar problem?" in held
