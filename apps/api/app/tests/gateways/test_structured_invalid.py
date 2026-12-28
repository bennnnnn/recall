"""Structured output that does not validate is logged, counted and, where asked, retried."""

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import BaseModel

from app.core.background_tasks import drain_background_tasks
from app.core.config import Settings
from app.gateways import litellm_gateway, provider_call
from app.gateways.structured_completion import invalid_output_key
from app.modules.memory.schemas import MemoryFactUpdateResult

_SETTINGS = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
_TODO = '{"actions": [{"action": "add", "topic": "T", "content": "C"}]}'


class _Action(BaseModel):
    """One item of a structured list: any small schema the wrapper validates."""

    action: str
    topic: str = ""
    content: str = ""


class _ActionList(BaseModel):
    actions: list[_Action]


def _completion(content: str) -> MagicMock:
    choice = MagicMock()
    choice.message.content = content
    response = MagicMock()
    response.choices = [choice]
    response.usage = None
    return response


async def _ask(
    replies: list[object],
    *,
    schema: type[BaseModel],
    allow_fallback: bool = True,
    fallback_on_invalid: bool = False,
    alias: str = "memory-model",
) -> tuple[BaseModel | None, list[str]]:
    models: list[str] = []

    async def acompletion(**call: object) -> object:
        models.append(str(call["model"]))
        reply = replies[len(models) - 1]
        if isinstance(reply, Exception):
            raise reply
        return _completion(str(reply))

    with patch.object(provider_call, "acompletion", AsyncMock(side_effect=acompletion)):
        result = await litellm_gateway.complete_structured(
            settings=_SETTINGS,
            model_alias=alias,
            messages=[{"role": "user", "content": "x"}],
            schema=schema,
            allow_fallback=allow_fallback,
            fallback_on_invalid=fallback_on_invalid,
        )
    return result, models


@pytest.mark.asyncio
async def test_memory_model_bad_output_twice_is_logged_counted_and_dropped(
    caplog: pytest.LogCaptureFixture, structured_invalid_redis
) -> None:
    """V10.2: the memory model returns {"ops": "oops"} on both tries."""
    caplog.set_level(logging.WARNING, logger="app.gateways.structured_completion")
    result, models = await _ask(
        ['{"ops": "oops"}', '{"ops": "oops"}'],
        schema=MemoryFactUpdateResult,
        fallback_on_invalid=True,
    )
    await drain_background_tasks()
    assert result is None
    assert [model.rsplit("/", 1)[-1] for model in models] == [
        "deepseek-v4.1-flash-1017",
        "claude-haiku-5.5",
    ]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(
        "alias=memory-model" in line and "schema=MemoryFactUpdateResult" in line
        for line in warnings
    )
    assert any("alias=fallback-memory-model" in line for line in warnings)
    counts = await structured_invalid_redis.hgetall(invalid_output_key())
    assert counts == {
        "memory-model:MemoryFactUpdateResult": "1",
        "fallback-memory-model:MemoryFactUpdateResult": "1",
    }


@pytest.mark.asyncio
async def test_a_read_on_the_fallbacks_own_model_falls_back_to_another_provider() -> None:
    """The fast reads (money, charts, word problems) run on Claude Haiku 5.5, the structured
    fallback's model: their outage retry goes to DeepSeek, not to Haiku again."""
    result, models = await _ask(
        [RuntimeError("provider down"), _TODO], schema=_ActionList, alias="free-chat"
    )
    assert result is not None
    assert models == [
        "openrouter/anthropic/claude-haiku-5.5",
        "openrouter/deepseek/deepseek-v4.1-flash-1017",
    ]


@pytest.mark.asyncio
async def test_bad_json_is_retried_without_an_outage_fallback() -> None:
    """A foreground call: a bad reply is asked again; a provider outage is not."""
    result, models = await _ask(
        ["not json {{", _TODO],
        schema=_ActionList,
        allow_fallback=False,
        fallback_on_invalid=True,
    )
    assert result is not None and len(models) == 2
    result, models = await _ask(
        [RuntimeError("provider down"), _TODO],
        schema=_ActionList,
        allow_fallback=False,
        fallback_on_invalid=True,
    )
    assert result is None and len(models) == 1


