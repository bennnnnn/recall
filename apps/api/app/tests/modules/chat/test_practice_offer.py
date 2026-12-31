"""A server-written answer ends on its offer of a similar problem; a yes to it asks for one."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.practice_offer import (
    offer_practice,
    practises,
    taken_offer,
    with_practice_offer,
)
from app.modules.chat.practice_offer_line import OFFERS, ends_on_practice_offer
from app.services.subjects.registry import counting_lesson

_ANSWER = "**Answer**\n\n```answer\nverified: true\n24\\,\\mathrm{J}\n```"


def _read(follow: str, subject: str = "physics") -> TurnDecision:
    return TurnDecision.model_validate({"live": False, "subject": subject, "follow": follow})


def _row(role: str, content: str) -> Any:
    return SimpleNamespace(role=role, content=content)


def _state(text: str, *, instant: str | None, verified: object | None, line: str = "KE?") -> Any:
    ctx = SimpleNamespace(
        instant_reply=instant,
        verified_subject=verified,
        user=SimpleNamespace(locale="en", custom_instructions=None),
        user_message_content=line,
        worked_language=None,
        recent_messages=[],
        live_read=None,
    )
    return SimpleNamespace(ctx=ctx, text=text, cut_off=False, user_stopped=False, open_questions=())


def test_offer_ends_a_server_answer_once() -> None:
    once = with_practice_offer(_ANSWER, "en")
    assert once.rstrip().endswith(OFFERS["en"])
    assert with_practice_offer(once, "en") == once


@pytest.mark.parametrize("language", sorted(OFFERS))
def test_offer_read_back_in_every_language(language: str) -> None:
    assert ends_on_practice_offer(with_practice_offer(_ANSWER, language))


def test_offer_pass_only_on_a_verified_server_reply() -> None:
    server = _state(_ANSWER, instant=_ANSWER, verified=object())
    assert offer_practice(server).rstrip().endswith(OFFERS["en"])
    modelled = _state(_ANSWER, instant=None, verified=object())
    assert offer_practice(modelled) == _ANSWER
    # The time in Tokyo, a settings line: an instant reply no solve wrote.
    other = _state("It is 9:00 in Tokyo.", instant="It is 9:00 in Tokyo.", verified=None)
    assert offer_practice(other) == "It is 9:00 in Tokyo."


@pytest.mark.parametrize(
    "line",
    ["Just the answer: What is the kinetic energy?", "Find the kinetic energy. No steps, please."],
)
def test_answer_only_request_suppresses_practice(line: str) -> None:
    assert offer_practice(_state(_ANSWER, instant=_ANSWER, verified=object(), line=line)) == _ANSWER


def test_request_for_more_than_the_answer_keeps_practice() -> None:
    line = "I don't want just the answer. Find the kinetic energy and show the steps."
    state = _state(_ANSWER, instant=_ANSWER, verified=object(), line=line)
    assert offer_practice(state).rstrip().endswith(OFFERS["en"])


def test_offer_pass_in_the_message_language() -> None:
    line = "¿Por qué la pelota que lanzamos ayer en el parque cayó tan rápido al suelo?"
    state = _state(_ANSWER, instant=_ANSWER, verified=object(), line=line)
    assert offer_practice(state).rstrip().endswith(OFFERS["es"])


def test_yes_to_the_offer_is_practice() -> None:
    recent = [_row("user", "KE?"), _row("assistant", with_practice_offer(_ANSWER, "en"))]
    taken = taken_offer(_read("accept"), recent)
    assert taken is not None and taken.follow == "practice"


@pytest.mark.parametrize("subject", ["physics", "maths", "chemistry"])
def test_yes_after_a_practice_card_is_another_one(subject: str) -> None:
    """QA chat, 2026-12-10: three yeses after a physics answer; the second, read as accept,
    lost the card's plain mark. A yes after a practice card asks for another, in every
    subject; after a lesson's card (no plain mark) it stays accept."""
    card = '```quiz\n{"question": "F?", "options": ["1 N", "2 N"], "answer": 1, "plain": true}\n```'
    set_card = [_row("assistant", f"Try this.\n\n{card}")]
    for yes in (
        "yes",
        "yap",
        "yesss",
        "yes please",
        "another one",
        "one more",
        "another one?",
        "yes pls",
        "yeh",
        "yah",
        "yaa",
        "yes, please",
        "sure thing",
        "next one",
        "yes plz",
        "another problem",
        "give me another",
        "a harder one",
    ):
        taken = taken_offer(_read("accept", subject), set_card, yes)
        assert taken is not None and taken.follow == "practice", yes
    # Review of #3001: "ok let me try" read as accept is no yes to another; the card stands.
    for not_another in ("ok let me try", "ok", "k"):
        taken = taken_offer(_read("accept", subject), set_card, not_another)
        assert taken is not None and taken.follow == "accept"
    lesson = card.replace(', "plain": true', "")
    taken = taken_offer(_read("accept", subject), [_row("assistant", f"Quiz:\n\n{lesson}")], "yes")
    assert taken is not None and taken.follow == "accept"


