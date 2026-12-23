"""An app version's release numbers: "1.4.0+42" is (1, 4, 0).

Pure (no framework), so the settings that name the oldest release the API serves
(``MIN_APP_VERSION``) can read it as every solver imports them, and the gate that holds a
build to it (``core/app_version_gate.py``) reads the build the same way.
"""

from __future__ import annotations

import re

# "1.4.0", "1.4" or "1": a release's numbers, read from the front of the version (a
# "-beta.2" after them is the same release).
_RELEASE_RE = re.compile(r"^(\d{1,6})(?:\.(\d{1,6}))?(?:\.(\d{1,6}))?(?![\d.])")


# A release written alone, as a setting names one: "1.4.0", "1.4" or "1", nothing after it.
_PLAIN_RELEASE_RE = re.compile(r"\d{1,6}(?:\.\d{1,6}){0,2}")


def is_plain_release(value: str) -> bool:
    """Whether ``value`` is a release and nothing else: "1,4,0" (read from its front as 1)
    and "1.4.0-beta" are not."""
    return _PLAIN_RELEASE_RE.fullmatch(value) is not None


def release_numbers(version: str) -> tuple[int, int, int] | None:
    """A version's release as (major, minor, patch), its build ("+42") left off; None when
    it does not start with one. "1.4" is (1, 4, 0)."""
    found = _RELEASE_RE.match(version.split("+", 1)[0])
    if found is None:
        return None
    major, minor, patch = (int(part) if part else 0 for part in found.groups())
    return major, minor, patch
