"""The API's defaults name the app the phone ships as (``docs/fixtures/app_identity.json``).

Sign in with Apple checks a token's audience against ``apple_client_id``, and the app-link
files name ``ios_bundle_id`` and ``android_package``: a default left on an old identifier
refuses every Apple sign-in and opens no shared link in the app.
"""

import json
from pathlib import Path

from app.core.config import Settings
from app.modules.chat.prompt_constants import ASSISTANT_NAME

FIXTURE = Path(__file__).resolve().parents[5] / "docs" / "fixtures" / "app_identity.json"


def test_the_api_defaults_name_the_app_the_phone_ships_as() -> None:
    identity = json.loads(FIXTURE.read_text(encoding="utf-8"))
    # The defaults themselves: a developer's .env may set any of them.
    defaults = {name: field.default for name, field in Settings.model_fields.items()}
    assert defaults["apple_client_id"] == identity["bundle_id"]
    assert defaults["ios_bundle_id"] == identity["bundle_id"]
    assert defaults["android_package"] == identity["bundle_id"]
    assert ASSISTANT_NAME == identity["name"]