def test_yes_to_another_offer_stays_accept() -> None:
    recent = [_row("assistant", f"{_ANSWER}\n\nWant me to draw the graph?")]
    taken = taken_offer(_read("accept"), recent)
    assert taken is not None and taken.follow == "accept"
    # Only the last reply's own last line: an offer further up was answered already.
    earlier = with_practice_offer(_ANSWER, "en")
    recent = [_row("assistant", earlier), _row("user", "no"), _row("assistant", "No worries.")]
    taken = taken_offer(_read("accept"), recent)
    assert taken is not None and taken.follow == "accept"


@pytest.mark.parametrize(
    ("follow", "subject", "expected"),
    [
        ("practice", "physics", True),
        ("practice", "maths", True),
        ("practice", "chemistry", True),
        ("practice", "everyday", False),
        ("change", "physics", False),
    ],
)
def test_practises_is_a_school_subject_s(follow: str, subject: str, expected: bool) -> None:
    assert practises(_read(follow, subject)) is expected


@pytest.mark.parametrize(
    ("explanation", "answer", "fixed"),
    [
        # Physics QA round 2: 0.5 * 15 * 3 marked 45 m, an option of 22.5 m beside it.
        ("s = 0.5 * (15 + 0) * 3 = 45 m", 0, "s = 0.5 * (15 + 0) * 3 = 22.5 m"),
        # Arithmetic that holds, to the places it is written to: as written.
        ("s = 0.5 * (20 + 0) * 4.5 = 45 m", 1, None),
        ("n = 45 / 18.015 ≈ 2.5 mol", 1, None),
        # No arithmetic, or no option that holds the worked value: as written.
        ("Halve the sum of the speeds and multiply by the time.", 1, None),
        ("s = 0.5 * (15 + 0) * 5 = 45 m", 1, None),
    ],
)
def test_a_practice_card_marks_the_value_its_arithmetic_reaches(
    explanation: str, answer: int, fixed: str | None
) -> None:
    from app.modules.chat.quiz_arithmetic import held_arithmetic

    card = {"options": ["22.5 m", "45 m", "30 m", "60 m"], "answer": 1, "explanation": explanation}
    held = held_arithmetic(card)
    if fixed is None:
        assert held is None
    else:
        assert held is not None and held["answer"] == answer and held["explanation"] == fixed


def test_a_yes_in_an_everyday_chat_stays_accept() -> None:
    recent = [_row("assistant", with_practice_offer(_ANSWER, "en"))]
    taken = taken_offer(_read("accept", "everyday"), recent)
    assert taken is not None and taken.follow == "accept"


def test_a_server_answer_with_no_card_gets_no_offer() -> None:
    """A structure drawn or a curve graphed poses no problem to try (review of #2715)."""
    text = "Caffeine, from PubChem:\n\n```smiles\nCN1C=NC2=C1C(=O)N(C(=O)N2C)C\n```"
    assert offer_practice(_state(text, instant=text, verified=object())) == text


def test_the_quiz_pass_moves_a_slip_to_the_option_it_reaches() -> None:
    import json

    from app.modules.chat.quiz_cards import repair_quiz_fences

    card = {
        "label": "Exercise 1",
        "question": "A car at 15 m/s brakes to a stop in 3.0 s. How far does it go?",
        "options": ["22.5 m", "45 m", "30 m", "60 m"],
        "answer": 1,
        "explanation": "s = 0.5 * (15 + 0) * 3 = 45 m",
    }
    fixed = repair_quiz_fences(f"```quiz\n{json.dumps(card)}\n```\n")
    held = json.loads(fixed.split("\n")[1])
    assert held["answer"] == 0 and held["explanation"].endswith("= 22.5 m")


