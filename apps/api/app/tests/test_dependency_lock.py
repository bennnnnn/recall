"""The lock file ships released packages only.

A pre-release is never asked for: it arrives when a bound leaves the resolver no release
that fits, as when allowing mpmath 1.4 swapped SymPy 1.14.0 for 1.14.0rc1, because only
the candidate accepted that mpmath. Every maths, physics and chemistry answer runs on
SymPy, so such a swap must fail here, not ship.
"""

import tomllib
from pathlib import Path

from packaging.version import Version

_LOCK = Path(__file__).resolve().parents[2] / "uv.lock"


def _locked_packages() -> list[tuple[str, str]]:
    """Every locked (name, version): a name the resolver forked by platform appears once per fork."""
    packages = tomllib.loads(_LOCK.read_text(encoding="utf-8"))["package"]
    return [(package["name"], package["version"]) for package in packages if "version" in package]


def test_lock_holds_no_pre_release() -> None:
    pre_releases = [
        (name, version) for name, version in _locked_packages() if Version(version).is_prerelease
    ]
    assert pre_releases == []


def test_lock_is_read() -> None:
    """A lock this test cannot find or parse would pass the check above with nothing in it."""
    assert "sympy" in {name for name, _ in _locked_packages()}
