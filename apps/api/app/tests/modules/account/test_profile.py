"""Tests for profile name normalization."""

import pytest

from app.core.validation import normalize_avatar_url
from app.models.schemas import UserUpdate
from app.modules.account.profile import (
    effective_location_label,
    normalize_client_coordinates,
    normalize_client_location,
    normalize_display_name,
    user_location_label,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  Ada   Lovelace  ", "Ada Lovelace"),
        ("Cher", "Cher"),
        ("  bini  ", "Bini"),
        ("", None),
        ("   ", None),
        ("x" * 81, None),
        (None, None),
    ],
)
def test_normalize_display_name(raw: str | None, expected: str | None):
    assert normalize_display_name(raw) == expected


@pytest.mark.parametrize(
    "typed, shown",
    [
        ("bini", "Bini"),
        ("jean-luc o'neil", "Jean-Luc O'Neil"),
        ("o\u2019brien", "O\u2019Brien"),
        ("ñandú pérez", "Ñandú Pérez"),
        # An accent typed as its own mark belongs to the letter before it.
        ("pe\u0301rez", "Pe\u0301rez"),
        ("n\u0303andu\u0301", "N\u0303andu\u0301"),
        ("\u043c\u0430\u0438\u0306\u044f", "\u041c\u0430\u0438\u0306\u044f"),
        ("mary_ann", "Mary_Ann"),
        # A letter whose capital is two keeps as typed, so the name keeps its length.
        ("ßa" + "a" * 78, "ßa" + "a" * 78),
        ("anna ßa", "Anna ßa"),
        ("bini2", "Bini2"),
        # A capital the user typed keeps the name as written.
        ("McDonald", "McDonald"),
        ("de Silva", "de Silva"),
        ("BINI", "BINI"),
        # A script with no case.
        ("አበበ", "አበበ"),
        ("李雷", "李雷"),
    ],
)
def test_proper_name_capitalizes_only_a_name_typed_in_lowercase(typed: str, shown: str):
    from app.core.validation import proper_name

    assert proper_name(typed) == shown


def test_user_update_normalizes_name():
    update = UserUpdate(name="  Grace   Hopper  ")
    assert update.name == "Grace Hopper"


def test_user_update_rejects_blank_name():
    with pytest.raises(ValueError):
        UserUpdate(name="   ")


def test_user_update_accepts_uploaded_avatar_path():
    attachment_id = "11111111-1111-1111-1111-111111111111"
    update = UserUpdate(avatar_url=f"/attachments/{attachment_id}/file")
    assert update.avatar_url == f"/attachments/{attachment_id}/file"


@pytest.mark.parametrize(
    "raw",
    [
        "https://evil.example/pic.png",
        "javascript:alert(1)",
        "/attachments/not-a-uuid/file",
        "/attachments/11111111-1111-1111-1111-111111111111/files",
        " /attachments/11111111-1111-1111-1111-111111111111/file/../x",
    ],
)
def test_user_update_rejects_non_upload_avatar(raw: str):
    with pytest.raises(ValueError):
        UserUpdate(avatar_url=raw)
    with pytest.raises(ValueError):
        normalize_avatar_url(raw)


def test_user_update_accepts_iana_timezone():
    update = UserUpdate(timezone="America/New_York")
    assert update.timezone == "America/New_York"


def test_user_update_rejects_invalid_timezone():
    with pytest.raises(ValueError):
        UserUpdate(timezone="Not/A/Zone")


def test_user_location_label_requires_enabled():
    class U:
        location_enabled = False
        location = "Oakland, CA"

    assert user_location_label(U()) is None


def test_user_location_label_when_enabled():
    class U:
        location_enabled = True
        location = "  Oakland, CA  "

    assert user_location_label(U()) == "Oakland, CA"


def test_normalize_client_location():
    assert normalize_client_location("  San Francisco, CA  ") == "San Francisco, CA"
    assert normalize_client_location("") is None
    assert normalize_client_location("x" * 201) is None


def test_effective_location_label_ignores_client_when_disabled():
    class U:
        location_enabled = False
        location = None

    assert effective_location_label(U(), "San Francisco, CA") is None


def test_effective_location_label_prefers_client_when_enabled():
    class U:
        location_enabled = True
        location = "Oakland, CA"

    assert effective_location_label(U(), "San Francisco, CA") == "San Francisco, CA"


def test_effective_location_label_falls_back_to_profile():
    class U:
        location_enabled = True
        location = "Oakland, CA"

    assert effective_location_label(U(), None) == "Oakland, CA"


def test_normalize_client_coordinates():
    assert normalize_client_coordinates(37.8, -122.4) == (37.8, -122.4)
    assert normalize_client_coordinates(None, None) is None
    assert normalize_client_coordinates(37.8, None) is None
    assert normalize_client_coordinates(91.0, 0.0) is None


# Web search can be turned off (Settings → Data controls): one narrowed copy of the
# server's switches covers every search path for that user's turns.
@pytest.mark.parametrize("name", ["web_search_enabled", "image_search_enabled"])
def test_search_settings_are_on_by_default_and_can_be_turned_off(name):
    from app.models.orm import User

    column = User.__table__.c[name]
    assert column.default.arg is True and column.server_default is not None
    assert getattr(UserUpdate(**{name: False}), name) is False