@pytest.mark.parametrize(
    "explanation",
    [
        r"$m = 3 \times 500\,\text{g} = 1.5\,\text{kg}$",
        "15 / 60 = 25%",
        "1/2 * 1/2 = 1/4",
        "1 + 1 = 10 in binary",
        "W = 1,500 * 2 = 3,000 J",
        "s = 0.5 * (15 + 0) * 3 = 45 m.\nSo the car travels 45 m.",
    ],
)
def test_a_conversion_a_percent_or_another_reading_is_no_slip(explanation: str) -> None:
    from app.modules.chat.quiz_arithmetic import held_arithmetic

    options = ["1500 kg", "0.25%", "0", "2", "3000 J", "22.5 m"]
    assert held_arithmetic({"options": options, "answer": 1, "explanation": explanation}) is None


@pytest.mark.asyncio
async def test_the_read_takes_a_yes_to_the_offer_as_practice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings
    from app.modules.chat.decision import turn_decision

    async def read(*_args: Any, **_kwargs: Any) -> TurnDecision:
        return _read("accept")

    monkeypatch.setattr(turn_decision, "read_decision", read)
    recent = [_row("user", "KE?"), _row("assistant", with_practice_offer(_ANSWER, "en"))]
    task = turn_decision.start_turn_decision(Settings(live_read_enabled=True), "yes", recent=recent)
    assert task is not None
    decided = await task
    assert decided is not None and decided.follow == "practice"


@pytest.mark.asyncio
async def test_a_model_worked_school_answer_ends_on_the_offer_too() -> None:
    """Chemistry QA round 2 (u11): the model's own worked percent ended on its card, and "yes"
    got "You're welcome."."""
    import asyncio

    loop = asyncio.get_running_loop()

    def with_read(follow: str, subject: str) -> Any:
        read: asyncio.Future[TurnDecision] = loop.create_future()
        read.set_result(_read(follow, subject))
        state = _state(_ANSWER, instant=None, verified=None)
        state.ctx.live_read = read
        return state

    assert offer_practice(with_read("none", "chemistry")).rstrip().endswith(OFFERS["en"])
    # Everyday chat, or a reply that is itself the practice: no offer.
    assert offer_practice(with_read("none", "everyday")) == _ANSWER
    assert offer_practice(with_read("practice", "maths")) == _ANSWER


@pytest.mark.parametrize(
    ("explanation", "options"),
    [
        # A decimal comma, a thousands comma, an option named, a sentence's stop after a
        # digit, an estimate (review of #2715): each left as written.
        ("15 ÷ 4 = 3,75", ["3,75", "4", "3,5", "15"]),
        ("W = 1500 * 2 = 3,000", ["3000", "3,000", "1500", "750"]),
        ("s = 0.5 * 15 * 3 = 45 m, so the answer is B.", ["22.5 m", "45 m", "30 m", "60 m"]),
        ("x = 3 + 4 = 7. 7 * 2 = 14", ["15.4", "14", "7", "21"]),
        ("v = 9.8 * 3 ≈ 30 m/s", ["29.4 m/s", "30 m/s", "3 m/s", "98 m/s"]),
    ],
)
def test_a_written_result_is_no_slip(explanation: str, options: list[str]) -> None:
    from app.modules.chat.quiz_arithmetic import held_arithmetic

    assert held_arithmetic({"options": options, "answer": 1, "explanation": explanation}) is None


def test_no_offer_beside_a_quiz_card_an_offer_of_its_own_or_a_cut_off_reply() -> None:
    quiz = f"{_ANSWER}\n\n```quiz\n{{}}\n```"
    assert offer_practice(_state(quiz, instant=quiz, verified=object())) == quiz
    own = f"{_ANSWER}\n\nWould you like me to plot the energy against speed?"
    assert offer_practice(_state(own, instant=own, verified=object())) == own
    cut = _state(_ANSWER, instant=_ANSWER, verified=object())
    cut.cut_off = True
    assert offer_practice(cut) == _ANSWER


def test_the_offer_follows_the_reply_s_own_language() -> None:
    reply = (
        "Porque la pelota que lanzamos ayer en el parque cayó tan rápido al suelo, la energía "
        "es grande.\n\n" + _ANSWER
    )
    state = _state(reply, instant=reply, verified=object())
    assert offer_practice(state).rstrip().endswith(OFFERS["es"])


def test_practice_outside_school_subjects_is_a_change() -> None:
    taken = taken_offer(_read("practice", "everyday"), [])
    assert taken is not None and taken.follow == "change"


