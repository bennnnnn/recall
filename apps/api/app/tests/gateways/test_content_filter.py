"""A provider's content filter (Alibaba's 403 ``data_inspection_failed`` on a Qwen reply) is
its own fault: the side read asks its backup, the stream moves to the next model before its
first text, neither counts against the model's health, and neither is an error report."""

from __future__ import annotations

import json
import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import litellm
import pytest
from litellm.litellm_core_utils.exception_mapping_utils import exception_type
from litellm.llms.openrouter.common_utils import OpenRouterException
from pydantic import BaseModel

from app.core.config import Settings
from app.gateways import litellm_gateway, provider_call
from app.gateways.content_filter import is_content_filter
from app.gateways.stream_signals import (
    CONTENT_FILTER,
    REQUEST_FAULT,
    StreamAttempt,
    provider_fault,
)
from app.modules.chat.transport.stream_health import StreamEnd, health_samples
from app.tests.gateways.test_stream_signals import (
    FakeStream,
    _chain,
    _fast_caps,
    _ready,
    _reply,
    chunk,
)

# Recorded from production (Sentry RECALL-API-6): OpenRouter's answer when Alibaba's filter
# refused a Qwen structured read at the open.
_OPEN_403 = (
    '{"error":{"message":"Upstream error from Alibaba: Output data may contain inappropriate'
    ' content.","code":403,"metadata":{"provider_name":"Alibaba",'
    '"provider_error_code":"data_inspection_failed"}}}'
)
# Recorded from production (Sentry RECALL-API-4): the error chunk partway through a stream.
_STREAM_CHUNK: dict[str, Any] = {
    "message": "Output data may contain inappropriate content.",
    "code": 403,
    "metadata": {
        "error_type": "content_policy_violation",
        "provider_code": "data_inspection_failed",
    },
}
# OpenRouter's general upstream shape: the provider's own error, verbatim, under ``raw``.
_RAW_403 = json.dumps(
    {
        "error": {
            "message": "Provider returned error",
            "code": 403,
            "metadata": {
                "provider_name": "Alibaba",
                "raw": json.dumps(
                    {
                        "error": {
                            "message": "Output data may contain inappropriate content.",
                            "type": "data_inspection_failed",
                            "code": "data_inspection_failed",
                        }
                    }
                ),
            },
        }
    }
)


_OPENAI_FLAG = (
    "Message: Invalid prompt: your prompt was flagged as potentially violating our usage "
    "policy. Please try again with a different prompt: "
    "https://platform.openai.com/docs/guides/reasoning#advice-on-prompting, Metadata: "
    "{'error_type': 'invalid_request'}, User ID: "
)


def _mapped(status: int, message: str, body: dict[str, Any] | None = None) -> Exception:
    """The exception LiteLLM raises for an OpenRouter error, through its own mapping."""
    raw = OpenRouterException(message=message, status_code=status, headers={}, body=body)
    try:
        exception_type(
            model="openrouter/qwen/qwen3.7-flash",
            custom_llm_provider="openrouter",
            original_exception=raw,
        )
    except Exception as mapped:
        return mapped
    raise AssertionError("LiteLLM mapped nothing")


def _open_filter() -> Exception:
    return _mapped(403, _OPEN_403)


def _stream_filter() -> Exception:
    chunk_text = "Message: {}, Metadata: {}, User ID: ".format(
        _STREAM_CHUNK["message"], _STREAM_CHUNK["metadata"]
    )
    return _mapped(403, chunk_text, body=dict(_STREAM_CHUNK))


def _httpx_403(body: dict[str, Any]) -> Exception:
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    response = httpx.Response(403, json=body, request=request)
    return httpx.HTTPStatusError("403", request=request, response=response)


@pytest.mark.parametrize(
    "error, fault",
    [
        (_open_filter, CONTENT_FILTER),
        (_stream_filter, CONTENT_FILTER),
        (lambda: _mapped(403, _RAW_403), CONTENT_FILTER),
        (
            lambda: litellm.ContentPolicyViolationError(
                message="flagged", model="m", llm_provider="openai"
            ),
            CONTENT_FILTER,
        ),
        # Azure's filter names itself by code on a 400.
        (
            lambda: _mapped(
                400,
                '{"error":{"message":"The response was filtered","code":"content_filter"}}',
            ),
            CONTENT_FILTER,
        ),
        # A direct HTTP call (the Decider's) keeps the body on its response.
        (lambda: _httpx_403({"error": {"code": "data_inspection_failed"}}), CONTENT_FILTER),
        # No structured code: the message text is the fallback.
        (lambda: RuntimeError("Output data may contain inappropriate content."), CONTENT_FILTER),
        # OpenAI's, through OpenRouter, partway through gpt-6-luna's reply (jordan#91,
        # 2026-12-05): an invalid_request 400 that names the usage policy.
        (
            lambda: _mapped(400, _OPENAI_FLAG, body={"error_type": "invalid_request"}),
            CONTENT_FILTER,
        ),
        (lambda: RuntimeError(_OPENAI_FLAG), CONTENT_FILTER),
        # A bad request of ours stays one.
        (lambda: _mapped(403, '{"error":{"message":"Key not allowed","code":403}}'), REQUEST_FAULT),
        (
            lambda: _mapped(400, '{"error":{"message":"maximum context length exceeded"}}'),
            REQUEST_FAULT,
        ),
        (lambda: _mapped(429, '{"error":{"message":"rate limited","code":429}}'), "rate_limit"),
        (lambda: _mapped(500, '{"error":{"message":"oops","code":500}}'), "server"),
        # The phrase in a non-4xx error's text (a reply echoed in a parse error) is no filter.
        (
            lambda: _mapped(500, '{"error":{"message":"bad chunk: content_policy_violation"}}'),
            "server",
        ),
        (
            lambda: _mapped(429, '{"error":{"message":"may contain inappropriate content"}}'),
            "rate_limit",
        ),
    ],
)
def test_error_bodies_map_to_fault_classes(error: Any, fault: str) -> None:
    assert provider_fault(error()) == fault


