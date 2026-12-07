"""Print the hash of a password typed at the prompt, for ``REVIEW_LOGIN_PASSWORD_HASH``.

    cd apps/api && uv run python -m app.modules.account.review_password

The password is read with ``getpass`` (not echoed, never in the shell history), asked
twice, and only its hash is printed (``core/password_hash.py``). Stage it on Fly with
``fly secrets set REVIEW_LOGIN_PASSWORD_HASH='<hash>' --stage`` (docs/PRODUCTION.md).
"""

from __future__ import annotations

import getpass
import sys

from app.core.password_hash import hash_password

# The store reviewer types it once; a short one is guessed by anyone who finds the route.
MIN_LENGTH = 12


def main() -> int:
    password = getpass.getpass("Review account password: ")
    if len(password) < MIN_LENGTH:
        print(f"Use at least {MIN_LENGTH} characters.", file=sys.stderr)
        return 1
    if getpass.getpass("Again: ") != password:
        print("The two passwords differ.", file=sys.stderr)
        return 1
    print(hash_password(password))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
