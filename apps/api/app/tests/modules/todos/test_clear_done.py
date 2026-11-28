"""To-do's "Clear all done to-dos": DELETE /todos/done takes every done to-do and no other."""

from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.db import get_db
from app.core.deps import get_current_user
from app.modules.todos import api as todos_router
from app.repositories import users as users_repo


async def _user(session):
    return await users_repo.create(
        session,
        email=f"{uuid4()}@example.com",
        name="Test User",
        avatar_url=None,
        google_sub=str(uuid4()),
    )


def _client(session, user) -> AsyncClient:
    app = FastAPI()
    app.include_router(todos_router.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: session
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _contents(client: AsyncClient) -> set[str]:
    page = await client.get("/todos/page", params={"limit": 100})
    return {row["content"] for row in page.json()["items"]}


async def test_clear_done_deletes_every_done_todo_and_keeps_the_open_ones(db_session):
    user = await _user(db_session)
    async with _client(db_session, user) as client:
        for content, done in [("Milk", True), ("Rent", True), ("Gym", False), ("Call Sam", False)]:
            made = await client.post("/todos", json={"content": content})
            if done:
                await client.patch(f"/todos/{made.json()['id']}", json={"checked": True})
        cleared = await client.delete("/todos/done")
        assert cleared.status_code == 200
        assert cleared.json() == {"deleted": 2}
        assert await _contents(client) == {"Gym", "Call Sam"}


async def test_clear_done_with_nothing_done_deletes_nothing(db_session):
    user = await _user(db_session)
    async with _client(db_session, user) as client:
        await client.post("/todos", json={"content": "Gym"})
        cleared = await client.delete("/todos/done")
        assert cleared.json() == {"deleted": 0}
        assert await _contents(client) == {"Gym"}


async def test_clear_done_leaves_another_users_done_todos(db_session):
    mine, theirs = await _user(db_session), await _user(db_session)
    async with _client(db_session, theirs) as their_client:
        made = await their_client.post("/todos", json={"content": "Their milk"})
        await their_client.patch(f"/todos/{made.json()['id']}", json={"checked": True})
    async with _client(db_session, mine) as client:
        assert (await client.delete("/todos/done")).json() == {"deleted": 0}
    async with _client(db_session, theirs) as their_client:
        assert await _contents(their_client) == {"Their milk"}


async def test_done_is_no_todo_id(db_session):
    """The route sits before "/{todo_id}": "done" is never read as an id."""
    user = await _user(db_session)
    async with _client(db_session, user) as client:
        assert (await client.delete("/todos/done")).status_code == 200
