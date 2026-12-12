"""The to-do pass: chat reads to-dos and never writes them (owner, 2026-11-27).

A question about what is saved is answered from the rows. A one-request reply that writes
the old fence or the button for a request becomes the line and button that open To-do, in
the user's language. Every other reply is kept, less any sentence that says a reminder or
to-do was set, changed or will fire; when one goes, the line and button follow.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.finalize.finalize_todos import apply_todo_pass
from app.modules.chat.prompt.prompt_window import strip_prompt_owned_fences
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.todos.chat_language import todo_screen_answer, todo_screen_line
from app.tests.modules.chat.chat_test_support import turn_deps

_LINK = "```todo_link\n```"
_EN = todo_screen_answer("en")
_ES = todo_screen_answer("es")
_AM = todo_screen_answer("am")
_FENCE = '```reminder\n{"title": "Call mom", "due_at": "2026-10-24T09:00:00"}\n```'


@asynccontextmanager
async def _session() -> Any:
    yield MagicMock()


def _deps(read_back: AsyncMock | None = None) -> Any:
    reads = read_back or AsyncMock(return_value="Call mom — Tuesday, Oct 20, 6:00 PM.")
    return turn_deps(session_factory=_session, todos=SimpleNamespace(read_back=reads))


def _ctx(
    message: str,
    locale: str = "en",
    prior_reply: str | None = None,
    read: TurnDecision | None = None,
) -> StreamContext:
    """The turn, with the reply before it and the turn's read when given."""
    earlier = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": prior_reply}]
    return cast(
        StreamContext,
        SimpleNamespace(
            user=MagicMock(timezone="UTC", locale=locale),
            user_id=uuid4(),
            chat_id=uuid4(),
            user_timezone="Africa/Nairobi",
            user_message_content=message,
            stored_user_message=None,
            live_read=_settled(read) if read is not None else None,
            prompt_messages=[
                *(earlier if prior_reply else []),
                {"role": "user", "content": message},
            ],
        ),
    )


def _settled(read: TurnDecision) -> asyncio.Future[TurnDecision | None]:
    future: asyncio.Future[TurnDecision | None] = asyncio.get_running_loop().create_future()
    future.set_result(read)
    return future


def _read(*, todos: bool | None) -> TurnDecision:
    return TurnDecision(live=False, subject="everyday", todos=todos)


async def _pass(message: str, reply: str, **kwargs: Any) -> str:
    deps = kwargs.pop("deps", None) or _deps()
    return await apply_todo_pass(deps, Settings(), _ctx(message, **kwargs), reply)


@pytest.mark.asyncio
async def test_a_read_is_answered_from_the_saved_rows() -> None:
    read_back = AsyncMock(return_value="Call mom — Tuesday, Oct 20, 6:00 PM.")
    deps = _deps(read_back)
    # The model's list, a reminder it invented included, is never shown.
    out = await _pass("what's on my to-do list?", "You have: buy a boat at 5pm.", deps=deps)
    assert out == "Call mom — Tuesday, Oct 20, 6:00 PM."
    read_back.assert_awaited_once()
    assert read_back.call_args.args[2] == "Africa/Nairobi"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        # 500-turn chat test, 2026-12-03: each went to the model, which said it could not see
        # the list, or listed an item it made up from the chat.
        "oh ok. whats on my to do list rn",
        "do i have anything on my to do list",
        "ok cool. totally different, whats on my to do list this week",
        "the exam is saturday not friday lmao. whatever its fine. whats on my to do list rn",
    ],
)
async def test_a_read_the_turns_read_calls_one_is_answered_from_the_rows(message: str) -> None:
    read_back = AsyncMock(return_value="Nothing scheduled.")
    out = await _pass(
        message, "I can't see your To-do list here.", deps=_deps(read_back), read=_read(todos=True)
    )
    assert out == "Nothing scheduled."
    read_back.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "locale"),
    [("¿qué tengo en mi lista de tareas?", "es"), ("что у меня в списке задач?", "en")],
)
async def test_a_list_question_in_another_language_is_the_models(message: str, locale: str) -> None:
    """The rows are read back in English (review of #2759): the model answers in the user's
    language, from the list in its prompt."""
    read_back = AsyncMock(return_value="Nothing scheduled.")
    reply = "Tu lista de tareas está vacía."
    out = await _pass(message, reply, deps=_deps(read_back), locale=locale, read=_read(todos=True))
    assert out == reply
    read_back.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_read_says_when_a_list_word_asks_nothing_saved() -> None:
    """The word rules would read "what's scheduled for tomorrow" back; a read that calls it no
    question about the list leaves the reply."""
    read_back = AsyncMock(return_value="Nothing scheduled.")
    reply = "Your physics test is tomorrow, per what you said."
    out = await _pass(
        "whats scheduled for tomorrow", reply, deps=_deps(read_back), read=_read(todos=False)
    )
    assert out == reply
    read_back.assert_not_awaited()