def test_a_practice_read_draws_no_figure() -> None:
    import asyncio

    from app.modules.chat.figure_turn import _figure_wanted

    async def read() -> TurnDecision:
        return TurnDecision.model_validate(
            {"live": False, "subject": "physics", "follow": "practice", "picture": "graph"}
        )

    async def run() -> object:
        task = asyncio.ensure_future(read())
        await task
        return _figure_wanted(task)

    assert asyncio.run(run()) is None


_U05 = (
    '{"label": "Exercise 1", "question": "A car moving at 30 m/s brakes uniformly to a stop in '
    '5.0 s. How far does it travel while braking?", "options": ["75 m", "150 m", "300 m", '
    '"600 m"], "answer": 1, "explanation": "s = 0.5 * (v_i + v_f) * t = 0.5 * (30 + 0) * 5 = '
    '75 m"}'
)
_U06 = (
    r'{"label": "Exercise 1", "question": "A 2.0 kg book slides at 5.0 m/s. What is its '
    r'kinetic energy?", "options": ["10 J", "25 J", "50 J", "20 J"], "answer": 2, '
    r'"explanation": "$E_k = \frac{1}{2} m v^2 = \frac{1}{2} \times 2.0\,\mathrm{kg} \times '
    r'(5.0\,\mathrm{m/s})^{2} = 25\,\mathrm{J}$"}'
)


@pytest.mark.parametrize(("body", "answer"), [(_U05, 0), (_U06, 1)])
def test_a_card_marks_the_option_its_working_reaches(body: str, answer: int) -> None:
    """Physics rerun of #2715: u05's working reached 75 m and marked 150 m; u06's reached
    25 J and marked 50 J, its single-backslash LaTeX leaving the JSON unreadable, so the
    phone showed no card at all."""
    import json

    from app.modules.chat.quiz_cards import repair_quiz_fences

    fixed = repair_quiz_fences(f"```quiz\n{body}\n```\n")
    card = json.loads(fixed.split("\n")[1])
    assert card["answer"] == answer
    assert "\\frac" in card["explanation"] or "75 m" in card["explanation"]


def test_a_card_that_reads_and_holds_is_left_as_written() -> None:
    from app.modules.chat.quiz_cards import card_json, repair_quiz_fences

    body = (
        '{"question": "q", "options": ["9 J", "18 J"], "answer": 0, "explanation": "Line '
        'one.\\nE = 0.5 * 2 * 3^2 = 9 J"}'
    )
    text = f"```quiz\n{body}\n```\n"
    assert repair_quiz_fences(text) == text
    card, mended = card_json(body)
    assert card is not None and not mended and card["explanation"].startswith("Line one.\n")


@pytest.mark.parametrize(
    ("options", "explanation"),
    [
        # Review of #2723: each line is a step, not the answer.
        (["$20", "$60", "$100", "$55"], "Discount = 0.25 * 80 = 20, so the sale price is $60."),
        (["9 cm²", "54 cm²"], "Area of one face = 3 * 3 = 9 cm². A cube has six faces, so x6."),
        (["5 cm", "25 cm²"], "Each side = 20 / 4 = 5 cm, so the area is that side squared."),
    ],
)
def test_a_step_before_the_answer_moves_no_mark(options: list[str], explanation: str) -> None:
    from app.modules.chat.quiz_arithmetic import held_arithmetic

    card = {"options": options, "answer": 1, "explanation": explanation}
    assert held_arithmetic(card) is None


@pytest.mark.parametrize(
    ("body", "mended", "field", "text"),
    [
        # Valid JSON whose \frac decodes as a form feed: mended, in the options too.
        (
            '{"question": "q", "options": ["$\\frac{1}{2}$", "1"], "answer": 0, '
            '"explanation": "half"}',
            True,
            "options",
            ["$\\frac{1}{2}$", "1"],
        ),
        # Valid JSON whose \times and \rho decode as a tab and a carriage return.
        (
            '{"question": "q", "options": ["1"], "answer": 0, "explanation": '
            r'"$2 \times 3$ and $\rho$"}',
            True,
            "explanation",
            "$2 \\times 3$ and $\\rho$",
        ),
        # A list of givens: "\nu = 0" is a line break before u, never \nu.
        (
            r'{"question": "q", "options": ["1"], "answer": 0, "explanation": "Given:\nu = 0 m/s"}',
            False,
            "explanation",
            "Given:\nu = 0 m/s",
        ),
        # A real line break stays one, beside LaTeX mended or with none.
        (
            '{"question": "q", "options": ["1"], "answer": 0, "explanation": '
            '"$\\frac{1}{2}$ line\\nnext"}',
            True,
            "explanation",
            "$\\frac{1}{2}$ line\nnext",
        ),
        (
            '{"question": "q", "options": ["9 J"], "answer": 0, "explanation": '
            '"E = 9 J\\nso the answer is 9 J"}',
            False,
            "explanation",
            "E = 9 J\nso the answer is 9 J",
        ),
    ],
)
def test_a_card_s_latex_is_read_as_written(
    body: str, mended: bool, field: str, text: object
) -> None:
    from app.modules.chat.quiz_cards import card_json

    card, was_mended = card_json(body)
    assert card is not None and was_mended is mended and card[field] == text


