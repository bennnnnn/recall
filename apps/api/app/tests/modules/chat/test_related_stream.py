"""The final answer call supplies optional questions without a second request."""

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.gateways.prompt_cache import EPHEMERAL, with_cache_breakpoint
from app.models import model_catalog
from app.models.orm import User
from app.modules.chat.related import related_prompts
from app.modules.chat.related.model_prompts import (
    QUESTION_NOTE,
    QuestionStream,
    RelatedQuestions,
    with_question_prefix,
)
from app.modules.chat.related.related_prompts import load_related_prompts
from app.modules.chat.transport import stream_pipeline
from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.transport.stream_events import follow_ups_event
from app.modules.chat.transport.stream_paths import run_llm_token_stream
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep.context import StreamContext
from app.tests.fakes import isolated_settings
from app.tests.modules.chat.chat_test_support import turn_deps

_ANSWER = "Divide both sides by 3. The result is x = 1."
_METADATA = '<raylem-questions>{"questions":["What is x if 5x = 20?"]}'


def test_shared_instructions_precede_each_users_preferences() -> None:
    for preference in ("Use short answers", "Explain in detail"):
        prompt = [
            {"role": "system", "content": preference},
            {"role": "system", "content": "Rules for this turn"},
            {"role": "user", "content": "3x = 3"},
        ]
        sent = with_question_prefix(prompt)
        assert sent[0]["content"] == QUESTION_NOTE + "\n\n" + preference
        assert sent[1:] == prompt[1:]
        assert prompt[0]["content"] == preference


async def _tokens(*pieces: str) -> AsyncIterator[str]:
    for piece in pieces:
        yield piece


@pytest.mark.parametrize("closing", ["", "</raylem-questions>", "\n</raylem-questions>\n"])
async def test_metadata_is_hidden_at_every_chunk_boundary(closing: str) -> None:
    # Models often close the marker like a tag ("how to become smart", live 2027-01-01).
    whole = _ANSWER + "\n" + _METADATA + closing
    for index in range(len(whole) + 1):
        parser = QuestionStream()
        output = [s async for s in parser.answer(_tokens(whole[:index], whole[index:]))]
        assert "".join(output).strip() == _ANSWER
        assert parser.result and parser.result.questions == ["What is x if 5x = 20?"]


@pytest.mark.parametrize(
    "suffix",
    [
        "",
        "<raylem-quest",
        _METADATA[:-2],
        "<raylem-questions>[]",
        _METADATA + " " * 5000,
        '<raylem-questions>{"questions":[7]}',
    ],
)
async def test_absent_partial_or_invalid_metadata_keeps_the_answer(suffix: str) -> None:
    parser = QuestionStream()
    text = "x < y and y > 2"
    assert "".join([s async for s in parser.answer(_tokens(*(text + suffix)))]) == text
    assert parser.result is None


@pytest.mark.parametrize(
    ("enabled", "cutoff"), [(True, None), (False, None), (True, "length"), (True, "max_tokens")]
)
async def test_one_answer_request_through_save_and_event(
    fake_redis: Any, enabled: bool, cutoff: str | None
) -> None:
    calls = []

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        calls.append(kwargs)
        yield _ANSWER
        if enabled:
            yield "\n<raylem-"
            payload = _METADATA.removeprefix("<raylem-")
            yield payload[:-5] if cutoff else payload
            if cutoff:
                kwargs["stream_meta"]["finish_reason"] = cutoff
        kwargs["usage"]["completion_tokens"] = 44

    prompt = [
        {"role": "system", "content": "Stable rules"},
        {"role": "system", "content": "This turn's rules"},
        {"role": "user", "content": "An earlier question"},
        {"role": "assistant", "content": "An earlier answer"},
        {"role": "system", "content": "Current local time"},
        {"role": "user", "content": "3x = 3"},
    ]
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[dict(line) for line in prompt],
        run_title=False,
        user_message_content="3x = 3",
        reserved_tokens=200,
        max_output_tokens=200,
        user=User(follow_up_suggestions_enabled=enabled),
    )
    settings = isolated_settings()
    deps = turn_deps(llm=SimpleNamespace(stream_chat_completion=stream_chat_completion))
    accum, outcome = StreamAccum(), TurnOutcome()
    usage: dict[str, int] = {}
    with (
        patch("app.gateways.litellm_gateway.complete_structured", new_callable=AsyncMock) as extra,
        patch.object(stream_pipeline, "finalize_stream_turn_db", new_callable=AsyncMock) as save,
        patch.object(stream_pipeline, "enqueue_post_turn_jobs", new_callable=AsyncMock),
        patch.object(stream_pipeline, "detect_quality_issues"),
    ):
        drawn = [
            token
            async for token in run_llm_token_stream(
                deps,
                fake_redis,
                settings,
                ctx,
                usage=usage,
                should_cancel=None,
                outcome=outcome,
                on_reasoning=None,
                accum=accum,
            )
        ]
        assert accum.completion == "complete"
        assert "".join(drawn).strip() == accum.reply_text().strip() == _ANSWER
        await stream_pipeline.register_and_enqueue_finalize(
            deps,
            fake_redis,
            settings,
            ctx,
            assistant_text=accum.reply_text(),
            usage=usage,
            outcome=outcome,
        )
        assert outcome.finalize_task and outcome.message_id
        await outcome.finalize_task
        event = await follow_ups_event(outcome.message_id, outcome.related_task)
        assert save.await_args and save.await_args.kwargs["assistant_text"].strip() == _ANSWER
        extra.assert_not_awaited()
    assert len(calls) == 1 and calls[0]["model_alias"] == ctx.model
    assert usage["completion_tokens"] == 44
    sent = calls[0]["messages"]
    stable = (QUESTION_NOTE + "\n\n" if enabled else "") + "Stable rules"
    assert sent == [{"role": "system", "content": stable}, *prompt[1:]]
    assert ctx.prompt_messages == prompt
    marked = with_cache_breakpoint(sent, model_catalog.get(ctx.model), history=True)
    assert marked[0]["content"] == [{"type": "text", "text": stable, "cache_control": EPHEMERAL}]
    assert marked[3]["content"][0]["cache_control"] == EPHEMERAL
    assert marked[4:] == prompt[4:]
    expected = ["What is x if 5x = 20?"] if enabled and not cutoff else []
    assert event["prompts"] == expected
    assert await load_related_prompts(fake_redis, outcome.message_id) == expected