@pytest.mark.asyncio
async def test_with_no_answer_from_the_read_the_word_rules_read_the_list() -> None:
    read_back = AsyncMock(return_value="Nothing scheduled.")
    out = await _pass("what are my todos", "x", deps=_deps(read_back), read=_read(todos=None))
    assert out == "Nothing scheduled."


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        # daniel#108 and #109: the fence opened mid-line, and the close-fences pass's stray one
        # after it; the phone showed no button.
        "You can add that in To-do — Monday morning, call Mateo's pediatrician about the "
        "allergy referral. ```todo_link\n```\n```",
        "Ah, sorry about that — here it is again. ```todo_link\n```\n```",
    ],
)
async def test_a_broken_button_the_model_wrote_is_the_servers_own(reply: str) -> None:
    out = await _pass("ok thanks. can you remind me to call his pediatrician monday morning", reply)
    assert out.endswith(f"\n\n{_LINK}")
    assert out.count("```") == 2
    assert out.split("\n\n")[0] == reply.split(" ```")[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "reply", "answer"),
    [
        ("can you make sure I don't forget to call mom", f"Sure!\n\n{_FENCE}", f"Sure!\n\n{_EN}"),
        ("ነገ እናቴን እንድደውል አስታውሰኝ", _FENCE, _AM),
    ],
)
async def test_an_old_card_goes_and_the_todo_line_follows(
    message: str, reply: str, answer: str
) -> None:
    assert await _pass(message, reply) == answer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "reply"),
    [
        ("cancel my dentist", f"I can't change that here.\n\n{_LINK}"),
        # Review 2 of #2619: a model reply is never replaced whole; its own button stays.
        ("make me a to-do list for my move", f"Here's a start: pack, label boxes.\n\n{_LINK}"),
    ],
)
async def test_a_button_the_model_wrote_keeps_its_reply(message: str, reply: str) -> None:
    assert await _pass(message, reply) == reply


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "reply", "kept"),
    [
        (
            "mark call mom as done",
            "Done! I've marked your **call mom** reminder as complete. Anything else?",
            "Done! Anything else?",
        ),
        (
            "remind me about the parent-teacher meeting on friday",
            "Got it — I'll remind you Friday about the meeting.",
            "",
        ),
        (
            "Could you delete my dentist reminder?",
            "Done! I've deleted your dentist reminder.",
            "Done!",
        ),
    ],
)
async def test_a_false_claim_goes_and_the_line_follows(message: str, reply: str, kept: str) -> None:
    out = await _pass(message, reply)
    assert out == (f"{kept}\n\n{_EN}" if kept else _EN)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "reply", "prior"),
    [
        # Review of #2619: an ordinary reply is never replaced, whatever came before it.
        ("explain photosynthesis", "The sugar is then moved through the phloem.", _EN),
        ("now add type hints", "Done — added type hints to every function.", "Done: Milk."),
        (
            "add sunscreen to the list",
            "Done! Here's the updated list:\n\n- Sunscreen\n- Hat",
            "- Hat",
        ),
        ("Give me a gym workout plan", "## Plan\n\n1. Squats\n\nWhen do you usually train?", None),
        (
            "Write a reminder email to my team asking which day works for the review",
            "```email\nSubject: Review\n\nWhich day works best?\n```",
            None,
        ),
        ("make me a to-do list for my move", "1. Book movers\n\nWhen is your moving date?", None),
        # A question about a saved row may say it is set: that is true.
        ("is my dentist appointment still on?", "Yes, it's set for Friday at 3 PM.", None),
    ],
)
async def test_an_ordinary_reply_is_kept(message: str, reply: str, prior: str | None) -> None:
    assert await _pass(message, reply, prior_reply=prior) == reply


@pytest.mark.asyncio
async def test_a_multi_part_reply_keeps_its_answer_and_its_own_button() -> None:
    reply = f"The capital of France is **Paris**.\n\nYou can add it yourself in To-do.\n\n{_LINK}"
    out = await _pass("What is the capital of France, and remind me to call mom at 6pm", reply)
    assert out == reply


