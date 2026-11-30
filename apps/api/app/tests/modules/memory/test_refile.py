"""Facts an old area page held are filed under the fixed topics (``refile``).

The owner's memory had a "Lake Tana" page (2026-11-28): no page per subject, ever again.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.memory import refile
from app.modules.memory.refile import AreaFact, Refiling, _Filings, chosen_topics
from app.tests.fakes import FakeSessionCM, fake_session


def _facts(*texts: str) -> list[AreaFact]:
    return [AreaFact(id=uuid4(), text=text, area="area:lake-tana") for text in texts]


@pytest.mark.parametrize(
    ("answer", "topics"),
    [
        (
            {"facts": [{"fact": 1, "topic": "goals"}, {"fact": 2, "topic": "interests"}]},
            ["goals", "interests"],
        ),
        # An area or a made-up topic, read and fitting none of the topics: Other.
        (
            {"facts": [{"fact": 1, "topic": "area:lake-tana"}, {"fact": 2, "topic": "fishing"}]},
            ["notes", "notes"],
        ),
        # A fact the answer leaves out, or no answer at all: it keeps its area, unread.
        ({"facts": [{"fact": 2, "topic": " Side-Projects "}]}, ["side-projects"]),
        (None, []),
    ],
)
def test_each_area_fact_gets_a_fixed_topic(answer, topics):
    facts = _facts("User plans a fishing company on Lake Tana", "User likes fishing")
    filings = None if answer is None else _Filings.model_validate(answer)
    assert [move.topic for move in chosen_topics(facts, filings)] == topics


@pytest.mark.asyncio
async def test_refilings_read_each_batch_once():
    facts = _facts(*(f"Fact {number}" for number in range(45)))
    complete = AsyncMock(
        return_value=_Filings.model_validate({"facts": [{"fact": 1, "topic": "goals"}]})
    )
    with (
        patch.object(refile, "area_facts", AsyncMock(return_value=facts)),
        patch.object(refile.litellm_gateway, "complete_structured", complete),
    ):
        moves = await refile.refilings(Settings(), uuid4())
    assert complete.await_count == 2
    # Each batch's answer filed only its first fact: the rest keep their area.
    assert [move.topic for move in moves] == ["goals", "goals"]
    assert moves[1].fact is facts[40]


@pytest.mark.asyncio
async def test_applying_moves_the_facts_topic_and_type_together():
    session = fake_session()
    fact = _facts("User plans a fishing company on Lake Tana")[0]
    with (
        patch.object(refile, "SessionLocal", side_effect=[FakeSessionCM(session)]),
        patch.object(refile, "invalidate_memory_block", AsyncMock()) as invalidate,
    ):
        await refile.apply_refilings(uuid4(), [Refiling(fact, "goals")])
    statement = session.execute.await_args_list[0].args[0]
    values = {column.key: value.value for column, value in statement._values.items()}
    assert values == {"topic": "goals", "type": "focus"}
    session.commit.assert_awaited_once()
    invalidate.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(("area_fact_left", "areas_dropped"), [(None, True), (uuid4(), False)])
async def test_the_old_pages_titles_go_once_no_fact_is_filed_under_an_area(
    area_fact_left, areas_dropped
):
    session = fake_session()
    session.scalar.return_value = area_fact_left
    fact = _facts("User plans a fishing company on Lake Tana")[0]
    with (
        patch.object(refile, "SessionLocal", side_effect=[FakeSessionCM(session)]),
        patch.object(refile, "invalidate_memory_block", AsyncMock()),
    ):
        await refile.apply_refilings(uuid4(), [Refiling(fact, "goals")])
    tables = [call.args[0].table.name for call in session.execute.await_args_list]
    assert ("memory_areas" in tables) is areas_dropped


@pytest.mark.asyncio
async def test_a_batch_the_model_gave_no_answer_for_keeps_its_areas():
    facts = _facts("User plans a fishing company on Lake Tana", "User likes fishing")
    with (
        patch.object(refile, "area_facts", AsyncMock(return_value=facts)),
        patch.object(refile.litellm_gateway, "complete_structured", AsyncMock(return_value=None)),
    ):
        # Nothing is moved, so a later run reads them again.
        assert await refile.refilings(Settings(), uuid4()) == []