@pytest.mark.parametrize("enabled", [True, None])
def test_settings_for_user_keeps_the_server_switches_when_search_is_on(enabled):
    from types import SimpleNamespace

    from app.core.config import Settings
    from app.modules.account.profile import settings_for_user

    settings = Settings(web_search_enabled=True, image_search_enabled=True)
    # None: a row built in code and not saved yet, which takes the column's default.
    user = SimpleNamespace(web_search_enabled=enabled, image_search_enabled=enabled)
    assert settings_for_user(settings, user) is settings


# Settings → Data controls has two switches (owner, 2026-12-06): each turns off its own
# lookups and leaves the other's alone.
@pytest.mark.parametrize(
    "web_on, image_on",
    [(False, True), (True, False), (False, False)],
)
def test_settings_for_user_turns_off_each_search_the_user_turned_off(web_on, image_on):
    from types import SimpleNamespace

    from app.core.config import Settings
    from app.modules.account.profile import settings_for_user

    settings = Settings(web_search_enabled=True, image_search_enabled=True)
    user = SimpleNamespace(web_search_enabled=web_on, image_search_enabled=image_on)
    narrowed = settings_for_user(settings, user)
    assert narrowed.web_search_enabled is web_on
    assert narrowed.image_search_enabled is image_on
    # The server's own settings are untouched for everyone else.
    assert settings.web_search_enabled is True and settings.image_search_enabled is True


# What each switch stops, at the gateways every search path ends in (mock search, so no
# network): web search off still finds photos, image search off still searches the web.
@pytest.mark.asyncio
@pytest.mark.parametrize("web_on, image_on", [(False, True), (True, False)])
async def test_each_search_switch_stops_only_its_own_lookups(web_on, image_on):
    from types import SimpleNamespace

    from app.core.config import Settings
    from app.gateways.image_search_gateway import search_images
    from app.gateways.web_search_gateway import search_web
    from app.modules.account.profile import settings_for_user

    settings = Settings(
        web_search_enabled=True,
        image_search_enabled=True,
        mock_llm_enabled=True,
        tavily_api_key="",
    )
    user = SimpleNamespace(web_search_enabled=web_on, image_search_enabled=image_on)
    narrowed = settings_for_user(settings, user)
    assert bool(await search_web(narrowed, "weather in Addis Ababa today")) is web_on
    assert bool(await search_images(narrowed, "Entoto mountains")) is image_on


# Consent to outside AI services (Apple 5.1.2(i)): the server stamps the time.
@pytest.mark.parametrize(
    "fields, expected",
    [
        ({"ai_data_consent": True, "name": "Ada"}, {"name": "Ada", "ai_data_consent_at": "NOW"}),
        ({"ai_data_consent": False}, {"ai_data_consent_at": None}),
        ({"ai_data_consent": None, "job": "x"}, {"job": "x"}),
        ({"job": "x"}, {"job": "x"}),
    ],
)
def test_with_ai_data_consent_turns_the_answer_into_the_column(fields, expected):
    from datetime import UTC, datetime

    from app.modules.account.profile import with_ai_data_consent

    now = datetime(2026, 10, 19, tzinfo=UTC)
    snapshot = dict(fields)
    resolved = {key: now if value == "NOW" else value for key, value in expected.items()}
    assert with_ai_data_consent(fields, now=now) == resolved
    assert fields == snapshot


def test_ai_data_consent_column_is_nullable_without_a_default():
    from app.models.orm import User

    column = User.__table__.c.ai_data_consent_at
    assert column.nullable is True
    assert column.default is None and column.server_default is None
    assert UserUpdate(ai_data_consent=True).ai_data_consent is True


@pytest.mark.parametrize(
    "fields, stamped",
    [
        ({"location_enabled": False, "location": None}, True),
        ({"location_enabled": True}, True),
        ({"location": "Oakland, CA"}, False),
        ({"location_enabled": None}, False),
    ],
)
def test_with_location_choice_stamps_only_a_switch_the_user_set(fields, stamped):
    from datetime import UTC, datetime

    from app.modules.account.profile import with_location_choice

    now = datetime(2026, 11, 8, tzinfo=UTC)
    snapshot = dict(fields)
    expected = {**fields, "location_chosen_at": now} if stamped else fields
    assert with_location_choice(fields, now=now) == expected
    assert fields == snapshot


def test_location_choice_column_is_nullable_without_a_default():
    from app.models.orm import User

    column = User.__table__.c.location_chosen_at
    assert column.nullable is True
    assert column.default is None and column.server_default is None


def _update_fields_by_column(nullable: bool) -> list[str]:
    from app.models.orm import User

    columns = User.__table__.c
    return [
        name
        for name in UserUpdate.model_fields
        if name in columns and columns[name].nullable is nullable
    ]


@pytest.mark.parametrize("field", _update_fields_by_column(nullable=False))
def test_user_update_rejects_null_for_a_setting_stored_not_null(field):
    # Written as is, a null failed the column with a 500; a field left out is left alone.
    with pytest.raises(ValueError):
        UserUpdate.model_validate({field: None})
    assert field not in UserUpdate.model_validate({}).model_dump(exclude_unset=True)


@pytest.mark.parametrize("field", _update_fields_by_column(nullable=True))
def test_user_update_still_clears_a_nullable_field_with_null(field):
    assert UserUpdate.model_validate({field: None}).model_dump(exclude_unset=True) == {field: None}
