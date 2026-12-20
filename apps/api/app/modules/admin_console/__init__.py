"""The owner's local admin: a read-only dashboard on the owner's Mac, never in the app.

``./scripts/dev.sh admin`` serves it at ``http://127.0.0.1:8077`` and nowhere else
(``config.require_loopback``). It reads the database through ``ADMIN_DATABASE_URL``, meant
for a read-only role (docs/PRODUCTION.md, "Local admin"), in read-only transactions
(``database.read_session_of``); its one write, deleting a shared link someone reported, needs
``ADMIN_WRITE_DATABASE_URL`` and goes through sharing's own delete (``links``). It shows
counts, plans, costs and ids, and of what users wrote only a shared link's title.
"""