@pytest.mark.asyncio
async def test_a_bare_list_for_a_schema_without_one_is_counted(structured_invalid_redis) -> None:
    class Title(BaseModel):
        title: str

    result, _models = await _ask(["[1, 2]"], schema=Title)
    await drain_background_tasks()
    assert result is None
    assert await structured_invalid_redis.hgetall(invalid_output_key()) == {
        "memory-model:Title": "1"
    }


@pytest.mark.asyncio
async def test_memory_extraction_retries_bad_output() -> None:
    """Memory extraction asks once more on bad JSON."""
    from app.modules.memory import llm as memory_llm

    calls: list[dict[str, object]] = []

    async def complete(**kwargs: object) -> None:
        calls.append(kwargs)
        return None

    with patch.object(litellm_gateway, "complete_structured", complete):
        await memory_llm.revise_memory_facts(_SETTINGS, "user: I moved to Lisbon")
    by_schema = {getattr(call["schema"], "__name__", ""): call for call in calls}
    assert by_schema["MemoryFactUpdateResult"]["fallback_on_invalid"] is True


async def test_a_salvaged_reply_logs_how_many_items_it_dropped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger="app.gateways.structured_completion")
    reply = (
        '{"ops": [{"op": "add", "type": "fact", "text": "User likes tea", "confidence": 0.9},'
        ' {"op": "add", "text": "Private words"}], "reply": "Done"}'
    )
    result, _ = await _ask([reply], schema=MemoryFactUpdateResult)
    assert isinstance(result, MemoryFactUpdateResult) and len(result.ops) == 1
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("kept part of a reply" in w and "dropped=1" in w for w in warnings)
    # The count only: the dropped op's text never reaches the log.
    assert not any("Private words" in w for w in warnings)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure, level",
    [(ConnectionError("redis down"), logging.DEBUG), (TypeError("a bug"), logging.WARNING)],
)
async def test_a_count_that_fails_never_raises_and_a_bug_is_a_warning(
    structured_invalid_redis, caplog: pytest.LogCaptureFixture, failure: Exception, level: int
) -> None:
    """The counter runs in the background: an outage is quiet, anything else is reported."""
    from app.gateways import structured_completion

    with (
        patch.object(structured_completion, "hincr_with_ttl", AsyncMock(side_effect=failure)),
        caplog.at_level(logging.DEBUG, logger=structured_completion.logger.name),
    ):
        await structured_completion._count_invalid("memory-model:Title")

    (record,) = [r for r in caplog.records if "invalid count not recorded" in r.getMessage()]
    assert record.levelno == level


@pytest.mark.asyncio
async def test_bad_json_says_why_never_what(caplog: pytest.LogCaptureFixture) -> None:
    """A cut reply says so (finish=length) with its size, never its text: 11 picture reads in
    two days were "bad JSON" with nothing to tell a short budget from a broken model."""
    caplog.set_level(logging.WARNING, logger="app.gateways.structured_completion")
    cut = '{"actions": [{"action": "add", "topic": "secret words'
    response = _completion(cut)
    response.choices[0].finish_reason = "length"
    with patch.object(provider_call, "acompletion", AsyncMock(return_value=response)):
        result = await litellm_gateway.complete_structured(
            settings=_SETTINGS,
            model_alias="free-chat",
            messages=[{"role": "user", "content": "x"}],
            schema=_ActionList,
            allow_fallback=False,
        )
    assert result is None
    warnings = [r.getMessage() for r in caplog.records if "bad JSON" in r.getMessage()]
    assert warnings and f"finish=length chars={len(cut)}" in warnings[0]
    assert "secret words" not in " ".join(warnings)
