"""The Decider's call through OpenRouter (``decider_gateway``), with no network."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.gateways import decider_gateway
from app.tests.fakes import isolated_settings


def _client(payload: dict[str, Any]) -> MagicMock:
    response = MagicMock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    client = MagicMock()
    client.post = AsyncMock(return_value=response)
    return client


@pytest.mark.asyncio
async def test_the_answers_are_validated_and_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(
        {
            "answers": {
                "subject": {"type": "choice", "choice": "physics", "confidence": 0.97},
                "hard": {"type": "noul", "noul": 0.93},
            },
            "usage": {"input_tokens": 262, "cost": 5.2e-06},
        }
    )
    monkeypatch.setattr(decider_gateway, "get_pooled_client", lambda _timeout: client)
    reply = await decider_gateway.decide(
        isolated_settings(openrouter_api_key="sk-or-test"),
        model="perplexity/pplx-decider-v1.2",
        state="The user's last message: hi",
        questions={"hard": {"type": "noul", "instructions": "hard?"}},
        seconds=1.0,
    )
    assert reply.answers["subject"].choice == "physics"
    assert reply.answers["hard"].noul == 0.93 and reply.usage.cost == 5.2e-06
    body = client.post.await_args.kwargs["json"]
    assert body["model"] == "perplexity/pplx-decider-v1.2" and "hard" in body["questions"]
    assert client.post.await_args.kwargs["timeout"] == 1.0


@pytest.mark.asyncio
async def test_no_key_never_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client({})
    monkeypatch.setattr(decider_gateway, "get_pooled_client", lambda _timeout: client)
    with pytest.raises(RuntimeError):
        await decider_gateway.decide(
            isolated_settings(openrouter_api_key=""), model="m", state="s", questions={}, seconds=1
        )
    client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_answer_out_of_shape_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        decider_gateway, "get_pooled_client", lambda _timeout: _client({"answers": "nope"})
    )
    with pytest.raises(ValueError):
        await decider_gateway.decide(
            isolated_settings(openrouter_api_key="k"), model="m", state="s", questions={}, seconds=1
        )


@pytest.mark.parametrize(("refusals", "calls"), [(0, 1), (1, 2), (2, 2)])
@pytest.mark.asyncio
async def test_a_refusal_for_the_rate_limit_is_asked_once_more(
    refusals: int, calls: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = httpx.Request("POST", decider_gateway.DECISIONS_URL)
    answered = {"answers": {"writes": {"type": "noul", "noul": 1.0}}}
    replies = [httpx.Response(429, request=asked) for _ in range(refusals)]
    replies.append(httpx.Response(200, json=answered, request=asked))
    client = MagicMock()
    client.post = AsyncMock(side_effect=replies)
    monkeypatch.setattr(decider_gateway, "get_pooled_client", lambda _timeout: client)

    async def ask() -> decider_gateway.DeciderReply:
        return await decider_gateway.decide(
            isolated_settings(openrouter_api_key="k"), model="m", state="s", questions={}, seconds=1
        )

    if refusals > 1:
        with pytest.raises(httpx.HTTPStatusError):
            await ask()
    else:
        assert (await ask()).answers["writes"].noul == 1.0
    assert client.post.await_count == calls


@pytest.mark.asyncio
async def test_asking_again_shares_the_first_asks_time(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = httpx.Request("POST", decider_gateway.DECISIONS_URL)
    calls = 0

    async def post(*_args: object, **_kwargs: object) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls > 1:
            await asyncio.Event().wait()
        return httpx.Response(429, request=asked)

    monkeypatch.setattr(
        decider_gateway, "get_pooled_client", lambda _timeout: SimpleNamespace(post=post)
    )
    settings = isolated_settings(openrouter_api_key="k")
    with pytest.raises(TimeoutError):
        await decider_gateway.decide(settings, model="m", state="s", questions={}, seconds=0.1)
    assert calls == 2
