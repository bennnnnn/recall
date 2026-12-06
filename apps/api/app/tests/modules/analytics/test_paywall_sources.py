"""Where the plans page was opened from: the phone's `UpgradeSource` and the server's
allow-list hold the same names, so no source the phone sends is refused (the drawer's
account, 2026-12-05)."""

import re

from app.modules.analytics.service import _ALLOWED_PROPERTIES
from app.tests.architecture.boundary_support import MOBILE_ROOT

_UPGRADE_SHEET = MOBILE_ROOT / "features" / "billing" / "components" / "UpgradeSheet.tsx"


def _phone_sources() -> set[str]:
    source = _UPGRADE_SHEET.read_text(encoding="utf-8")
    found = re.search(r"export type UpgradeSource =(.*?);", source, re.DOTALL)
    assert found, f"no UpgradeSource type in {_UPGRADE_SHEET}"
    return set(re.findall(r'"([a-z_]+)"', found.group(1)))


def test_the_phone_and_the_server_name_the_same_paywall_sources() -> None:
    assert _phone_sources() == set(_ALLOWED_PROPERTIES["paywall_viewed"]["source"])
    assert "drawer" in _phone_sources()
