"""The to-do list in the prompt of a turn the read says asks about it (``chat.todos_list``).

"что у меня в списке задач?" (local review of #2759): the read said it asks about the list,
the rows are read back only in English, and no word rule loaded the list for the model, so
it said it could not see it."""  # noqa: RUF002 - a Russian message

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.modules import todos as todos_service
from app.modules.chat.todos_list import load_the_list
from app.tests.fakes import isolated_settings, make_user
from app.tests.modules.chat.test_decided_photo_and_draft import _read, _turn

_SETTINGS = isolated_settings()
_RU = "что у меня в списке задач?"
_SECTION = f"{todos_service.TODO_HINT}\n\nUser To-do list: empty."


@asynccontextmanager
async def _session() -> Any:
    yield MagicMock()


def _loaded(build: AsyncMock) -> Any:
    return (
        patch("app.core.db.SessionLocal", _session),
        patch.object(todos_service, "build_todos_system_section", build),
    )


@pytest.mark.asyncio
async def test_a_list_question_the_read_calls_one_gets_the_list() -> None:
    ctx = _turn(_RU, _read(todos=True), "rules", [])
    build = AsyncMock(return_value=_SECTION)
    session, builder = _loaded(build)
    with session, builder:
        await load_the_list(ctx, _SETTINGS, _read(todos=True))
    assert build.await_args is not None and build.await_args.kwargs["asked"] is True
    assert any(_SECTION in str(m["content"]) for m in ctx.prompt_messages)
    assert ctx.prompt_messages[-1]["content"] == _RU


@pytest.mark.parametrize("todos", [False, None])
@pytest.mark.asyncio
async def test_no_list_question_loads_nothing(todos: bool | None) -> None:
    ctx = _turn(_RU, _read(todos=todos), "rules", [])
    build = AsyncMock(return_value=_SECTION)
    session, builder = _loaded(build)
    with session, builder:
        await load_the_list(ctx, _SETTINGS, _read(todos=todos))
    build.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_list_the_words_loaded_is_not_loaded_twice() -> None:
    ctx = _turn("whats on my to do list", _read(todos=True), _SECTION, [])
    build = AsyncMock(return_value=_SECTION)
    session, builder = _loaded(build)
    with session, builder:
        await load_the_list(ctx, _SETTINGS, _read(todos=True))
    build.assert_not_awaited()


@pytest.mark.asyncio
async def test_asked_loads_the_list_whatever_the_words() -> None:
    session = MagicMock()
    user = make_user()
    rows = AsyncMock(return_value=[])
    with patch("app.modules.todos.repository.list_for_user", rows):
        section = await todos_service.build_todos_system_section(
            session, user, _SETTINGS, query_text=_RU, asked=True
        )
    assert section is not None and todos_service.TODO_HINT in section
    rows.assert_awaited_once()


@pytest.mark.parametrize(("odds", "loads"), [(0.66, True), (0.5, True), (0.3, False)])
@pytest.mark.asyncio
async def test_a_question_under_the_read_backs_line_still_loads_the_list(
    odds: float, loads: bool
) -> None:
    # "is my dentist thing this week or next" reads under 0.9: no read-back, the model
    # answers, and a dentist visit saved only as a to-do must reach it (review of #2959).
    message = "is my dentist thing this week or next"
    read = _read(todos=False, todos_odds=odds)
    ctx = _turn(message, read, "rules", [])
    build = AsyncMock(return_value=_SECTION)
    session, builder = _loaded(build)
    with session, builder:
        await load_the_list(ctx, _SETTINGS, read)
    assert (build.await_count == 1) is loads