@pytest.mark.parametrize("trailer", [True, False])
async def test_provider_disconnect_preserves_only_a_finished_worked_answer(
    fake_redis: Any, trailer: bool
) -> None:
    from app.gateways.litellm_gateway import ModelUnavailableError
    from app.tests.modules.chat.test_worked_again import BLOCK, PHYSICS, QUESTION

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        yield BLOCK
        if trailer:
            yield "\n<raylem-"
            yield 'questions>{"questions":'
        raise ModelUnavailableError("connection lost")

    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": QUESTION}],
        run_title=False,
        user_message_content=QUESTION,
        reserved_tokens=200,
        max_output_tokens=200,
        skip_memory_jobs=True,
        worked=PHYSICS,
    )
    outcome = TurnOutcome()
    deps = turn_deps(llm=SimpleNamespace(stream_chat_completion=stream_chat_completion))
    with (
        patch.object(stream_pipeline, "finalize_stream_turn_db", new_callable=AsyncMock) as save,
        patch.object(stream_pipeline, "enqueue_post_turn_jobs", new_callable=AsyncMock),
        patch.object(stream_pipeline, "detect_quality_issues"),
    ):
        async for _ in stream_pipeline.stream_and_finalize(
            deps, fake_redis, isolated_settings(), ctx, should_cancel=None, outcome=outcome
        ):
            pass
        assert outcome.finalize_task
        await outcome.finalize_task
        assert save.await_args
        text = save.await_args.kwargs["assistant_text"]
    assert outcome.completion == (None if trailer else "interrupted")
    assert ctx.related_questions is None and "<raylem-" not in text
    if trailer:
        assert ctx.worked_layouts and "0.78" in text


async def test_a_stop_on_the_hidden_questions_keeps_the_worked_answer(fake_redis: Any) -> None:
    from app.tests.modules.chat.test_worked_again import BLOCK, PHYSICS, QUESTION

    stopped = False

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        nonlocal stopped
        yield BLOCK
        yield "\n<raylem-questions>"
        stopped = True
        yield '{"questions":["What is'
        yield ' next?"]}'

    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": QUESTION}],
        run_title=False,
        user_message_content=QUESTION,
        reserved_tokens=200,
        max_output_tokens=200,
        skip_memory_jobs=True,
        worked=PHYSICS,
    )
    outcome = TurnOutcome()
    deps = turn_deps(llm=SimpleNamespace(stream_chat_completion=stream_chat_completion))
    with (
        patch.object(stream_pipeline, "finalize_stream_turn_db", new_callable=AsyncMock) as save,
        patch.object(stream_pipeline, "enqueue_post_turn_jobs", new_callable=AsyncMock),
        patch.object(stream_pipeline, "detect_quality_issues"),
    ):
        async for _ in stream_pipeline.stream_and_finalize(
            deps,
            fake_redis,
            isolated_settings(),
            ctx,
            should_cancel=lambda: stopped,
            outcome=outcome,
        ):
            pass
        assert outcome.finalize_task
        await outcome.finalize_task
        assert save.await_args
        text = save.await_args.kwargs["assistant_text"]
    assert "0.78" in text and "<raylem-" not in text


@pytest.mark.parametrize(
    ("solved", "enabled", "spoken", "asked"),
    [
        (True, True, False, True),
        (True, False, False, False),
        (True, True, True, False),
        # The answering model named none: nothing near, so no second call.
        (False, True, False, False),
    ],
    ids=["solved", "switched-off", "live-talk", "model-named-none"],
)
async def test_only_a_reply_the_server_wrote_asks_after_done(
    fake_redis: Any, solved: bool, enabled: bool, spoken: bool, asked: bool
) -> None:
    answer = "x + 1 = 2\n\n**x = 1**"
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": "Solve x+1=2"}],
        run_title=False,
        user_message_content="Solve x+1=2",
        reserved_tokens=200,
        max_output_tokens=200,
        instant_reply=answer if solved else None,
        user=User(follow_up_suggestions_enabled=enabled, locale="en"),
    )
    outcome = TurnOutcome()
    similar = RelatedQuestions(questions=["Solve 2x + 1 = 7"])
    with (
        patch.object(
            related_prompts, "complete_structured", AsyncMock(return_value=similar)
        ) as ask,
        patch.object(stream_pipeline, "finalize_stream_turn_db", new_callable=AsyncMock),
        patch.object(stream_pipeline, "enqueue_post_turn_jobs", new_callable=AsyncMock),
        patch.object(stream_pipeline, "detect_quality_issues"),
    ):
        await stream_pipeline.register_and_enqueue_finalize(
            turn_deps(),
            fake_redis,
            isolated_settings(spoken_turn=spoken),
            ctx,
            assistant_text=answer,
            usage={},
            outcome=outcome,
        )
        assert outcome.finalize_task and outcome.message_id
        await outcome.finalize_task
        event = await follow_ups_event(outcome.message_id, outcome.related_task)
    assert ask.await_count == int(asked)
    assert event["prompts"] == (similar.questions if asked else [])
