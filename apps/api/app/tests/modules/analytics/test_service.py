from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.models.schemas import ProductEventBatchIn, ProductEventIn
from app.modules.analytics import service as product_analytics
from app.tests.fakes import fake_session


@pytest.mark.asyncio
async def test_record_batch_persists_allowlisted_metadata() -> None:
    session = AsyncMock()
    batch = ProductEventBatchIn.model_validate(
        {
            "events": [
                {
                    "name": "paywall_viewed",
                    "properties": {"source": "settings"},
                    "platform": "ios",
                    "app_version": "1.2.3",
                    "installation_id": "install-id",
                }
            ]
        }
    )

    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch",
        AsyncMock(),
    ) as create_batch:
        await product_analytics.record_batch(session, uuid4(), batch)

    call = create_batch.await_args
    assert call is not None
    rows = call.args[1]
    assert len(rows) == 1
    assert rows[0].name == "paywall_viewed"
    assert rows[0].properties == {"source": "settings"}
    create_batch.assert_awaited_once()
    session.commit.assert_awaited_once()
    session.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_record_batch_accepts_bucketed_chat_ttft_only() -> None:
    session = AsyncMock()
    batch = ProductEventBatchIn.model_validate(
        {
            "events": [
                {
                    "name": "chat_ttft",
                    "properties": {
                        "latency_bucket": "2000_3999",
                        "transport": "sse",
                        "has_attachment": "no",
                        "sample_rate": "0.2",
                    },
                }
            ]
        }
    )

    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch",
        AsyncMock(),
    ) as create_batch:
        await product_analytics.record_batch(session, uuid4(), batch)

    call = create_batch.await_args
    assert call is not None
    rows = call.args[1]
    assert rows[0].name == "chat_ttft"
    assert rows[0].properties == {
        "latency_bucket": "2000_3999",
        "transport": "sse",
        "has_attachment": "no",
        "sample_rate": "0.2",
    }


@pytest.mark.asyncio
async def test_record_batch_rejects_raw_chat_latency_value() -> None:
    session = AsyncMock()
    batch = ProductEventBatchIn.model_validate(
        {
            "events": [
                {
                    "name": "chat_ttft",
                    "properties": {
                        "latency_bucket": "4821",
                        "transport": "ws",
                        "has_attachment": "no",
                        "sample_rate": "0.2",
                    },
                }
            ]
        }
    )

    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch",
        AsyncMock(),
    ) as create_batch:
        with pytest.raises(ValueError, match="Invalid latency_bucket"):
            await product_analytics.record_batch(session, uuid4(), batch)

    create_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_record_batch_rejects_unexpected_properties() -> None:
    session = AsyncMock()
    batch = ProductEventBatchIn.model_validate(
        {
            "events": [
                {
                    "name": "purchase_started",
                    "properties": {"prompt": "never store this"},
                }
            ]
        }
    )

    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch",
        AsyncMock(),
    ) as create_batch:
        with pytest.raises(ValueError, match="Invalid properties"):
            await product_analytics.record_batch(session, uuid4(), batch)

    create_batch.assert_not_awaited()
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_client_cannot_post_an_event_the_server_records() -> None:
    """``reply_rated`` is written when a rating saves; one posted by a client would count a
    rating nobody gave. The whole batch is refused, the valid event with it."""
    session = fake_session()
    batch = ProductEventBatchIn.model_validate(
        {
            "events": [
                {"name": "paywall_viewed", "properties": {"source": "settings"}},
                {
                    "name": "reply_rated",
                    "properties": {"rating": "up", "model": "other", "kind": "text"},
                },
            ]
        }
    )

    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch",
        AsyncMock(),
    ) as create_batch:
        with pytest.raises(ValueError, match="recorded by the server"):
            await product_analytics.record_batch(session, uuid4(), batch)

    create_batch.assert_not_awaited()
    session.commit.assert_not_awaited()
    assert product_analytics.SERVER_EVENTS <= set(product_analytics.EVENT_NAMES)


@pytest.mark.asyncio
async def test_record_batch_rolls_back_failed_persistence() -> None:
    session = AsyncMock()
    batch = ProductEventBatchIn.model_validate(
        {"events": [{"name": "purchase_succeeded", "properties": {"plan": "pro"}}]}
    )

    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch",
        AsyncMock(side_effect=RuntimeError("database unavailable")),
    ):
        with pytest.raises(RuntimeError, match="database unavailable"):
            await product_analytics.record_batch(session, uuid4(), batch)

    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()


