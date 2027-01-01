"""A worksheet's reply answers every question, or says which it leaves open."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest

from app.core import readings
from app.core.config import Settings
from app.modules.chat.finalize import finalize_passes, missing_answers
from app.modules.chat.finalize.missing_answers import answer_missing_questions, name_open_questions
from app.modules.chat.open_questions import open_questions_line
from app.modules.chat.practice_offer import offer_practice
from app.modules.chat.prompt_constants.multi_part import multi_part_contract
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.chat.turn_prep.reading import read_turn_message

_SETTINGS = Settings.model_validate({})
_MESSAGE = (
    "1. What is osmosis?\n2. Who wrote Hamlet?\n3. What is the capital of Peru?\n"
    "4. What causes rain?"
)


class _Model:
    """Writes ``reply``, and keeps what it was asked."""

    def __init__(self, reply: str, *, finish: str = "stop", hangs: bool = False) -> None:
        self.reply, self.finish, self.hangs = reply, finish, hangs
        self.asked: list[str] = []

    async def stream_chat_completion(self, **call: Any) -> AsyncIterator[str]:
        self.asked.append(call["messages"][-1]["content"])
        for token in self.reply.splitlines(keepends=True):
            yield token
        if self.hangs:
            await asyncio.sleep(60)
        call["stream_meta"]["finish_reason"] = self.finish


async def _state(reply: str, model: _Model, *, message: str = _MESSAGE, **changes: Any) -> Any:
    readings.begin_turn()
    await read_turn_message(message, [], _SETTINGS)
    ctx = SimpleNamespace(
        user_message_content=message,
        prompt_messages=[{"role": "user", "content": message}],
        model="free-chat",
        max_output_tokens=100,
        fallback_models=[],
        thinking=False,
        worked_language=None,
        user=None,
        recent_messages=None,
        worked=None,
        instant_reply=None,
    )
    fields: dict[str, Any] = {
        "server_text": False,
        "was_cancelled": False,
        "cut_off": False,
        "settings": _SETTINGS,
        "should_cancel": None,
        "on_status": None,
        "usage": {},
        "outcome": SimpleNamespace(completion=None),
        "open_questions": (),
        **changes,
    }
    return SimpleNamespace(text=reply, ctx=ctx, deps=SimpleNamespace(llm=model), **fields)


def _reply(*labels: str) -> str:
    return "\n\n---\n\n".join(f"### {label}. Title {label}\n\nAnswer {label}." for label in labels)


async def test_a_question_left_out_is_answered_in_its_place(
    thread_sympy_executor: None,
) -> None:
    model = _Model(_reply("3"))
    state = await _state(_reply("1", "2", "4"), model)

    assert await answer_missing_questions(state) == _reply("1", "2", "3", "4")
    assert "capital of Peru" in model.asked[0] and "Hamlet" not in model.asked[0]
    assert state.open_questions == ()


async def test_a_whole_reply_asks_no_model(thread_sympy_executor: None) -> None:
    model = _Model("")
    reply = _reply("1", "2", "3", "4")

    assert await answer_missing_questions(await _state(reply, model)) == reply
    assert not model.asked


@pytest.mark.parametrize(
    "reply",
    [
        "Osmosis moves water; Shakespeare wrote Hamlet; Lima; and clouds cool.",
        "### Osmosis\n\nWater.\n\n### Hamlet\n\nShakespeare.",
        "### 1. Osmosis\n\nWater.\n\n### 1. Osmosis again\n\nWater.",
    ],
)
async def test_a_reply_that_does_not_name_its_questions_stands(
    thread_sympy_executor: None, reply: str
) -> None:
    model = _Model(_reply("2"))

    assert await answer_missing_questions(await _state(reply, model)) == reply
    assert not model.asked


async def test_a_line_per_question_gets_its_missing_line(thread_sympy_executor: None) -> None:
    state = await _state("1. Water moves.\n3. Lima\n4. Cooling air.", _Model("2. **Shakespeare**"))

    text = await answer_missing_questions(state)

    assert [line for line in text.splitlines() if line] == [
        "1. Water moves.", "2. **Shakespeare**", "3. Lima", "4. Cooling air.",
    ]  # fmt: skip


async def test_a_heading_with_nothing_under_it_is_unanswered(thread_sympy_executor: None) -> None:
    reply = _reply("1", "2", "3", "4").replace("Answer 2.", "")
    state = await _state(reply, _Model(_reply("2")))

    assert await answer_missing_questions(state) == _reply("1", "2", "3", "4")


async def test_a_reply_cut_off_is_finished(thread_sympy_executor: None) -> None:
    """The answer it was writing when it ran out of room is written again, whole."""
    reply = f"{_reply('1', '2')}\n\n---\n\n### 3. Title 3\n\nAns"
    state = await _state(
        reply,
        _Model(_reply("3", "4")),
        cut_off=True,
        outcome=SimpleNamespace(completion="interrupted"),
    )

    assert await answer_missing_questions(state) == _reply("1", "2", "3", "4")
    assert state.outcome.completion is None


@pytest.mark.parametrize("model", [{"finish": "length"}, {"hangs": True}])
async def test_an_answer_itself_cut_off_is_named_not_shown(
    thread_sympy_executor: None, model: dict[str, Any]
) -> None:
    settings = _SETTINGS.model_copy(update={"missing_answers_timeout_seconds": 0.05})
    state = await _state(_reply("1", "2"), _Model(_reply("3", "4"), **model), settings=settings)

    state.text = await answer_missing_questions(state)

    assert state.text == _reply("1", "2", "3")
    assert name_open_questions(state).endswith("Still to answer: 4. Want me to do them now?")


async def test_a_question_short_of_one_of_its_parts_is_answered_again(
    thread_sympy_executor: None,
) -> None:
    message = (
        "1. A car goes 30 m in 3 s.\n(a) What is its speed?\n(b) How far does it go in 9 s?\n"
        "2. What is osmosis?"
    )
    whole = "### 1. Car\n\n**(a)** 10 m/s\n\n**(b)** 90 m"
    model = _Model(whole)
    state = await _state(
        "### 1. Car\n\n**(a)** 10 m/s\n\n### 2. Osmosis\n\nWater.", model, message=message
    )

    assert await answer_missing_questions(state) == f"{whole}\n\n### 2. Osmosis\n\nWater."


@pytest.mark.parametrize("fails", [False, True])
async def test_a_saved_reply_holds_the_added_answer_or_stays_as_written(
    thread_sympy_executor: None, monkeypatch: pytest.MonkeyPatch, fails: bool
) -> None:
    passes: list[str] = []

    async def run(state: Any) -> bool:
        passes.append(state.raw)
        return True

    async def broken(state: Any) -> str:
        raise RuntimeError

    monkeypatch.setattr(finalize_passes, "run_finalize_passes", run)
    if fails:
        monkeypatch.setattr(missing_answers, "answer_missing_questions", broken)
    state = await _state("", _Model(_reply("3")))
    monkeypatch.setattr(
        finalize_passes, "_todo_pass", lambda done: asyncio.sleep(0, result=done.text)
    )
    text = await finalize_passes.enrich_final_content(
        state.deps,
        _SETTINGS,
        state.ctx,
        assistant_text=_reply("1", "2", "4"),
        usage={},
        outcome=None,
        was_cancelled=False,
        should_cancel=None,
    )

    assert text == (_reply("1", "2", "4") if fails else _reply("1", "2", "3", "4"))
    assert passes == [text]


@pytest.mark.parametrize("changes", [{"was_cancelled": True}, {"server_text": True}])
async def test_a_stopped_or_server_reply_is_left_alone(
    thread_sympy_executor: None, changes: dict[str, Any]
) -> None:
    model = _Model(_reply("3"))

    assert await answer_missing_questions(await _state(_reply("1"), model, **changes)) == _reply(
        "1"
    )
    assert not model.asked


async def test_questions_past_twenty_are_offered(thread_sympy_executor: None) -> None:
    message = "\n".join(f"{n}. What is {n} + 1?" for n in range(1, 35))
    plan = plan_turn(message)
    contract = multi_part_contract(plan, [])

    assert len(plan.parts) == 20
    assert '20. "What is 20 + 1?"' in contract and "21" not in contract
    assert "later questions" in contract

    state = await _state(_reply(*map(str, range(1, 21))), _Model(""), message=message)
    assert name_open_questions(state).endswith(
        "Still to answer: 21\u201334. Want me to do them now?"
    )


@pytest.mark.parametrize("language", ["en", "es", "fr", "pt", "ru", "tr", "am", "hi"])
def test_the_line_names_what_is_open_in_each_language(language: str) -> None:
    line = open_questions_line(["7.", "(b)"], ["21."], language)

    assert line is not None and "7, (b), 21" in line
    assert open_questions_line([], [], language) is None


async def test_a_mistyped_label_the_reply_copied_is_answered(thread_sympy_executor: None) -> None:
    model = _Model(_reply("2"))
    message = _MESSAGE.replace("2. Who", "w. Who")
    reply = _reply("1", "w", "3", "4")

    assert await answer_missing_questions(await _state(reply, model, message=message)) == reply
    assert not model.asked


@pytest.mark.parametrize(
    ("answered", "cut_off", "named"),
    [(25, False, None), (23, False, "24, 25"), (25, True, "25"), (20, False, "21\u201325")],
)
async def test_only_the_questions_the_reply_did_not_reach_are_offered(
    thread_sympy_executor: None, answered: int, cut_off: bool, named: str | None
) -> None:
    message = "\n".join(f"{n}. What is the capital of country {n}?" for n in range(1, 26))
    reply = _reply(*(str(n) for n in range(1, answered + 1)))
    state = await _state(reply, _Model(""), message=message, cut_off=cut_off)

    text = name_open_questions(state)

    assert (text == reply) if named is None else f"Still to answer: {named}." in text
    assert bool(state.open_questions) is (named is not None)


@pytest.mark.parametrize("written", ["Answer 4 with no label.", "### 4. Title 4"])
async def test_an_answer_that_cannot_be_used_leaves_its_question_named(
    thread_sympy_executor: None, written: str
) -> None:
    state = await _state(_reply("1", "2", "3"), _Model(written))
    state.text = await answer_missing_questions(state)

    assert state.open_questions == ("4.",)
    assert "Still to answer: 4." in name_open_questions(state)
    assert offer_practice(state) == state.text


async def test_a_letter_in_the_working_is_no_part_left_out(thread_sympy_executor: None) -> None:
    message = (
        "1. A car starts from rest. a) Find its speed. b) Find its distance.\n2. What is osmosis?"
    )
    model = _Model("")
    reply = "### 1. Car\n\nLet a be the acceleration a. It is 4, and f(a) is 50.\n\n### 2. Osmosis\n\nWater."
    assert await answer_missing_questions(await _state(reply, model, message=message)) == reply
    assert not model.asked


async def test_an_answers_own_last_part_is_not_the_next_question(
    thread_sympy_executor: None,
) -> None:
    model = _Model("4. Lima.")
    reply = "1. One.\n\n2. Two.\n\n3. Gases:\n\na) Neon and argon\n\nHope this helps!"
    text = await answer_missing_questions(await _state(reply, model))

    assert model.asked and "Hope this helps" not in text and text.endswith("Lima.")


def test_left_over_questions_not_in_a_row_are_listed() -> None:
    line = open_questions_line([], ["21.", "23.", "24.", "25."], "en")
    assert line is not None and "21, 23, 24, 25" in line


async def test_a_stop_ends_the_extra_call_while_the_model_is_silent(
    thread_sympy_executor: None,
) -> None:
    stopped = asyncio.Event()
    asyncio.get_running_loop().call_later(0.05, stopped.set)
    state = await _state(_reply("1", "2"), _Model("", hangs=True), should_cancel=stopped.is_set)
    async with asyncio.timeout(5):  # the model would hold it a minute
        assert await answer_missing_questions(state) == _reply("1", "2")


async def test_numbered_hint_leaves_the_remaining_questions_to_the_student(
    thread_sympy_executor: None,
) -> None:
    model = _Model(_reply("2"))
    clue = "1. Which operation would undo the +3?"
    state = await _state(
        clue, model, message="1. What is x if 2x + 3 = 11?\n2. What is y if 3y - 4 = 8?"
    )
    state.ctx.guided_hint = True
    assert await answer_missing_questions(state) == clue
    assert model.asked == [] and state.open_questions == ()
    state.ctx.guided_hint = False
    await answer_missing_questions(state)
    assert model.asked