def test_the_recorded_bodies_are_filters_and_a_plain_refusal_is_not() -> None:
    assert is_content_filter(_open_filter())
    assert is_content_filter(_stream_filter())
    assert not is_content_filter(_mapped(403, '{"error":{"message":"Forbidden","code":403}}'))


# ── a side read ────────────────────────────────────────────────────────────────


class _Read(BaseModel):
    answer: str


async def _side_read(
    *, allow_fallback: bool, refusal_fallback: bool = True, backup_error: Exception | None = None
) -> tuple[int, Any]:
    asked: list[str] = []

    async def acompletion(**kwargs: Any) -> MagicMock:
        asked.append(kwargs["model"])
        if len(asked) == 1:
            raise _open_filter()
        if backup_error is not None:
            raise backup_error
        response = MagicMock()
        response.choices = [MagicMock(message=MagicMock(content='{"answer": "backup"}'))]
        return response

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch.object(provider_call, "acompletion", AsyncMock(side_effect=acompletion)):
        result = await litellm_gateway.complete_structured(
            settings=settings,
            model_alias="title-model",
            messages=[{"role": "user", "content": "hi"}],
            schema=_Read,
            timeout_seconds=3.0,
            allow_fallback=allow_fallback,
            refusal_fallback=refusal_fallback,
        )
    return len(asked), result


def _errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


def _filter_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and "provider_content_filter" in r.getMessage()
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("allow_fallback", [True, False])
async def test_a_filtered_side_read_asks_its_backup(
    allow_fallback: bool, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        asked, result = await _side_read(allow_fallback=allow_fallback)
    assert asked == 2
    assert result == _Read(answer="backup")
    assert not _errors(caplog)
    assert any("provider_content_filter" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize("allow_fallback", [True, False])
async def test_a_backup_that_fails_after_a_filter_is_still_an_error_report(
    allow_fallback: bool, caplog: pytest.LogCaptureFixture
) -> None:
    # The backup's failure is raised while the primary's filter is handled: it is no filter.
    server_error = _mapped(500, '{"error":{"message":"oops","code":500}}')
    with caplog.at_level(logging.INFO):
        asked, result = await _side_read(allow_fallback=allow_fallback, backup_error=server_error)
    assert (asked, result) == (2, None)
    assert any("also failed" in message for message in _errors(caplog))


@pytest.mark.asyncio
async def test_a_backup_filtered_too_is_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        asked, result = await _side_read(allow_fallback=True, backup_error=_open_filter())
    assert (asked, result) == (2, None)
    assert not _errors(caplog)
    assert any("outcome=fallback, no answer" in line for line in _filter_lines(caplog))


def test_an_error_raised_while_handling_a_filter_is_no_filter() -> None:
    try:
        try:
            raise _open_filter()
        except Exception:
            raise _mapped(400, '{"error":{"message":"bad request","code":400}}')  # noqa: B904
    except Exception as backup:
        assert provider_fault(backup) == REQUEST_FAULT


@pytest.mark.asyncio
async def test_a_filtered_side_read_with_no_backup_warns_and_reports_no_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        asked, result = await _side_read(allow_fallback=False, refusal_fallback=False)
    assert (asked, result) == (1, None)
    assert not _errors(caplog)
    assert any(
        r.levelno == logging.WARNING and "filtered" in r.getMessage() for r in caplog.records
    )


@pytest.mark.asyncio
async def test_a_filtered_text_completion_with_no_backup_warns_and_reports_no_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.gateways.text_completion import acompletion_with_fallback
    from app.models import model_catalog

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    # The background fallback itself has no fallback.
    alias = model_catalog.structured_fallback_alias()
    with (
        patch.object(provider_call, "acompletion", AsyncMock(side_effect=_open_filter())),
        caplog.at_level(logging.INFO),
    ):
        response = await acompletion_with_fallback(
            settings, alias, messages=[{"role": "user", "content": "hi"}], max_tokens=10
        )
    assert response is None
    assert not _errors(caplog)
    assert any("provider_content_filter" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_a_filtered_tool_selection_names_its_cause() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch.object(provider_call, "acompletion", AsyncMock(side_effect=_open_filter())):
        with pytest.raises(litellm_gateway.ModelUnavailableError) as raised:
            await litellm_gateway.complete_with_tools(
                settings=settings,
                model_alias="free-chat",
                messages=[{"role": "user", "content": "hi"}],
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": "web_search",
                            "description": "Search the web.",
                            "parameters": {"type": "object", "properties": {}},
                        },
                    }
                ],
                max_tokens=64,
            )
    assert raised.value.cause == CONTENT_FILTER