async def test_no_offer_after_a_no_thanks_or_while_practising() -> None:
    """leo#2: "nah im good. how long is it in the air tho" got the offer again under its
    answer; leo#13: offered again two broken practice cards later (2026-12-03)."""
    import asyncio

    loop = asyncio.get_running_loop()
    declined: asyncio.Future[TurnDecision] = loop.create_future()
    declined.set_result(_read("decline", "physics"))
    after_no = _state(_ANSWER, instant=None, verified=None, line="nah im good. how long tho")
    after_no.ctx.live_read = declined
    assert offer_practice(after_no) == _ANSWER
    server = _state(_ANSWER, instant=_ANSWER, verified=object())
    server.ctx.live_read = declined
    assert offer_practice(server) == _ANSWER

    card = '```quiz\n{"label": "Exercise 1", "question": "Solve 2x = 6", "options": ["3", "4"], "answer": 0}\n```'
    practising = _state(_ANSWER, instant=_ANSWER, verified=object())
    practising.ctx.recent_messages = [_row("assistant", card), _row("user", "x=3?")]
    assert offer_practice(practising) == _ANSWER


async def test_a_new_problem_after_practice_cards_gets_the_offer() -> None:
    """QA chat, 2026-12-10: a maths problem after three physics cards ended on its card with
    no offer, and its yes got a fourth physics card. A message the read calls a new one gets
    the offer; an answer to the card does not."""
    import asyncio

    card = '```quiz\n{"label": "Exercise 1", "question": "F?", "options": ["1 N", "2 N"], "answer": 1, "plain": true}\n```'
    loop = asyncio.get_running_loop()
    for follow, offered in (("none", True), ("answer", False)):
        read: asyncio.Future[TurnDecision] = loop.create_future()
        read.set_result(_read(follow, "maths"))
        state = _state(_ANSWER, instant=_ANSWER, verified=object(), line="solve 2x^2 - 8x + 6 = 0")
        state.ctx.recent_messages = [_row("assistant", card)] * 3
        state.ctx.live_read = read
        assert offer_practice(state).rstrip().endswith(OFFERS["en"]) is offered


async def test_a_taken_offer_keeps_no_new_problem_from_its_own() -> None:
    """QA chat, 2026-12-10: a maths answer's offer, taken (two cards set after it), kept the
    offer from the physics problem asked next, and its yes lost the plain mark. A taken offer
    holds nothing back for a message that stands alone; an untaken one still does."""
    import asyncio

    card = '```quiz\n{"label": "Exercise 1", "question": "F?", "options": ["1 N", "2 N"], "answer": 1, "plain": true}\n```'
    offered = with_practice_offer(_ANSWER, "en")
    loop = asyncio.get_running_loop()
    lesson = card.replace(', "plain": true', "")
    for window, expected in (
        ([offered, card, card], True),  # oldest first: the offer was taken
        ([card, card, offered], False),  # the offer is the last reply, untaken
        ([offered, lesson], False),  # a lesson's card after it: declined, not taken
    ):
        read: asyncio.Future[TurnDecision] = loop.create_future()
        read.set_result(_read("none", "physics"))
        state = _state(_ANSWER, instant=_ANSWER, verified=object(), line="a ball dropped from 20 m")
        state.ctx.recent_messages = [_row("assistant", reply) for reply in window]
        state.ctx.live_read = read
        assert offer_practice(state).rstrip().endswith(OFFERS["en"]) is expected


