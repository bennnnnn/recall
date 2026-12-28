"""Taking a model out of the catalog needs no data migration (review 2026-11-12 §3.2).

A phone that still names a removed model could not send: the dead alias failed validation.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models import model_catalog
from app.models.model_removal import REMOVED_ALIASES, requested_choice
from app.models.schemas.chats import ChatCreate, ChatMessageRequest
from app.modules.billing import plan
from app.modules.chat.model_routing.choice import resolve_user_model_override
from app.tests.api_support import api_user
from app.tests.fakes import isolated_settings

# A free-plan model the catalog took out on 2026-12-06 (the owner's call), with GPT-6 Luna
# and Qwen3.8 Flash: the removal these tests hold.
REMOVED = "glm-5.3-flash"


@pytest.fixture
def removed() -> str:
    """``REMOVED``, out of the catalog and listed as removed, as a removal does both."""
    assert REMOVED not in model_catalog.known_ids()
    assert REMOVED in REMOVED_ALIASES
    return REMOVED


@pytest.mark.parametrize(
    ("value", "choice"),
    [
        ("auto", "auto"),
        ("free-chat", "free-chat"),
        (REMOVED, "auto"),
        ("hy4-flash", "auto"),
        ("qwen-4", "auto"),
    ],
)
def test_a_request_naming_a_removed_model_is_auto(removed: str, value: str, choice: str) -> None:
    assert requested_choice(value) == choice
    assert ChatMessageRequest.model_validate({"model": value}).model == choice
    assert ChatCreate.model_validate({"model": value}).model == choice


@pytest.mark.parametrize(
    "value",
    # Shaped like an alias or not, a name the catalog never had is refused: a typo of a
    # real alias, another app's model, a made-up lane (review of PR #2420).
    [
        "smart-chta",
        "fake-model",
        "gpt-4o",
        "image-search-model",
        "not-a-model",
        "Not A Model!",
        "",
        "x" * 80,
        "free chat",
    ],
)
def test_a_name_no_alias_ever_had_is_still_refused(value: str) -> None:
    with pytest.raises(ValidationError, match="Unknown model alias"):
        ChatMessageRequest.model_validate({"model": value})


def test_a_removed_alias_is_one_the_catalog_no_longer_has() -> None:
    """An alias brought back is the catalog's again, and every catalog alias is itself."""
    assert not REMOVED_ALIASES & model_catalog.known_ids()
    for alias in model_catalog.known_ids():
        assert requested_choice(alias) == alias
    for alias in REMOVED_ALIASES:
        assert requested_choice(alias) == "auto"


def test_a_message_naming_the_removed_model_gets_an_answer(removed: str) -> None:
    """The stuck phone: it still names the removed model."""
    settings = isolated_settings(mock_llm_enabled=True)
    request = ChatMessageRequest.model_validate({"content": "hi", "model": removed})
    user = api_user()
    model = resolve_user_model_override(user, request.model, "hi", settings)
    assert model in plan.model_pool(user, settings)
