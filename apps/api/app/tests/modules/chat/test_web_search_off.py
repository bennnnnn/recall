""" "Web search off" in Settings: the reply says it cannot check, never offers to."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.orm import User
from app.modules.chat.prompt.prompt_builder import build_prompt_messages
from app.modules.chat.prompt_constants import WEB_SEARCH_OFF_HINT
from app.modules.conversation import chats_repository, messages_repository
from app.tests.modules.chat.chat_test_support import system_prompt


def _user(search_on: bool = True, images_on: bool = True) -> User:
    user = MagicMock()
    user.web_search_enabled = search_on
    user.image_search_enabled = images_on
    user.id = uuid4()
    user.name = "Bini"
    user.email = "bini@example.com"
    user.location = None
    user.response_tone = None
    user.memory_enabled = True
    user.locale = "en"
    user.timezone = None
    user.custom_instructions = None
    return cast(User, user)


async def _system_prompt(
    query: str, settings: Settings, search_on: bool = True, images_on: bool = True
) -> str:
    current = SimpleNamespace(id=uuid4(), role="user", content=query)
    with (
        patch.object(chats_repository, "get_by_id", AsyncMock(return_value=None)),
        patch("app.modules.memory.retrieval.get_memory_block", AsyncMock(return_value="")),
        patch("app.modules.todos.build_todos_system_section", AsyncMock(return_value="")),
        patch.object(messages_repository, "list_recent", AsyncMock(return_value=[current])),
    ):
        messages = await build_prompt_messages(
            _user(search_on, images_on),
            uuid4(),
            settings,
            query_text=query,
            rich_context=False,
            current_user_message_id=current.id,
        )
    return system_prompt(messages)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user_on, server_on, told",
    [
        (True, True, False),
        (False, True, True),
        # A server without search is not the user's choice: no "turn it on in Settings".
        (True, False, False),
    ],
)
async def test_only_a_user_who_turned_search_off_is_told_so(user_on, server_on, told):
    settings = Settings(
        attachment_rag_enabled=False, chat_history_rag_enabled=False, web_search_enabled=server_on
    )
    system = await _system_prompt("who is the president of Kenya", settings, user_on)
    assert (WEB_SEARCH_OFF_HINT in system) is told


# Web search and Image search are two switches (owner, 2026-12-06): each one off is said, and
# only that one, and no photo is offered while Image search is off. The settings are the
# turn's, narrowed by the user's switches as ``stream_entry`` narrows them.
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "web_on, images_on", [(True, True), (False, True), (True, False), (False, False)]
)
async def test_each_search_switch_off_is_said_alone(web_on, images_on):
    from app.modules.account.profile import settings_for_user
    from app.modules.chat.prompt_constants import IMAGE_SEARCH_OFF_HINT, PHOTO_LOOKUP_HINT

    server = Settings(attachment_rag_enabled=False, chat_history_rag_enabled=False)
    user = SimpleNamespace(web_search_enabled=web_on, image_search_enabled=images_on)
    settings = settings_for_user(server, cast(User, user))
    system = await _system_prompt(
        "show me a photo of the Eiffel Tower", settings, web_on, images_on
    )
    assert (WEB_SEARCH_OFF_HINT in system) is not web_on
    assert (IMAGE_SEARCH_OFF_HINT in system) is not images_on
    if not images_on:
        assert PHOTO_LOOKUP_HINT not in system


def test_search_off_hint_points_to_the_setting_and_never_offers_a_search():
    assert "Settings, Data controls" in WEB_SEARCH_OFF_HINT
    assert "Never offer to search" in WEB_SEARCH_OFF_HINT  # safety phrase


@pytest.mark.asyncio
async def test_search_off_comes_after_the_rule_it_overrides():
    """The grounding rule forbids saying the app can't look something up (Claude Haiku wrote
    "I can't check live rankings from here" on a Pro phone test, 2026-11-11). With search
    off it is true: that note overrides "the rule above", so it must come after it."""
    from app.modules.chat.prompt_constants import FACT_GROUNDING_HINT

    settings = Settings(attachment_rag_enabled=False, chat_history_rag_enabled=False)
    system = await _system_prompt("who is the president of Kenya", settings, False)
    assert FACT_GROUNDING_HINT in system and WEB_SEARCH_OFF_HINT in system
    assert system.index(FACT_GROUNDING_HINT) < system.index(WEB_SEARCH_OFF_HINT)


@pytest.mark.parametrize(
    "switch", ["mcp_tool_loop_enabled", "reply_search_tool_enabled", "web_search_enabled"]
)
@pytest.mark.asyncio
async def test_search_off_on_the_server_says_the_app_cannot_look_it_up(switch: str):
    """Review (2026-11-11): the grounding rule's "the app looks it up when they say yes"
    held with a kill switch off. Then a note after it says it cannot, and offers nothing;
    it never points to the user's setting, which is not why."""
    from app.modules.chat.prompt_constants import FACT_GROUNDING_HINT, SEARCH_UNAVAILABLE_HINT

    on = Settings(attachment_rag_enabled=False, chat_history_rag_enabled=False)
    settings = on.model_copy(update={switch: False})
    system = await _system_prompt("who is the president of Kenya", settings)
    assert system.index(FACT_GROUNDING_HINT) < system.index(SEARCH_UNAVAILABLE_HINT)
    assert WEB_SEARCH_OFF_HINT not in system
    assert SEARCH_UNAVAILABLE_HINT not in await _system_prompt("who is the president", on)