_OUTCOME = {
    "completion": "stopped",
    "error_code": "none",
    "tool": "searching",
    "sample_rate": "0.2",
}


@pytest.mark.asyncio
async def test_record_batch_accepts_a_metadata_only_chat_turn_outcome() -> None:
    session = AsyncMock()
    batch = ProductEventBatchIn.model_validate(
        {"events": [{"name": "chat_turn_outcome", "properties": _OUTCOME, "platform": "ios"}]}
    )
    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch", AsyncMock()
    ) as create_batch:
        await product_analytics.record_batch(session, uuid4(), batch)

    call = create_batch.await_args
    assert call is not None
    assert call.args[1][0].properties == _OUTCOME


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "properties",
    [
        {**_OUTCOME, "error_code": "That model isn't responding right now."},
        {**_OUTCOME, "tool": "searching for flights to Lagos"},
        {**_OUTCOME, "completion": "user typed: what is my salary"},
        {**_OUTCOME, "prompt": "never store this"},
        {"completion": "complete", "error_code": "none"},
    ],
)
async def test_record_batch_rejects_free_text_in_a_chat_turn_outcome(
    properties: dict[str, str],
) -> None:
    session = AsyncMock()
    batch = ProductEventBatchIn.model_validate(
        {"events": [{"name": "chat_turn_outcome", "properties": properties}]}
    )
    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch", AsyncMock()
    ) as create_batch:
        with pytest.raises(ValueError, match="Invalid"):
            await product_analytics.record_batch(session, uuid4(), batch)
    create_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_database_stores_chat_ttft_and_chat_turn_outcome(db_session) -> None:
    """Regression: chat_ttft was allowlisted but the table's check constraint
    refused it, so every sample failed at commit (migration 0113)."""
    from app.repositories import users

    user = await users.create(
        db_session,
        email=f"{uuid4()}@example.com",
        name="Analytics",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    batch = ProductEventBatchIn.model_validate(
        {
            "events": [
                {"name": "chat_turn_outcome", "properties": _OUTCOME},
                {
                    "name": "chat_ttft",
                    "properties": {
                        "latency_bucket": "lt500",
                        "transport": "ws",
                        "has_attachment": "no",
                        "sample_rate": "0.2",
                    },
                },
            ]
        }
    )
    await product_analytics.record_batch(db_session, user.id, batch)


_TTFT = {
    "latency_bucket": "500_999",
    "transport": "ws",
    "has_attachment": "no",
    "sample_rate": "0.2",
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "properties"),
    [
        ("chat_ttft", _TTFT),
        ("chat_ttft", {**_TTFT, "paint_bucket": "lt50"}),
        ("chat_turn_outcome", _OUTCOME),
        ("chat_turn_outcome", {**_OUTCOME, "send_ready_bucket": "100_249"}),
        ("chat_turn_outcome", {**_OUTCOME, "send_ready_bucket": "none"}),
    ],
)
async def test_record_batch_takes_the_newer_bucketed_fields_or_none(
    name: str, properties: dict[str, str]
) -> None:
    """Apps that predate a field still send the event without it."""
    session = fake_session()
    batch = ProductEventBatchIn.model_validate(
        {"events": [{"name": name, "properties": properties}]}
    )
    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch", AsyncMock()
    ) as create_batch:
        await product_analytics.record_batch(session, uuid4(), batch)

    call = create_batch.await_args
    assert call is not None
    assert call.args[1][0].properties == properties


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "properties"),
    [
        ("chat_ttft", {**_TTFT, "paint_bucket": "37"}),
        ("chat_turn_outcome", {**_OUTCOME, "send_ready_bucket": "412"}),
        # A field belongs to its own event only.
        ("chat_ttft", {**_TTFT, "send_ready_bucket": "lt100"}),
        ("chat_turn_outcome", {**_OUTCOME, "paint_bucket": "lt50"}),
        # The newer field never stands in for a required one.
        ("chat_ttft", {"transport": "ws", "has_attachment": "no", "paint_bucket": "lt50"}),
    ],
)
async def test_record_batch_rejects_raw_or_misplaced_newer_fields(
    name: str, properties: dict[str, str]
) -> None:
    session = fake_session()
    batch = ProductEventBatchIn.model_validate(
        {"events": [{"name": name, "properties": properties}]}
    )
    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch", AsyncMock()
    ) as create_batch:
        with pytest.raises(ValueError, match="Invalid"):
            await product_analytics.record_batch(session, uuid4(), batch)
    create_batch.assert_not_awaited()


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        ("Paris is the capital of France.", "text"),
        ("It rains there.\n\n```sources\n[]\n```", "search"),
        ("Here:\n\n```python\nprint(1)\n```", "code"),
        ("So:\n\n```answer\nverified: true\nx = 2\n```", "answer"),
        ("```graph\n{}\n```", "visual"),
        ("[Image: /attachments/0b1c4e3a-0000-4000-8000-000000000000/file]", "image"),
        # A checked answer stays an answer, whatever else the reply draws.
        ("```answer\nx = 2\n```\n\n```graph\n{}\n```", "answer"),
    ],
)
def test_reply_kind_reads_what_a_reply_was(content: str, kind: str) -> None:
    assert product_analytics.reply_kind(content) == kind


