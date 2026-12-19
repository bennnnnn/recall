"""Delete again the accounts deleted since a restored backup was taken.

    python -m app.modules.account.replay_deletions 2026-12-12T04:00:00Z [--apply]

Run against the restored database (``DATABASE_URL``) and production's Redis, with the time
the backup was taken (docs/ROLLBACK.md). Without ``--apply`` it lists what it would delete.
Each account still present goes through the app's own delete, so its rows, sessions,
files and Redis keys go exactly as they did the first time.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.redis import get_redis_client
from app.modules.account.deletion_ledger import deleted_since
from app.modules.account.lifecycle import delete_account
from app.repositories import users as users_repo


async def replay(since: datetime, *, apply: bool) -> tuple[int, int]:
    """(accounts the restore brought back, accounts recorded since *since*)."""
    settings = get_settings()
    redis = get_redis_client()
    recorded = await deleted_since(redis, since.timestamp())
    back = 0
    for user_id in recorded:
        async with SessionLocal() as session:
            user = await users_repo.get_by_id(session, user_id)
            if user is None:
                continue
            back += 1
            print(f"{'deleting' if apply else 'would delete'} {user_id}")
            if apply:
                await delete_account(session, redis, settings, user)
    return back, len(recorded)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("since", type=datetime.fromisoformat, help="when the backup was taken")
    parser.add_argument("--apply", action="store_true", help="delete them (default: list only)")
    args = parser.parse_args(argv)
    if args.since.tzinfo is None:
        parser.error("give the time with its zone, e.g. 2026-12-12T04:00:00Z")
    back, recorded = asyncio.run(replay(args.since, apply=args.apply))
    print(f"{recorded} deleted since then; {back} were back after the restore")
    return 0


if __name__ == "__main__":
    sys.exit(main())
