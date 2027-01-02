"""A model reads how to handle a message (``turn_decision``): live facts, subject, effort,
picture and follow-up."""

from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace
from typing import Any, get_args
from unittest.mock import AsyncMock, patch

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.gateways.litellm_gateway import _call_kwargs
from app.gateways.stream_tool_calls import ToolOffer
from app.models import model_catalog
from app.modules.chat.decision import decider_read, picture_read, turn_decision
from app.modules.chat.decision.turn_decision import Follow, Picture, Subject, TurnDecision
from app.tests.fakes import isolated_settings

_SETTINGS = isolated_settings(web_search_enabled=True, mcp_tool_loop_enabled=True)
_STRUCTURED = "app.gateways.structured_completion.complete_structured"


@pytest.fixture(autouse=True)
def no_decider(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Decider gives no answer unless a test says so: the text read decides."""
    monkeypatch.setattr(decider_read, "decide_turn", AsyncMock(return_value=None))


class _NoRedis:
    """A Redis client whose every command fails as an unreachable Redis does."""

    def __getattr__(self, name: str) -> Any:
        raise RedisConnectionError("no Redis in these tests")


@pytest.fixture(autouse=True)
def under_the_spend_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.core.redis.get_redis_client", _NoRedis)
    monkeypatch.setattr("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False))


@pytest.mark.asyncio
async def test_no_read_past_the_spend_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.quota.global_spend_exceeded", AsyncMock(return_value=True))
    ask = AsyncMock()
    with patch(_STRUCTURED, ask):
        assert (
            await turn_decision.read_decision(_SETTINGS, "who won the last world cup", earlier=[])
            is None
        )
    ask.assert_not_awaited()


@pytest.mark.parametrize("live", [True, False])
@pytest.mark.asyncio
async def test_the_read_is_the_models_answer(live: bool) -> None:
    ask = AsyncMock(return_value=TurnDecision(live=live))
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(
            _SETTINGS, "who won the last world cup", earlier=[]
        )
    assert read is not None and read.live is live
    assert ask.await_args is not None
    messages = ask.await_args.kwargs["messages"]
    assert messages[0]["role"] == "system" and "Today is" in messages[0]["content"]
    assert messages[-1] == {
        "role": "user",
        "content": "The user's last message: who won the last world cup",
    }


@pytest.mark.asyncio
async def test_a_follow_up_is_read_with_the_turns_before_it_quoted() -> None:
    """After a chat about a MacBook Air's battery, "How much" was searched as an iPhone
    battery's cost when the read saw one reply; and given the chat as turns, a model
    answered the user instead of judging the message."""
    ask = AsyncMock(return_value=TurnDecision(live=True))
    recent = [
        SimpleNamespace(role="user", content="Macbook air"),
        SimpleNamespace(role="assistant", content="A MacBook Air has no fan."),
        SimpleNamespace(role="user", content="Can I replace the battery myself?"),
        SimpleNamespace(role="assistant", content="You can, but it's fiddly."),
    ]
    with patch(_STRUCTURED, ask):
        await turn_decision.read_decision(
            _SETTINGS, "How much", earlier=turn_decision.earlier_turns(recent)
        )
    assert ask.await_args is not None
    messages = ask.await_args.kwargs["messages"]
    assert [message["role"] for message in messages] == ["system", "user"]
    assert messages[1]["content"] == (
        "Earlier turns:\nUser: Macbook air\nAssistant: A MacBook Air has no fan.\n"
        "User: Can I replace the battery myself?\nAssistant: You can, but it's fiddly.\n\n"
        "The user's last message: How much"
    )


def test_the_read_sees_the_last_two_exchanges_each_cut_short() -> None:
    recent = [
        SimpleNamespace(role="user", content="first"),
        SimpleNamespace(role="assistant", content="first reply"),
        SimpleNamespace(role="system", content="a note"),
        SimpleNamespace(role="user", content="second"),
        SimpleNamespace(role="assistant", content="x" * 1000),
        SimpleNamespace(role="user", content="third"),
        SimpleNamespace(role="assistant", content="   "),
        SimpleNamespace(role="assistant", content="third reply"),
    ]
    assert turn_decision.earlier_turns(recent) == [
        ("user", "second"),
        ("assistant", "x" * 400),
        ("user", "third"),
        ("assistant", "third reply"),
    ]
    assert turn_decision.earlier_turns(None) == []


def test_the_instructions_ask_for_every_field_in_order() -> None:
    """The read's example answer holds each field the schema reads, in its order, and parses."""
    system = turn_decision.decision_messages("hi", [])[0]["content"]
    example = json.loads(system.split("Example: ")[-1].rstrip(". \n"))
    assert list(example) == [
        "asked",
        "query",
        "day",
        "live",
        "subject",
        "think",
        "hard",
        "picture",
        "follow",
    ]
    assert set(example) <= set(TurnDecision.model_fields)
    assert TurnDecision.model_validate(example).effort == "none"


@pytest.mark.parametrize(
    ("live", "asked", "searches"),
    [(True, False, True), (False, True, True), (False, False, False)],
)
def test_a_live_answer_or_an_asked_search_searches(live: bool, asked: bool, searches: bool) -> None:
    assert TurnDecision(live=live, asked=asked).searches is searches


@pytest.mark.parametrize("answer", [None, RuntimeError("provider down")])
@pytest.mark.asyncio
async def test_no_read_is_no_answer(answer: Any) -> None:
    ask = (
        AsyncMock(side_effect=answer)
        if isinstance(answer, Exception)
        else AsyncMock(return_value=None)
    )
    with patch(_STRUCTURED, ask):
        assert await turn_decision.read_decision(_SETTINGS, "hi", earlier=[]) is None


@pytest.mark.asyncio
async def test_an_empty_message_is_never_read() -> None:
    ask = AsyncMock()
    with patch(_STRUCTURED, ask):
        assert await turn_decision.read_decision(_SETTINGS, "  ", earlier=[]) is None
    ask.assert_not_awaited()


def test_no_read_starts_while_it_is_off() -> None:
    settings = isolated_settings(live_read_enabled=False)
    assert (
        turn_decision.start_turn_decision(settings, "who won the last world cup", recent=None)
        is None
    )


@pytest.mark.asyncio
async def test_search_off_still_reads_the_turn() -> None:
    """The lane and the thinking come from the read too, so web search off keeps it."""
    ask = AsyncMock(return_value=TurnDecision(live=False))
    settings = isolated_settings(web_search_enabled=False, live_read_enabled=True)
    with patch(_STRUCTURED, ask):
        task = turn_decision.start_turn_decision(settings, "solve 2x + 5 = 17", recent=None)
        assert task is not None
        assert await task is not None


@pytest.mark.asyncio
async def test_a_slow_read_counts_as_none() -> None:
    async def slow() -> TurnDecision | None:
        await asyncio.sleep(5)
        return TurnDecision(live=True)

    settings = isolated_settings(live_read_wait_seconds=0.01)
    assert await turn_decision.turn_decision_result(asyncio.ensure_future(slow()), settings) is None
    assert await turn_decision.turn_decision_result(None, settings) is None


@pytest.mark.parametrize("live", [True, False])
@pytest.mark.asyncio
async def test_the_reads_answer_is_handed_on_live_or_not(live: bool) -> None:
    """A settled answer is handed on too: the reply is told it (``reply_calls``)."""

    async def read() -> TurnDecision | None:
        return TurnDecision(live=live, query="world cup winner" if live else "")

    found = await turn_decision.turn_decision_result(asyncio.ensure_future(read()), _SETTINGS)
    assert found is not None and found.live is live


def _tools(*names: str) -> list[dict[str, Any]]:
    return [{"type": "function", "function": {"name": name, "parameters": {}}} for name in names]


@pytest.mark.parametrize(
    ("require", "choice"),
    [
        ("web_search", {"type": "function", "function": {"name": "web_search"}}),
        (None, "auto"),
        # A tool the call does not carry is never required of it.
        ("generate_image", "auto"),
    ],
)
def test_a_required_tool_is_named_to_the_provider(require: str | None, choice: Any) -> None:
    kwargs, calls = _call_kwargs(
        isolated_settings(openrouter_api_key="sk-or-test"),
        model_catalog.get("everyday-chat"),
        False,
        ToolOffer(_tools("web_search", "recall_chats"), require),
    )
    assert calls is not None
    assert kwargs["tool_choice"] == choice


@pytest.mark.parametrize(
    ("think", "hard", "effort"),
    [(False, False, "none"), (False, True, "none"), (True, False, "low"), (True, True, "high")],
)
def test_the_effort_comes_from_think_and_hard(think: bool, hard: bool, effort: str) -> None:
    read = TurnDecision.model_validate({"live": False, "think": think, "hard": hard})
    assert read.effort == effort


@pytest.mark.parametrize(
    ("subject", "follow", "picture"),
    [
        # "can u show me a picture" after 7 notebooks at $2 each: the problem's, never painted.
        ("maths", "draw", "diagram"),
        ("physics", "draw", "diagram"),
        # A chemistry problem's picture is its compound.
        ("chemistry", "draw", "molecule"),
        # "make it blue" after a painting, and a painting asked beside a problem, stay paintings.
        ("everyday", "draw", "image"),
        ("physics", "none", "image"),
        ("maths", "change", "image"),
    ],
)
def test_a_request_to_see_a_problem_is_never_a_painting(
    subject: str, follow: str, picture: str
) -> None:
    read = TurnDecision.model_validate(
        {"live": False, "subject": subject, "follow": follow, "picture": "image"}
    )
    assert read.picture == picture


def test_a_read_with_no_think_has_no_effort() -> None:
    """The word rules decide the level then (``decided_turn``)."""
    assert TurnDecision(live=False).effort is None


def test_an_odd_field_drops_only_that_field() -> None:
    """A subject the schema does not name (biology) leaves the search and effort read."""
    read = TurnDecision.model_validate(
        {"live": True, "query": "q", "subject": "biology", "think": True, "picture": "map"}
    )
    assert (read.live, read.subject, read.effort, read.picture) == (True, None, "low", None)


@pytest.mark.asyncio
async def test_a_message_with_nothing_before_it_follows_nothing() -> None:
    """Asked "Solve 3x + 7 = 22" alone, the read called it a follow-up asking to solve."""
    ask = AsyncMock(return_value=TurnDecision(live=False, follow="solve"))
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(_SETTINGS, "Solve 3x + 7 = 22", earlier=[])
    assert read is not None and read.follow == "none"
    ask = AsyncMock(return_value=TurnDecision(live=False, follow="solve"))
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(
            _SETTINGS, "Do it", earlier=[("assistant", "A cart of 12 kg ... What is a?")]
        )
    assert read is not None and read.follow == "solve"


def test_the_instructions_name_every_choice_of_every_field() -> None:
    """A choice the schema takes and the instructions never name is one the read cannot
    give: each subject, picture and follow-up value is named."""
    system = turn_decision.decision_messages("hi", [])[0]["content"]
    for kind in (Subject, Picture, Follow):
        for value in get_args(kind):
            assert re.search(rf"\b{value}\b", system), value


@pytest.mark.asyncio
async def test_a_refused_read_asks_the_backup_within_the_budget() -> None:
    """The read's model was rate-limited upstream on 15-40% of calls (2026-11-10): a refusal
    comes back at once, and the backup lane reads the message inside the same wait."""
    from app.models.routing_lanes import ROUTING

    answer = TurnDecision(live=False, subject="maths")
    ask = AsyncMock(side_effect=[None, answer])
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(_SETTINGS, "solve 2x + 5 = 17", earlier=[])
    assert read is not None and read.subject == "maths"
    aliases = [call.kwargs["model_alias"] for call in ask.await_args_list]
    assert aliases == [ROUTING.live_read, ROUTING.live_read_backup]
    assert ask.await_args_list[1].kwargs["timeout_seconds"] <= _SETTINGS.live_read_timeout_seconds


@pytest.mark.asyncio
async def test_a_read_with_too_little_budget_left_asks_no_backup() -> None:
    settings = isolated_settings(live_read_timeout_seconds=0.5)
    ask = AsyncMock(return_value=None)
    with patch(_STRUCTURED, ask):
        assert await turn_decision.read_decision(settings, "hi", earlier=[]) is None
    assert ask.await_count == 1


@pytest.mark.asyncio
async def test_a_measured_model_is_asked_alone() -> None:
    ask = AsyncMock(return_value=None)
    with patch(_STRUCTURED, ask):
        await turn_decision.read_decision(_SETTINGS, "hi", earlier=[], model_alias="free-chat")
    assert ask.await_count == 1


def _fields(**over: Any) -> dict[str, Any]:
    base = {
        "subject": "everyday",
        "think": False,
        "hard": False,
        "picture": "none",
        "follow": "none",
        "live": False,
        "asked": False,
    }
    return {**base, **over}


@pytest.mark.asyncio
async def test_the_deciders_answer_is_the_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """It read the decider corpus better than the text read at a third of its time."""
    monkeypatch.setattr(
        decider_read, "decide_turn", AsyncMock(return_value=_fields(subject="physics"))
    )
    ask = AsyncMock(return_value=TurnDecision(live=False, subject="everyday"))
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(_SETTINGS, "Draw the circuit", earlier=[])
    assert read is not None and (read.subject, read.effort, read.searches) == (
        "physics",
        "none",
        False,
    )


@pytest.mark.asyncio
async def test_a_live_decision_takes_its_query_from_the_text_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Decider writes no text: the search query is the text read's, begun beside it."""
    monkeypatch.setattr(decider_read, "decide_turn", AsyncMock(return_value=_fields(live=True)))
    ask = AsyncMock(return_value=TurnDecision(live=True, query="World Cup winner"))
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(_SETTINGS, "who won the world cup", earlier=[])
    assert read is not None and read.searches and read.query == "World Cup winner"


_EARLIER = [("user", "7 notebooks at $2 each, paid with $20: the change?"), ("assistant", "$6")]


@pytest.mark.parametrize(
    ("decider", "text", "picture"),
    [
        # Read "everyday" and a painting, the problem's picture is the text read's to say.
        ({"subject": "everyday", "picture": "image"}, ("maths", "diagram"), ("maths", "diagram")),
        (
            {"subject": "chemistry", "picture": "none"},
            ("chemistry", "molecule"),
            ("chemistry", "molecule"),
        ),
        # A school subject's painting is asked of the text read too, before it is the
        # problem's diagram (review): a maths curve's picture is its graph.
        ({"subject": "maths", "picture": "image"}, ("maths", "graph"), ("maths", "graph")),
        ({"subject": "maths", "picture": "image"}, ("everyday", "image"), ("maths", "diagram")),
        # The text read names no school problem: the Decider's read stands.
        ({"subject": "everyday", "picture": "image"}, ("everyday", "image"), ("everyday", "image")),
        # The Decider names the problem's picture: nothing else is asked.
        (
            {"subject": "physics", "picture": "diagram"},
            ("everyday", "image"),
            ("physics", "diagram"),
        ),
    ],
)
@pytest.mark.asyncio
async def test_a_request_to_see_the_problem_asks_the_text_read_when_the_decider_is_unsure(
    monkeypatch: pytest.MonkeyPatch,
    decider: dict[str, str],
    text: tuple[str, str],
    picture: tuple[str, str],
) -> None:
    """ "can u show me a picture" after a homework answer: the Decider read 36 of 45 as the
    problem's picture, the text read 45 of 45 (QA round, 2026-11-22); told so itself, the
    Decider searched more turns that need none."""
    fields = _fields(follow="draw", **decider)
    monkeypatch.setattr(decider_read, "decide_turn", AsyncMock(return_value=fields))
    monkeypatch.setattr(picture_read, "_after_a_problem", AsyncMock(return_value=True))
    said = TurnDecision.model_validate(
        {"live": False, "subject": text[0], "picture": text[1], "follow": "draw"}
    )
    with patch(_STRUCTURED, AsyncMock(return_value=said)):
        read = await turn_decision.read_decision(
            _SETTINGS, "can u show me a picture", earlier=_EARLIER
        )
    assert read is not None and (read.subject, read.picture) == picture
    assert read.searches is False


@pytest.mark.parametrize(
    ("subject", "think", "hard", "effort"),
    [
        # STEM thinks only when hard: easy textbook problems were read "low" (2026-11-10).
        ("physics", 0.9, 0.5, "none"),
        ("maths", 0.9, 0.8, "high"),
        ("everyday", 0.9, 0.5, "low"),
        ("everyday", 0.9, 0.97, "high"),
        ("everyday", 0.2, 0.97, "none"),
    ],
)
def test_the_deciders_probabilities_set_the_effort(
    subject: str, think: float, hard: float, effort: str
) -> None:
    answers = {
        "subject": {"choice": subject},
        "think": {"noul": think},
        "hard": {"noul": hard},
        "picture": {"choice": "none"},
        "follow": {"choice": "draw"},
        "live": {"noul": 0.1},
        "asked": {"noul": 0.1},
    }
    fields = decider_read.decision_fields(answers, has_earlier=True)
    assert fields is not None
    read = TurnDecision(**fields)
    assert (read.effort, read.follow) == (effort, "draw")
    assert decider_read.decision_fields(answers, has_earlier=False)["follow"] == "none"  # type: ignore[index]
    assert decider_read.decision_fields({}, has_earlier=False) is None


@pytest.mark.parametrize(
    ("live", "asked", "nearly"),
    [(0.2, 0.05, True), (0.15, 0.0, True), (0.05, 0.1, False), (0.6, 0.0, False)],
)
def test_a_settled_read_close_to_live_says_so(live: float, asked: float, nearly: bool) -> None:
    """The odds ride on the read, so a reply that then denies live facts is made to search
    only when the read nearly searched (``tool_loop.live_denial``)."""
    answers = {
        "subject": {"choice": "everyday"},
        "think": {"noul": 0.1},
        "hard": {"noul": 0.1},
        "picture": {"choice": "none"},
        "follow": {"choice": "none"},
        "live": {"noul": live},
        "asked": {"noul": asked},
    }
    fields = decider_read.decision_fields(answers, has_earlier=False)
    assert fields is not None
    read = TurnDecision(**fields)
    assert read.live_odds == max(live, asked)
    assert read.nearly_live is nearly
    assert not TurnDecision(live=False).nearly_live


def test_the_live_question_judges_the_message_the_conversation_fills_in() -> None:
    """Pro phone test (2026-11-11): "Top 5 in Ethiopia" right after a search for the world's
    top universities read 0.14 live, and its "Yes" to "Do you mean the universities?" 0.06:
    rankings were no fact that changes, and a reply to the assistant's question was judged
    by its own words. The "follow-up in context" turns of ``search_need_corpus.json`` hold
    the same words live after one question and settled after another."""
    assert decider_read.LIVE_IN_CONTEXT in decider_read.QUESTIONS["live"]["instructions"]


def _slow_text_read(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """The text read as a call that never ends; the list says whether it was stopped."""
    stopped: list[bool] = []

    async def text_read(*_args: Any) -> TurnDecision | None:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            stopped.append(True)
            raise
        return None

    monkeypatch.setattr(turn_decision, "_text_read", text_read)
    return stopped


@pytest.mark.asyncio
async def test_an_answer_with_no_search_stops_the_text_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stopped = _slow_text_read(monkeypatch)

    async def decider(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        await asyncio.sleep(0.01)  # The text read is under way by the Decider's answer.
        return _fields()

    monkeypatch.setattr(decider_read, "decide_turn", decider)
    assert await turn_decision.read_decision(_SETTINGS, "hi", earlier=[]) is not None
    await asyncio.sleep(0)
    assert stopped == [True]


@pytest.mark.asyncio
async def test_a_slow_query_keeps_the_deciders_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """A live answer waits for its query only as long as the reply waits for the read: past
    that it comes back without one, its subject kept, holding the text read for the search to
    wait on (``late_query``); the text read ends within its own budget."""
    stopped = _slow_text_read(monkeypatch)
    monkeypatch.setattr(
        decider_read,
        "decide_turn",
        AsyncMock(return_value=_fields(subject="physics", live=True)),
    )
    settings = isolated_settings(live_read_wait_seconds=0.2, live_read_timeout_seconds=2.0)
    task = asyncio.ensure_future(turn_decision.read_decision(settings, "news?", earlier=[]))
    await asyncio.sleep(0.05)  # The read starts beside the turn's prep; the reply asks later.
    read = await turn_decision.turn_decision_result(task, settings)
    assert read is not None and (read.subject, read.searches, read.query) == ("physics", True, "")
    await asyncio.sleep(0)
    assert stopped == []
    held = read._query_read
    assert held is not None and not held.done()
    held.cancel()
    assert await read.late_query(1.0) is None
    assert stopped == [True]


@pytest.mark.asyncio
async def test_a_read_the_reply_gave_up_on_stops_the_text_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reply's wait cancels the read: the text read and its backup stop with it, not
    billed on (review, 2026-11-10)."""
    stopped = _slow_text_read(monkeypatch)

    async def slow_decider(*_args: Any, **_kwargs: Any) -> None:
        await asyncio.sleep(30)

    monkeypatch.setattr(decider_read, "decide_turn", slow_decider)
    task = asyncio.ensure_future(turn_decision.read_decision(_SETTINGS, "hi", earlier=[]))
    settings = isolated_settings(live_read_wait_seconds=0.05)
    assert await turn_decision.turn_decision_result(task, settings) is None
    await asyncio.sleep(0)
    assert stopped == [True]


@pytest.mark.parametrize(
    ("odds", "work"), [(0.97, True), (0.54, True), (0.21, False), (None, None)]
)
def test_the_deciders_work_odds_set_the_layout(odds: float | None, work: bool | None) -> None:
    """Whether the reply works a result out (``decided_turn``); unanswered, the rules decide."""
    answers: dict[str, Any] = {
        "subject": {"choice": "maths"},
        "think": {"noul": 0.1},
        "hard": {"noul": 0.1},
        "picture": {"choice": "none"},
        "follow": {"choice": "none"},
        "live": {"noul": 0.0},
        "asked": {"noul": 0.0},
    }
    if odds is not None:
        answers["work"] = {"noul": odds}
    fields = decider_read.decision_fields(answers, has_earlier=False)
    assert fields is not None
    assert TurnDecision(**fields).work is work


def _breakers(
    monkeypatch: pytest.MonkeyPatch,
    *,
    cooling: frozenset[str] = frozenset(),
    half_open: frozenset[str] = frozenset(),
    probe: bool = True,
) -> AsyncMock:
    from app.services import model_health

    monkeypatch.setattr(
        model_health,
        "read_breakers",
        AsyncMock(return_value=model_health.Breakers(cooling=cooling, half_open=half_open)),
    )
    claim = AsyncMock(return_value=probe)
    monkeypatch.setattr(model_health, "claim_probe", claim)
    return claim


@pytest.mark.asyncio
async def test_an_open_decider_breaker_is_not_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """MODEL-07: during a Decider outage every Auto turn waited its whole timeout. With its
    breaker open the text read decides at once."""
    from app.models.routing_lanes import ROUTING

    _breakers(monkeypatch, cooling=frozenset({ROUTING.decider}))
    decider = AsyncMock(return_value=_fields(subject="physics"))
    monkeypatch.setattr(decider_read, "decide_turn", decider)
    ask = AsyncMock(return_value=TurnDecision(live=False, subject="maths"))
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(_SETTINGS, "solve 2x = 4", earlier=[])
    decider.assert_not_awaited()
    assert read is not None and read.subject == "maths"


@pytest.mark.parametrize(("probe", "asked"), [(True, True), (False, False)])
@pytest.mark.asyncio
async def test_a_half_open_decider_is_asked_by_the_turn_holding_its_probe(
    monkeypatch: pytest.MonkeyPatch, probe: bool, asked: bool
) -> None:
    from app.models.routing_lanes import ROUTING

    claim = _breakers(monkeypatch, half_open=frozenset({ROUTING.decider}), probe=probe)
    decider = AsyncMock(return_value=_fields())
    monkeypatch.setattr(decider_read, "decide_turn", decider)
    with patch(_STRUCTURED, AsyncMock(return_value=TurnDecision(live=False))):
        assert await turn_decision.read_decision(_SETTINGS, "hi", earlier=[]) is not None
    claim.assert_awaited_once()
    assert decider.await_count == (1 if asked else 0)


@pytest.mark.asyncio
async def test_an_open_text_read_breaker_goes_to_the_backup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.models.routing_lanes import ROUTING

    _breakers(monkeypatch, cooling=frozenset({ROUTING.live_read}))
    ask = AsyncMock(return_value=TurnDecision(live=False, subject="maths"))
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(_SETTINGS, "solve 2x = 4", earlier=[])
    assert read is not None
    assert [call.kwargs["model_alias"] for call in ask.await_args_list] == [
        ROUTING.live_read_backup
    ]


@pytest.mark.asyncio
async def test_every_reader_open_reads_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.models.routing_lanes import ROUTING

    every = frozenset({ROUTING.decider, ROUTING.live_read, ROUTING.live_read_backup})
    _breakers(monkeypatch, cooling=every)
    decider = AsyncMock(return_value=_fields())
    monkeypatch.setattr(decider_read, "decide_turn", decider)
    ask = AsyncMock()
    with patch(_STRUCTURED, ask):
        assert await turn_decision.read_decision(_SETTINGS, "hi", earlier=[]) is None
    decider.assert_not_awaited()
    ask.assert_not_awaited()


@pytest.mark.asyncio
async def test_drop_read_stops_a_running_read_and_leaves_a_finished_one() -> None:
    running = asyncio.ensure_future(asyncio.sleep(30))
    turn_decision.drop_read(running)
    await asyncio.sleep(0)
    assert running.cancelled()
    finished = asyncio.ensure_future(asyncio.sleep(0, result=None))
    await finished
    turn_decision.drop_read(finished)
    assert not finished.cancelled()
    turn_decision.drop_read(None)


def test_the_reply_just_before_the_message_is_read_further() -> None:
    # "Where is the golf" after a news reply whose fourth point was the golf course searched
    # "golf course near me" (2026-11-15): the course was past the first 400 characters.
    recent = [
        SimpleNamespace(role="user", content="y" * 1000),
        SimpleNamespace(role="assistant", content="x" * 2000),
    ]
    # Its start, and its end, where a question or an offer is (2026-11-21).
    assert turn_decision.earlier_turns(recent) == [
        ("user", "y" * 400),
        ("assistant", "x" * 1100 + " … " + "x" * 400),
    ]


def test_the_read_sees_the_practice_card_a_long_reply_ends_on() -> None:
    """The owner's chat (2026-11-14): Lesson 2's card sat past the first 400 characters, so
    the read judged "1.2 times 10 to the 24?" without the question it answered."""
    lesson = (
        "### Lesson 2: Moles and particles\n\n"
        # Past the 1,500 characters the reply just before the message is read to.
        + "Since one mole holds 6.02 × 10²³ particles, N = n × N_A. " * 30
        + '\n\n### Your turn\n\n```quiz\n{"label": "Exercise 2", "question": "How many '
        'molecules are in 2 mol of water?", "options": ["6.02 × 10²³", "1.204 × 10²⁴"], '
        '"answer": 1}\n```\n\nOnce you get this, we\'ll balance equations.'
    )
    recent = [
        SimpleNamespace(role="user", content="2 mol. continue"),
        SimpleNamespace(role="assistant", content=lesson),
    ]
    (_, user), (_, quoted) = turn_decision.earlier_turns(recent)
    assert user == "2 mol. continue"
    assert quoted.startswith(lesson[:1500])
    # Lettered as the app letters them, then what the reply says after its card.
    assert quoted.endswith(
        "[practice card: How many molecules are in 2 mol of water? Options: A) 6.02 × 10²³; "
        "B) 1.204 × 10²⁴] … Once you get this, we'll balance equations."
    )
    # A card already in view, or a user's long message, is quoted as it was.
    short = 'Try this.\n\n```quiz\n{"question": "What is 6 × 7?", "options": ["42", "48"]}\n```'
    long_user = "my notes: " + "```quiz " * 80
    assert turn_decision.earlier_turns(
        [
            SimpleNamespace(role="assistant", content=short),
            SimpleNamespace(role="user", content=long_user),
        ]
    ) == [("assistant", short), ("user", long_user[:400])]


def test_a_reply_the_read_cannot_parse_is_quoted_by_its_start() -> None:
    deep = "Long lesson. " * 40 + "```quiz\n" + "[" * 100_000 + "]" * 100_000 + "\n```"
    [(_, quoted)] = turn_decision.earlier_turns([SimpleNamespace(role="assistant", content=deep)])
    # The reply just before the message is read to 1,500 characters, its start and its end.
    assert quoted.startswith(deep[:1100]) and len(quoted) <= 1500 + len(" … ")


def test_the_read_sees_what_a_card_reply_offers_after_its_card() -> None:
    """Review, 2026-11-14: "the first one" after "Want to try a harder one, or move on to
    ions?" was read as the card's first option: the read saw neither the question nor the
    choices after the cut."""
    card = '```quiz\n{"question": "17 protons and 18 neutrons: mass number?", "options": ["17", "35"]}\n```'
    reply = f"Short lesson.\n\n{card}\n\n" + "A note. " * 50 + "Want to try a harder one, or ions?"
    [(_, quoted)] = turn_decision.earlier_turns([SimpleNamespace(role="assistant", content=reply)])
    assert quoted.startswith(reply[:400])
    assert quoted.endswith("Want to try a harder one, or ions?")
    assert "[practice card:" not in quoted  # its card is in view already


def test_the_read_sees_the_end_of_a_long_last_reply() -> None:
    """A "yes" answers the offer at the reply's end, past 1500 characters ("…Want me to turn
    this into an evening routine?"); the read saw only the start (2026-11-21)."""
    offer = "Want me to turn this into an evening routine?"
    reply = "Sleep runs on a body clock. " * 80 + offer
    recent = [
        SimpleNamespace(role="user", content="how do i sleep better"),
        SimpleNamespace(role="assistant", content=reply),
    ]
    quoted = turn_decision.earlier_turns(recent)[-1][1]
    assert quoted.startswith("Sleep runs on a body clock.") and quoted.endswith(offer)
    assert len(quoted) <= 1500 + 3


@pytest.mark.asyncio
async def test_an_everyday_picture_follow_up_asks_no_text_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ "show me a picture of it" after the Colosseum: no school problem before it, so the
    Decider's photo stands and nothing waits for the text read (review)."""
    fields = _fields(follow="draw", subject="everyday", picture="photo")
    monkeypatch.setattr(decider_read, "decide_turn", AsyncMock(return_value=fields))
    monkeypatch.setattr(picture_read, "_after_a_problem", AsyncMock(return_value=False))
    said = TurnDecision.model_validate(
        {"live": False, "subject": "maths", "picture": "diagram", "follow": "draw"}
    )
    with patch(_STRUCTURED, AsyncMock(return_value=said)):
        read = await turn_decision.read_decision(
            _SETTINGS,
            "show me a picture of it",
            earlier=[("user", "Tell me about the Colosseum"), ("assistant", "A Roman arena.")],
        )
    assert read is not None and (read.subject, read.picture) == ("everyday", "photo")


def test_the_school_problem_gate_reads_the_chat_uncut() -> None:
    """A long reply's answer card past the quote's cut, and a reply that is only its picture,
    still say the chat worked a problem (review): the gate reads the stored messages."""
    from types import SimpleNamespace

    card = "```answer\nverified: true\n6\n```"
    long_reply = "Working. " * 400 + card + " Then more words. " * 60
    rows = [
        SimpleNamespace(role="user", content="i bought 7 notebooks at $2 each"),
        SimpleNamespace(role="assistant", content=long_reply),
        SimpleNamespace(role="user", content="thanks!"),
        SimpleNamespace(role="assistant", content="You're welcome!"),
    ]
    raw = picture_read.raw_turns(rows)
    assert raw[1] == ("assistant", long_reply)
    quoted = turn_decision.earlier_turns(rows)
    assert card not in quoted[1][1]


@pytest.mark.asyncio
async def test_the_decider_s_unsure_read_is_held_to_the_raw_chat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[list[str]] = []

    async def holds(_settings: Any, _lines: Any, replies: Any = ()) -> bool:
        seen.append(list(replies))
        return True

    from app.modules.chat import school_problem

    monkeypatch.setattr(school_problem, "chat_holds_a_school_problem", holds)
    fields = _fields(follow="draw", subject="everyday", picture="image")
    monkeypatch.setattr(decider_read, "decide_turn", AsyncMock(return_value=fields))
    said = TurnDecision.model_validate(
        {"live": False, "subject": "maths", "picture": "diagram", "follow": "draw"}
    )
    raw = [("user", "7 notebooks at $2 each"), ("assistant", "x" * 3000 + "```answer\n6\n```")]
    with patch(_STRUCTURED, AsyncMock(return_value=said)):
        read = await turn_decision.read_decision(
            _SETTINGS, "can u show me a picture", earlier=[("user", "cut")], raw=raw
        )
    assert seen == [[raw[1][1]]]
    assert read is not None and (read.subject, read.picture) == ("maths", "diagram")


@pytest.mark.parametrize("unseen", [True, False])
@pytest.mark.asyncio
async def test_a_bare_scans_read_says_nothing_of_its_effort(
    monkeypatch: pytest.MonkeyPatch, unseen: bool
) -> None:
    """A scan sent as the scanner's caption alone: the read sees the app's words, not the
    problem, and called every one hard (QA walk, 2026-12-02). Its effort goes; the rest
    (subject, search) stands."""
    hard = TurnDecision(live=False, subject="maths", think=True, hard=True, effort="high")
    monkeypatch.setattr(turn_decision, "read_decision", AsyncMock(return_value=hard))
    task = turn_decision.start_turn_decision(
        isolated_settings(live_read_enabled=True),
        "Solve the math problem in this image step by step.",
        recent=[],
        problem_unseen=unseen,
    )
    assert task is not None
    read = await task
    assert read is not None and read.subject == "maths" and read.searches is False
    assert (read.effort, read.hard, read.think) == (
        ("none", False, False) if unseen else ("high", True, True)
    )


@pytest.mark.parametrize(
    ("follow", "attached", "kept"),
    [
        ("react", True, "none"),
        ("decline", True, "none"),
        ("react", False, "react"),
        ("decline", False, "decline"),
        ("answer", True, "answer"),
        ("solve", True, "solve"),
    ],
)
@pytest.mark.asyncio
async def test_a_line_with_a_photo_is_never_a_bare_reaction(
    monkeypatch: pytest.MonkeyPatch, follow: str, attached: bool, kept: str
) -> None:
    """ "ugh these two r killing me" over a worksheet photo read as a reaction, and the
    reply only sympathised (QA chat, 2026-12-09): the read sees the line, not the photo,
    which is something new to answer. Any other follow stands."""
    said = TurnDecision.model_validate({"live": False, "subject": "everyday", "follow": follow})
    monkeypatch.setattr(turn_decision, "read_decision", AsyncMock(return_value=said))
    task = turn_decision.start_turn_decision(
        isolated_settings(live_read_enabled=True),
        "ugh these two r killing me",
        recent=[],
        attached=attached,
    )
    assert task is not None
    read = await task
    assert read is not None and read.follow == kept


@pytest.mark.parametrize(
    ("content", "unseen"),
    [
        ("Solve the math problem in this image step by step.", True),
        (
            "Solve the math problem in this image step by step.\n"
            "[Image: /attachments/00000000-0000-0000-0000-000000000001/file]",
            True,
        ),
        # A draft typed beside the scan names no problem either.
        ("Solve the math problem in this image step by step.\n\nhelp", True),
        (
            "Solve the physics problem in this image step by step.\n\nI read this as: x + 2 = 5",
            False,
        ),
        ("Solve x + 2 = 5 step by step", False),
    ],
)
def test_a_scans_problem_is_unseen_until_its_reading_is_confirmed(
    content: str, unseen: bool
) -> None:
    from app.services.subject_scan import scan_problem_unseen

    assert scan_problem_unseen(content) is unseen


@pytest.mark.parametrize("zone", ["America/Los_Angeles", "Pacific/Kiritimati", None])
def test_the_read_knows_the_users_own_day(zone: str | None) -> None:
    """Told only the month, the read searched "San Francisco weather today" and the pages
    held this minute's conditions and February's forecasts, never today's high and low (QA
    walk, 2026-12-02). It is told the user's own calendar day, and a query about one day
    names that day: the server writes its date (``_dated``)."""
    from datetime import datetime

    from app.core.timezone import resolve_timezone

    system = turn_decision.decision_messages("weather today?", [], zone)[0]["content"]
    now = datetime.now(resolve_timezone(zone))
    assert f"{now:%A, %B} {now.day}, {now.year}." in system


@pytest.mark.asyncio
async def test_the_turns_read_is_told_the_users_timezone(monkeypatch: pytest.MonkeyPatch) -> None:
    read = AsyncMock(return_value=TurnDecision(live=True))
    monkeypatch.setattr(turn_decision, "read_decision", read)
    task = turn_decision.start_turn_decision(
        isolated_settings(live_read_enabled=True),
        "weather today?",
        recent=[],
        timezone="Africa/Nairobi",
    )
    assert task is not None
    await task
    assert read.await_args is not None and read.await_args.kwargs["timezone"] == "Africa/Nairobi"


@pytest.mark.parametrize(
    ("day", "date_words"),
    [
        ("today", "Wednesday December 2 2026"),
        ("tomorrow", "Thursday December 3 2026"),
        ("saturday", "Saturday December 5 2026"),
        ("wednesday", "Wednesday December 2 2026"),
        ("Tuesday", "Tuesday December 8 2026"),
    ],
)
def test_a_reads_query_about_a_day_is_searched_with_its_date(day: str, date_words: str) -> None:
    """The read names the day; the server, which knows the user's calendar, dates the query
    and keeps it from the year's filter, which dropped the undated forecast pages. Asked to
    number the days, the read's model put this weekend five days on (2026-12-02)."""
    from datetime import date

    read = TurnDecision(live=True, query="weather in Paris", day=day)
    dated = turn_decision._dated(read, date(2026, 12, 2))
    assert dated is not None
    assert dated.query == f"weather in Paris {date_words}"
    assert dated.recent is False


@pytest.mark.parametrize("day", [None, 0, 2, "yesterday", "next week", True])
def test_a_read_with_no_day_is_searched_as_written(day: Any) -> None:
    from datetime import date

    read = TurnDecision.model_validate({"live": True, "query": "bitcoin price", "day": day})
    assert read.day is None and read.recent is True
    assert turn_decision._dated(read, date(2026, 12, 2)) == read


def test_a_dated_query_stays_within_the_reads_length() -> None:
    from datetime import date

    read = TurnDecision(live=True, query="weather " * 25, day="tomorrow")
    dated = turn_decision._dated(read, date(2026, 12, 2))
    assert dated is not None and len(dated.query) <= 200
    assert dated.query.endswith(" Thursday December 3 2026")
    TurnDecision.model_validate(dated.model_dump())


@pytest.mark.asyncio
async def test_the_text_read_dates_its_query(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import date

    read = TurnDecision(live=True, query="weather in Paris", day="today")
    monkeypatch.setattr(turn_decision, "_ask", AsyncMock(return_value=read))
    got = await turn_decision._text_read(_SETTINGS, [], frozenset(), date(2026, 12, 2))
    assert got is not None and got.query == "weather in Paris Wednesday December 2 2026"


@pytest.mark.asyncio
async def test_a_query_the_search_gave_up_waiting_for_is_none() -> None:
    read = TurnDecision(live=True)
    writing = asyncio.ensure_future(asyncio.sleep(30))
    read.hold_query_read(writing)
    assert await read.late_query(0.01) is None
    await asyncio.sleep(0)
    assert writing.cancelled()


@pytest.mark.parametrize("done_first", [True, False])
@pytest.mark.asyncio
async def test_a_read_nothing_searches_with_stops_its_held_text_read(done_first: bool) -> None:
    """Intercepted, looping or with search off, the turn never searches the read's query:
    the text read it holds stops, whether the read is back yet or not."""
    writing = asyncio.ensure_future(asyncio.sleep(30))
    gate = asyncio.get_running_loop().create_future()

    async def came_back() -> TurnDecision:
        await gate
        read = TurnDecision(live=True)
        read.hold_query_read(writing)
        return read

    task = asyncio.ensure_future(came_back())
    if done_first:
        gate.set_result(None)
        await task
        turn_decision.drop_read(task)
    else:
        turn_decision.stop_query_read(task)
        gate.set_result(None)
        await task
    await asyncio.sleep(0)
    assert writing.cancelled()


def test_every_card_written_says_its_options_are_bare() -> None:
    from app.modules.chat.lesson import lesson_calls
    from app.modules.chat.prompt_constants.practice import (
        PRACTICE_NOT_THE_EXAMPLE,
        QUIZ_FORMAT_HINT,
        QUIZ_OPTIONS_BARE,
    )
    from app.modules.chat.prompt_constants.teaching import LESSON_PRACTICE

    for prompt in (
        lesson_calls._PRACTICE_SYSTEM,
        lesson_calls._FRESH_SYSTEM,
        QUIZ_FORMAT_HINT,
        LESSON_PRACTICE,
    ):
        assert QUIZ_OPTIONS_BARE in prompt
    # The lesson's card and the one written in its place never redo its worked example
    # (kebede#35; review, #2879).
    for prompt in (lesson_calls._PRACTICE_SYSTEM, LESSON_PRACTICE):
        assert PRACTICE_NOT_THE_EXAMPLE in prompt


@pytest.mark.asyncio
async def test_a_live_read_dates_the_text_reads_query_in_the_users_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Decider says live; the text read, in time, names tomorrow: the query carries
    tomorrow's date in the user's own calendar, and the search keeps no year filter."""
    from datetime import datetime, timedelta

    from app.core.timezone import resolve_timezone

    monkeypatch.setattr(decider_read, "decide_turn", AsyncMock(return_value=_fields(live=True)))
    ask = AsyncMock(return_value=TurnDecision(live=True, query="Seattle weather", day="tomorrow"))
    with patch(_STRUCTURED, ask):
        read = await turn_decision.read_decision(
            _SETTINGS, "forecast for Seattle tomorrow", earlier=[], timezone="Pacific/Kiritimati"
        )
    when = datetime.now(resolve_timezone("Pacific/Kiritimati")).date() + timedelta(days=1)
    assert read is not None and read.day == "tomorrow" and read.recent is False
    assert read.query == f"Seattle weather {when:%A %B} {when.day} {when.year}"


@pytest.mark.parametrize(
    ("odds", "place"), [(0.93, True), (0.5, True), (0.01, False), (None, None)]
)
def test_the_deciders_place_odds_say_whether_the_place_is_named(
    odds: float | None, place: bool | None
) -> None:
    """A nearby ask that names its place needs no location (``instant_by_read``); unanswered,
    the word rules decide."""
    answers: dict[str, Any] = {
        "subject": {"choice": "everyday"},
        "think": {"noul": 0.1},
        "hard": {"noul": 0.1},
        "picture": {"choice": "none"},
        "follow": {"choice": "none"},
        "live": {"noul": 0.9},
        "asked": {"noul": 0.0},
    }
    if odds is not None:
        answers["place"] = {"noul": odds}
    fields = decider_read.decision_fields(answers, has_earlier=False)
    assert fields is not None
    assert turn_decision.TurnDecision(**fields).place is place


@pytest.mark.parametrize(
    ("odds", "todos"),
    [
        (decider_read.TODOS_AT + 0.1, True),
        (decider_read.TODOS_AT, True),
        (decider_read.TODOS_AT - 0.1, False),
        (None, None),
    ],
)
def test_the_deciders_todos_odds_say_whether_the_list_is_read_back(
    odds: float | None, todos: bool | None
) -> None:
    """Only a question about the saved to-dos (``finalize_todos``); unanswered, the word rules
    decide."""
    answers: dict[str, Any] = {
        "subject": {"choice": "everyday"},
        "think": {"noul": 0.1},
        "hard": {"noul": 0.1},
        "picture": {"choice": "none"},
        "follow": {"choice": "none"},
        "live": {"noul": 0.0},
        "asked": {"noul": 0.0},
    }
    if odds is not None:
        answers["todos"] = {"noul": odds}
    fields = decider_read.decision_fields(answers, has_earlier=False)
    assert fields is not None
    assert fields["todos"] is todos
    assert turn_decision.TurnDecision(**fields).todos is todos


@pytest.mark.parametrize(
    ("regenerate", "line", "attached", "told"),
    [
        (False, "ugh these two r killing me", True, True),
        (False, "ugh these two r killing me", False, False),
        (
            True,
            "ugh these two r killing me\n[Image: /attachments/00000000-0000-0000-0000-000000000001/file]",
            False,
            True,
        ),
        (True, "ugh these two r killing me", False, False),
    ],
)
def test_the_read_is_told_a_photo_came_with_the_line(
    regenerate: bool, line: str, attached: bool, told: bool
) -> None:
    """The wiring: a new turn's photo, or the marker of one in a line answered again."""
    from uuid import uuid4

    from app.core.config import Settings
    from app.modules.chat.transport import stream_entry
    from app.modules.chat.turn_load import RegenerateTurn

    user = SimpleNamespace(
        custom_instructions=None,
        locale=None,
        id=uuid4(),
        memory_enabled=False,
        memory_include_sensitive=False,
        web_search_enabled=True,
        location_enabled=False,
        timezone=None,
    )
    turn: Any = (
        RegenerateTurn(
            user=user,  # type: ignore[arg-type]
            chat=None,  # type: ignore[arg-type]
            model="free-chat",
            content=line,
            prior_count=0,
            turn_mode="normal",  # type: ignore[arg-type]
            backup=None,
            omit_message_ids=None,
            recent=[],
        )
        if regenerate
        else SimpleNamespace(user=user, recent=[])
    )
    with patch.object(turn_decision, "start_turn_decision", return_value=None) as started:
        stream_entry._turn_settings(Settings(), turn, None, line, attached)
    assert started.call_args.kwargs["attached"] is told