@pytest.mark.asyncio
async def test_a_rating_is_recorded_as_metadata_only() -> None:
    session = fake_session()
    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch", AsyncMock()
    ) as create:
        await product_analytics.record_reply_rating(
            session, uuid4(), rating="down", model="smart-chat", content="The secret is 42."
        )
    assert create.await_args is not None
    (event,) = create.await_args.args[1]
    assert event.name == "reply_rated"
    assert event.properties == {"rating": "down", "model": "smart-chat", "kind": "text"}
    assert "42" not in str(event.properties)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reasons", "recorded"),
    [
        (["unclear"], ["unclear"]),
        (["wrong", "other"], ["wrong", "other"]),
        (["wrong", "too_long", "unsafe"], ["wrong", "too_long", "unsafe"]),
    ],
)
async def test_each_dislike_reason_is_an_event_of_its_own(
    reasons: list[str], recorded: list[str]
) -> None:
    """One event per reason picked, each naming one code, so ratings are counted from the
    events without a reason and each reason from its own."""
    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch", AsyncMock()
    ) as create:
        await product_analytics.record_reply_rating(
            fake_session(),
            uuid4(),
            rating="down",
            model="smart-chat",
            content="Hi",
            rated=False,
            reasons=reasons,
        )
    assert create.await_args is not None
    events = create.await_args.args[1]
    assert [event.properties["reason"] for event in events] == recorded
    for event in events:
        assert event.name == "reply_rated"
        assert event.properties == {
            "rating": "down",
            "model": "smart-chat",
            "kind": "text",
            "reason": event.properties["reason"],
        }
        product_analytics._validate_properties(
            ProductEventIn(name="reply_rated", properties=event.properties)
        )
    # Every reason code is on the event's allowlist, and nothing else is.
    optional = product_analytics._OPTIONAL_PROPERTIES["reply_rated"]["reason"]
    assert optional == {"wrong", "no_answer", "too_long", "unclear", "unsafe", "other"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rated", "reasons", "recorded"),
    [
        # The thumb's own request: the rating's event, no reason.
        (True, None, [None]),
        # Submit after the thumb saved the down: the reasons only, the rating not again.
        (False, ["wrong", "unsafe"], ["wrong", "unsafe"]),
        # Submit that saved the down itself (the thumb failed or came after): both.
        (True, ["unclear"], [None, "unclear"]),
        # Nothing changed and no reason: nothing to count.
        (False, None, []),
    ],
)
async def test_a_rating_is_recorded_once_beside_its_reasons(
    rated: bool, reasons: list[str] | None, recorded: list[str | None]
) -> None:
    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch", AsyncMock()
    ) as create:
        await product_analytics.record_reply_rating(
            fake_session(),
            uuid4(),
            rating="down",
            model="smart-chat",
            content="Hi",
            rated=rated,
            reasons=reasons,
        )
    if not recorded:
        create.assert_not_awaited()
        return
    assert create.await_args is not None
    events = create.await_args.args[1]
    assert [event.properties.get("reason") for event in events] == recorded


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rating", "model", "expected"), [(None, "openai/gpt-4o", ("none", "other"))]
)
async def test_a_cleared_rating_and_an_unknown_model_stay_in_the_allowlist(
    rating, model, expected
) -> None:
    with patch(
        "app.modules.analytics.service.product_events_repo.create_batch", AsyncMock()
    ) as create:
        await product_analytics.record_reply_rating(
            fake_session(), uuid4(), rating=rating, model=model, content="Hi"
        )
    assert create.await_args is not None
    (event,) = create.await_args.args[1]
    assert (event.properties["rating"], event.properties["model"]) == expected