@pytest.mark.asyncio
async def test_a_multi_part_claim_goes_and_the_line_follows_once() -> None:
    out = await _pass(
        "What is the capital of France, and remind me to call mom at 6pm",
        "The capital of France is **Paris**.\n\nI've set a reminder to call mom at 6 PM.",
    )
    assert out == f"The capital of France is **Paris**.\n\n{_EN}"


@pytest.mark.asyncio
async def test_an_offer_to_set_a_reminder_goes_from_any_reply() -> None:
    out = await _pass(
        "how do I make sourdough?",
        "Mix flour and water, then wait a week. Want me to set a reminder to feed it?",
    )
    assert out == "Mix flour and water, then wait a week."


@pytest.mark.asyncio
async def test_a_reply_that_was_only_an_offer_sends_the_user_to_todo() -> None:
    reply = "Want me to add **Buy milk** to your reminders?"
    assert await _pass("buy milk", reply) == _EN


@pytest.mark.asyncio
async def test_a_remember_turn_claims_no_to_do() -> None:
    out = await _pass(
        "remember that I want to try cacio e pepe again",
        "Noted! I've added that to your to-do list so you don't forget.",
    )
    assert "to-do list" not in out.split("\n\n")[0]


@pytest.mark.asyncio
async def test_a_failure_keeps_the_finished_reply() -> None:
    deps = _deps(AsyncMock(side_effect=RuntimeError("db")))
    out = await _pass("what's on my to-do list?", "You have none.", deps=deps)
    assert out == "You have none."


def test_an_old_card_reaches_the_model_as_the_todo_line() -> None:
    card = '```reminder_proposal\n{"proposal_id": "p1", "items": []}\n```'
    assert strip_prompt_owned_fences(f"Sure.\n\n{card}") == f"Sure.\n\n{todo_screen_line('en')}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        # Review of #2759: a closed fence with a label in it, and one closed on its own line.
        (
            "You can do it in To-do.\n```todo_link\nOpen To-do\n```\nAnything else?",
            "You can do it in To-do.\nAnything else?",
        ),
        ("Tap ```todo_link``` to open it.", "Tap to open it."),
        # Local review of the merged #2759: a broken button's closing line, with text after it,
        # once and as the close-fences pass leaves it.
        ("You can add it there. ```todo_link\n```\nAnything else?", None),
        (
            "You can add it there. ```todo_link\n```\nAnything else?\n```\n",
            "You can add it there.\nAnything else?",
        ),
    ],
)
async def test_any_button_the_model_wrote_goes_whole(reply: str, kept: str | None) -> None:
    out = await _pass("ok thanks. can you remind me to call his pediatrician monday morning", reply)
    assert out.endswith(f"\n\n{_LINK}")
    assert out.count("```") == 2
    assert "Open To-do" not in out
    body = out[: -len(_LINK)].strip()
    assert body == (kept or "You can add it there.\nAnything else?")


@pytest.mark.asyncio
async def test_a_broken_button_leaves_the_code_after_it_alone() -> None:
    """Local review of the merged #2759: "Example:" and its code rendered inside one stray
    block, the broken button's closing line left behind as an opener."""
    reply = "Add it there. ```todo_link\n```\n\nExample:\n```python\nprint(1)\n```"
    out = await _pass("can you remind me to call mom", reply)
    assert out == f"Add it there.\n\nExample:\n```python\nprint(1)\n```\n\n{_LINK}"


@pytest.mark.asyncio
async def test_an_empty_fence_of_the_replys_own_stays() -> None:
    """Only the button's closers go (local review of the merged #2759)."""
    reply = "Steps:\n```\n```\nAdd it. ```todo_link"
    out = await _pass("can you remind me to call mom", reply)
    assert out == f"Steps:\n```\n```\nAdd it.\n\n{_LINK}"


def test_a_copied_list_of_the_screens_names_is_cut() -> None:
    """QA chat, 2026-12-11: "add buy milk to it" got the rule's whole list of the To-do
    screen's names in eight languages."""
    from app.modules import todos
    from app.modules.chat.finalize.finalize_todos import _without_screen_names

    reply = f'You can add "Buy milk" in To-do {todos.TODO_SCREEN_NAMES}.'
    assert _without_screen_names(reply) == 'You can add "Buy milk" in To-do.'
    assert _without_screen_names("Open To-do to add it.") == "Open To-do to add it."