def test_the_offer_comes_back_once_the_cards_are_four_replies_back() -> None:
    """The cap on how far back a practice card keeps the offer away (review of #2755)."""
    card = '```quiz\n{"label": "Exercise 1", "question": "Solve 2x = 6", "options": ["3", "4"], "answer": 0}\n```'

    def with_card_back(replies_back: int) -> Any:
        rows = [_row("assistant", card)] + [_row("assistant", "Sure.")] * (replies_back - 1)
        state = _state(_ANSWER, instant=_ANSWER, verified=object())
        state.ctx.recent_messages = rows
        return state

    assert offer_practice(with_card_back(3)) == _ANSWER
    assert offer_practice(with_card_back(4)).rstrip().endswith(OFFERS["en"])


_DYDX = "**Answer**\n\n```answer\nverified: true\n- \\frac{x}{y}\n```"
_NACL = "**Answer**\n\n```answer\nverified: true\nm(\\mathrm{NaCl}) = 146.1\\,\\mathrm{g}\n```"
_PH = "**Answer**\n\n```answer\nverified: true\n\\mathrm{pH} = 2.00\n```"
_WEAK = "**Answer**\n\n```answer\nverified: false\n\\mathrm{pH} \\approx 3.37\n```"


@pytest.mark.parametrize(
    ("rows", "line", "reply"),
    [
        # jordan#25-27: "no im good. thx calc bot", then the next worked answer offered again.
        (
            [
                _row("user", "last one: find dy/dx if x^2 + y^2 = 25"),
                _row("assistant", with_practice_offer(_DYDX, "en")),
                _row("user", "no im good. thx calc bot"),
                _row("assistant", "Anytime! Good luck with the rest of your homework."),
            ],
            "wait actually chem quick. how many grams in 2.5 moles of NaCl",
            _NACL,
        ),
        # jordan#128-129: the offer left untaken, a question on about the same problem got
        # it again under its answer.
        (
            [
                _row("user", "perfect. quick chem q, whats the ph of 0.01 M HCl"),
                _row("assistant", with_practice_offer(_PH, "en")),
            ],
            "What if the acid was weak instead?",
            _WEAK,
        ),
    ],
)
def test_no_second_offer_while_one_is_recent(rows: list[Any], line: str, reply: str) -> None:
    """Round-2 chat test (2026-12-06): one offer stands until it is taken, turned down or
    three replies old; the next worked answers end on their own answer."""
    state = _state(reply, instant=reply, verified=object(), line=line)
    state.ctx.recent_messages = rows
    assert offer_practice(state) == reply


def test_the_offer_comes_back_once_the_last_one_is_four_replies_back() -> None:
    def with_offer_back(replies_back: int) -> Any:
        rows = [_row("assistant", with_practice_offer(_PH, "en"))]
        rows += [_row("assistant", "Sure.")] * (replies_back - 1)
        state = _state(_ANSWER, instant=_ANSWER, verified=object())
        state.ctx.recent_messages = rows
        return state

    assert offer_practice(with_offer_back(3)) == _ANSWER
    assert offer_practice(with_offer_back(4)).rstrip().endswith(OFFERS["en"])


def test_a_reaction_to_a_practice_card_keeps_the_problem_open() -> None:
    """QA chat, 2026-12-10: "ok" after a practice card got a goodbye. Beside a reaction to the
    card the last reply set, the note says the problem stays theirs; beside a thanks for
    anything else it does not (review of #3004)."""
    from app.modules.chat.practice_offer import follow_note
    from app.modules.chat.prompt_constants.conversation import FOLLOW_NOTES, OPEN_PROBLEM_NOTE

    card = '```quiz\n{"question": "F?", "options": ["1 N", "2 N"], "answer": 1, "plain": true}\n```'

    def ctx(last: str) -> Any:
        return SimpleNamespace(recent_messages=[_row("assistant", last)])

    assert OPEN_PROBLEM_NOTE in (follow_note(ctx(f"Try this.\n\n{card}"), "react") or "")
    assert follow_note(ctx("Paris is the capital of France."), "react") == FOLLOW_NOTES["react"]
    assert follow_note(ctx(card), "explain") == FOLLOW_NOTES["explain"]


@pytest.mark.asyncio
async def test_manual_board_leaves_one_offer_after_the_answer() -> None:
    line = "I want to try counting 2+3"
    lesson = await counting_lesson("2+3", Settings(math_tools_enabled=True), mode="try", line=line)
    assert lesson
    verified, reply = lesson
    saved = offer_practice(_state(reply, instant=reply, verified=verified, line=line))
    assert saved.rstrip().endswith("Want to watch me do it?")
    assert saved.count("?") == 1
