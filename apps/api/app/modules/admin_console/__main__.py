"""``python -m app.modules.admin_console``: serve the local admin (``./scripts/dev.sh admin``)."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from app.modules.admin_console.app import build_app
from app.modules.admin_console.config import (
    DEFAULT_PORT,
    LOOPBACK_HOST,
    AdminConsoleSettings,
    NotLoopbackError,
    require_loopback,
)
from app.modules.admin_console.database import open_sources


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Raylem's local admin (this Mac only).")
    parser.add_argument("--host", default=LOOPBACK_HOST, help="only 127.0.0.1 is accepted")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    try:
        host = require_loopback(args.host)
    except NotLoopbackError as exc:
        print(exc, file=sys.stderr)
        return 2
    settings = AdminConsoleSettings()
    try:
        sources = open_sources(settings)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    app = build_app(sources)
    writes = "on" if settings.write_database_url else "off (no ADMIN_WRITE_DATABASE_URL)"
    print(f"Raylem admin: http://{host}:{args.port}  (link delete {writes})")
    # No access log: a lookup's URL carries an email.
    uvicorn.run(app, host=host, port=args.port, access_log=False, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