# ── the chat stream ────────────────────────────────────────────────────────────


def _healthy_end(model: str) -> StreamEnd:
    return StreamEnd(
        model=model,
        answered=True,
        failed=False,
        stopped=False,
        elapsed_ms=900.0,
        first_token_ms=400.0,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("where", ["open", "first chunk"])
async def test_a_stream_filtered_before_its_first_text_moves_to_the_next_model(
    where: str, caplog: pytest.LogCaptureFixture
) -> None:
    answer = _ready(chunk(content="Hello there, friend."))
    queue: list[Any] = [
        _open_filter() if where == "open" else FakeStream([], error=_stream_filter()),
        answer,
    ]

    async def acompletion(**_kwargs: Any) -> FakeStream:
        step = queue.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step

    attempts: list[StreamAttempt] = []
    with caplog.at_level(logging.INFO):
        reply = await _reply(
            "qwen-3.7-flash",
            ["free-chat"],
            AsyncMock(side_effect=acompletion),
            _fast_caps(),
            attempts=attempts,
        )
    assert reply == "free-chat: Hello there, friend."
    assert [(a.alias, a.failed, a.cause) for a in attempts] == [
        ("qwen-3.7-flash", True, CONTENT_FILTER),
        ("free-chat", False, None),
    ]
    # No health fault for the filtered model: only the model that answered leaves a sample.
    samples = health_samples(attempts, _healthy_end("free-chat"))
    assert [(s.alias, s.success) for s in samples] == [("free-chat", True)]
    assert not _errors(caplog)
    assert _filter_lines(caplog) == [
        "provider_content_filter alias=qwen-3.7-flash call=stream outcome=next model"
    ]


@pytest.mark.asyncio
async def test_a_stream_filtered_partway_is_cut_as_any_provider_failure_partway(
    caplog: pytest.LogCaptureFixture,
) -> None:
    attempts: list[StreamAttempt] = []
    broken = FakeStream([chunk(content="The first half of it")], error=_stream_filter())
    tokens: list[str] = []
    with (
        patch.object(provider_call, "acompletion", _chain(broken)),
        caplog.at_level(logging.INFO),
    ):
        with pytest.raises(litellm_gateway.ModelUnavailableError) as raised:
            async for token in litellm_gateway.stream_chat_completion(
                settings=_fast_caps(),
                model_alias="qwen-3.7-flash",
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=50,
                fallback_aliases=["free-chat"],
                thinking="off",
                attempts=attempts,
            ):
                tokens.append(token)
    # The gateway joins no second model's reply onto the text shown: chat takes it back and
    # asks again (``stream_paths._after_a_filter``, test_prompt_quote_retry.py).
    shown = "".join(tokens)
    assert shown and "The first half of it".startswith(shown)
    assert raised.value.cause == CONTENT_FILTER
    assert [(a.alias, a.cause) for a in attempts] == [("qwen-3.7-flash", CONTENT_FILTER)]
    assert not attempts[0].model_failed
    assert not _errors(caplog)
    assert _filter_lines(caplog) == [
        "provider_content_filter alias=qwen-3.7-flash call=stream outcome=asked again"
    ]


@pytest.mark.asyncio
async def test_the_last_model_filtered_is_not_asked_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = AsyncMock(side_effect=_open_filter())
    with (
        caplog.at_level(logging.INFO),
        pytest.raises(litellm_gateway.ModelUnavailableError) as raised,
    ):
        await _reply("qwen-3.7-flash", [], fake, _fast_caps())
    assert raised.value.cause == CONTENT_FILTER
    assert fake.await_count == 1
    assert _filter_lines(caplog) == [
        "provider_content_filter alias=qwen-3.7-flash call=stream outcome=no model left"
    ]


def test_a_filtered_attempt_is_no_health_fault() -> None:
    filtered = StreamAttempt("qwen-3.7-flash", failed=True, cause=CONTENT_FILTER, elapsed_ms=300)
    assert not filtered.model_failed
    end = StreamEnd(
        model="qwen-3.7-flash",
        answered=False,
        failed=True,
        stopped=False,
        elapsed_ms=300.0,
        first_token_ms=None,
    )
    assert health_samples([filtered], end) == []


def test_the_decider_leaves_no_health_sample_for_a_filter() -> None:
    from app.modules.chat.decision import decider_read

    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    with patch("app.core.background_tasks.create_background_task") as spawn:
        decider_read._note_health(
            settings, "decider", 0.0, _httpx_403({"error": {"code": "data_inspection_failed"}})
        )
    spawn.assert_not_called()
