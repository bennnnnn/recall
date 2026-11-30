"""A to-do's sub-tasks: a checklist saved whole with it (migration 0139).

The phone sends the whole list on each save; a line without an id is new and the server
names it, a line that keeps its id keeps it. Ticking a repeating to-do starts the next
occurrence's checklist over.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.db import get_db
from app.core.deps import get_current_user
from app.modules.account.export import _todo_payload
from app.modules.todos import api as todos_router
from app.modules.todos import service as todos_service
from app.modules.todos.crud import TodosError
from app.modules.todos.recurrence import completed_fields
from app.modules.todos.schemas import TODO_SUBTASKS_MAX, TODO_TEXT_MAX_CHARS
from app.repositories import users as users_repo

_KEPT_ID = "6f1c2a8e-3b4d-4e5f-8a9b-0c1d2e3f4a5b"
_OTHER_ID = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
# Far ahead, so ticking it moves to the next week whatever day the suite runs.
_MONDAY = "2030-01-07T15:00:00Z"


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


def _lines(todo: dict[str, Any]) -> list[tuple[str, bool]]:
    return [(line["content"], line["checked"]) for line in todo["subtasks"]]


@pytest.mark.parametrize(
    ("sent", "stored"),
    [
        # Left out: none, as an empty list.
        (None, []),
        ([], []),
        # Text is stripped; a line is unticked unless it says so; the order sent is kept.
        (
            [{"content": "  Eggs "}, {"content": "Milk", "checked": True}],
            [("Eggs", False), ("Milk", True)],
        ),
    ],
)
async def test_create_stores_its_checklist(db_session, sent, stored):
    user = await _user(db_session)
    body: dict[str, Any] = {"content": "Groceries"}
    if sent is not None:
        body["subtasks"] = sent
    async with _client(db_session, user) as client:
        made = await client.post("/todos", json=body)
        page = await client.get("/todos/page")
    assert made.status_code == 201
    assert _lines(made.json()) == stored
    # The list reads it back the same, ids included.
    assert page.json()["items"][0]["subtasks"] == made.json()["subtasks"]


@pytest.mark.parametrize(
    ("sent_id", "kept"),
    [(_KEPT_ID, True), (None, False)],
)
async def test_a_line_keeps_its_id_or_is_given_one(db_session, sent_id, kept):
    user = await _user(db_session)
    line: dict[str, Any] = {"content": "Eggs"}
    if sent_id is not None:
        line["id"] = sent_id
    async with _client(db_session, user) as client:
        made = await client.post("/todos", json={"content": "Groceries", "subtasks": [line]})
    stored_id = made.json()["subtasks"][0]["id"]
    assert UUID(stored_id).version == 4
    assert (stored_id == sent_id) is kept


@pytest.mark.parametrize(
    ("patch", "expected"),
    [
        # Left out, or null: the checklist stays as it was.
        ({"content": "Weekly shop"}, [("Eggs", False), ("Milk", True)]),
        ({"subtasks": None}, [("Eggs", False), ("Milk", True)]),
        # A list replaces the whole checklist: reordered, ticked, one dropped, one added.
        (
            {
                "subtasks": [
                    {"id": _OTHER_ID, "content": "Milk", "checked": False},
                    {"id": _KEPT_ID, "content": "Eggs", "checked": True},
                    {"content": "Bread"},
                ]
            },
            [("Milk", False), ("Eggs", True), ("Bread", False)],
        ),
        ({"subtasks": [{"id": _KEPT_ID, "content": "Eggs"}]}, [("Eggs", False)]),
        # An empty list clears it.
        ({"subtasks": []}, []),
    ],
)
async def test_update_replaces_or_keeps_the_checklist(db_session, patch, expected):
    user = await _user(db_session)
    first = [
        {"id": _KEPT_ID, "content": "Eggs"},
        {"id": _OTHER_ID, "content": "Milk", "checked": True},
    ]
    async with _client(db_session, user) as client:
        made = await client.post("/todos", json={"content": "Groceries", "subtasks": first})
        edited = await client.patch(f"/todos/{made.json()['id']}", json=patch)
    assert edited.status_code == 200
    assert _lines(edited.json()) == expected
    ids = {line["content"]: line["id"] for line in edited.json()["subtasks"]}
    # Every line that kept its id still has it.
    assert ids.get("Eggs", _KEPT_ID) == _KEPT_ID
    assert ids.get("Milk", _OTHER_ID) == _OTHER_ID


def _many(count: int) -> list[dict[str, Any]]:
    return [{"content": f"Step {index}"} for index in range(count)]


@pytest.mark.parametrize(
    ("subtasks", "status"),
    [
        (_many(TODO_SUBTASKS_MAX), None),
        (_many(TODO_SUBTASKS_MAX + 1), 422),
        ([{"content": ""}], 422),
        ([{"content": "   "}], 422),
        ([{"content": "x" * (TODO_TEXT_MAX_CHARS + 1)}], 422),
        ([{"content": "nul\x00"}], 422),
        ([{"id": _KEPT_ID, "content": "Eggs"}, {"id": _KEPT_ID, "content": "Milk"}], 422),
        ([{"id": "not-a-uuid", "content": "Eggs"}], 422),
        # Two new lines (no id) are not duplicates.
        ([{"content": "Eggs"}, {"content": "Eggs"}], None),
    ],
)
@pytest.mark.parametrize("method", ["create", "update"])
async def test_a_checklist_is_held_to_its_limits(db_session, subtasks, status, method):
    user = await _user(db_session)
    async with _client(db_session, user) as client:
        if method == "create":
            answer = await client.post("/todos", json={"content": "Plan", "subtasks": subtasks})
            ok = 201
        else:
            made = await client.post("/todos", json={"content": "Plan"})
            answer = await client.patch(f"/todos/{made.json()['id']}", json={"subtasks": subtasks})
            ok = 200
    assert answer.status_code == (status or ok)
    if status is None:
        assert len(answer.json()["subtasks"]) == len(subtasks)


@pytest.mark.parametrize(
    ("rule", "checked", "lines"),
    [
        # A repeat stays open at its next occurrence, its checklist started over.
        ("weekly", False, [("Warm up", False), ("Run", False)]),
        # A one-off is done, its checklist kept as it was.
        (None, True, [("Warm up", True), ("Run", False)]),
    ],
)
async def test_ticking_a_repeat_unticks_its_checklist(db_session, rule, checked, lines):
    user = await _user(db_session)
    body: dict[str, Any] = {
        "content": "Gym",
        "due_at": _MONDAY,
        "subtasks": [{"content": "Warm up", "checked": True}, {"content": "Run"}],
    }
    if rule is not None:
        body["recurrence_rule"] = rule
    async with _client(db_session, user) as client:
        made = await client.post("/todos", json=body)
        ticked = await client.patch(f"/todos/{made.json()['id']}", json={"checked": True})
    assert ticked.status_code == 200
    assert ticked.json()["checked"] is checked
    assert _lines(ticked.json()) == lines
    # The same lines, ids and all.
    ids = [line["id"] for line in ticked.json()["subtasks"]]
    assert ids == [line["id"] for line in made.json()["subtasks"]]
    if rule is not None:
        due = datetime.fromisoformat(ticked.json()["due_at"])
        assert due == datetime(2030, 1, 14, 15, tzinfo=UTC)


_MON = datetime(2030, 1, 7, 15, tzinfo=UTC)
_ROW = [{"id": _KEPT_ID, "content": "Warm up", "checked": True}]
_SENT = [{"id": _OTHER_ID, "content": "Stretch", "checked": True}]


@pytest.mark.parametrize(
    ("fields", "rule", "subtasks", "written"),
    [
        # The row's checklist starts over at the next occurrence.
        ({"checked": True}, "weekly", _ROW, [{**_ROW[0], "checked": False}]),
        # A checklist sent with the tick is the one that starts over.
        ({"checked": True, "subtasks": _SENT}, "daily", _ROW, [{**_SENT[0], "checked": False}]),
        # No checklist: none is written.
        ({"checked": True}, "weekly", [], None),
        ({"checked": True}, "weekly", None, None),
        # A one-off tick, or a write that ticks nothing, leaves it alone.
        ({"checked": True}, None, _ROW, None),
        ({"content": "Gym"}, "weekly", _ROW, None),
    ],
)
def test_completed_fields_resets_a_repeats_checklist(fields, rule, subtasks, written):
    changed = completed_fields(
        fields, due_at=_MON, rule=rule, timezone="UTC", now=_MON, subtasks=subtasks
    )
    if written is None:
        assert changed.get("subtasks") == fields.get("subtasks")
    else:
        assert changed["subtasks"] == written
        assert changed["due_at"] > _MON


async def test_a_retried_create_returns_the_same_checklist(db_session):
    user = await _user(db_session)
    body = {
        "content": "Groceries",
        "client_id": str(uuid4()),
        "subtasks": [{"content": "Eggs"}, {"content": "Milk"}],
    }
    async with _client(db_session, user) as client:
        first = await client.post("/todos", json=body)
        again = await client.post("/todos", json=body)
    assert again.status_code == 201
    assert again.json()["id"] == first.json()["id"]
    # The same lines under the same ids, not a second set named afresh.
    assert again.json()["subtasks"] == first.json()["subtasks"]


@pytest.mark.parametrize(
    "patch",
    [{"subtasks": [{"content": "Hijacked"}]}, {"subtasks": []}],
)
async def test_another_accounts_checklist_is_untouched(db_session, patch):
    owner = await _user(db_session)
    stranger = await _user(db_session)
    async with _client(db_session, owner) as client:
        made = await client.post(
            "/todos", json={"content": "Groceries", "subtasks": [{"content": "Eggs"}]}
        )
    async with _client(db_session, stranger) as client:
        with pytest.raises(TodosError) as refused:
            await client.patch(f"/todos/{made.json()['id']}", json=patch)
    assert refused.value.status_code == 404
    async with _client(db_session, owner) as client:
        page = await client.get("/todos/page")
    assert page.json()["items"][0]["subtasks"] == made.json()["subtasks"]


@pytest.mark.parametrize(
    "subtasks",
    [[], [{"content": "Eggs", "checked": True}, {"content": "Milk"}]],
)
async def test_the_export_carries_each_checklist(db_session, subtasks):
    user = await _user(db_session)
    async with _client(db_session, user) as client:
        made = await client.post("/todos", json={"content": "Groceries", "subtasks": subtasks})
    rows = await todos_service.todos_for_export(db_session, user.id, after_id=None, limit=10)
    exported = _todo_payload(rows[0])
    assert exported["subtasks"] == made.json()["subtasks"]
    assert [line["checked"] for line in exported["subtasks"]] == [
        line.get("checked", False) for line in subtasks
    ]


async def test_an_edit_of_the_checklist_moves_no_reminder(db_session):
    """A checklist edit is no due change: its reminder is not sent again."""
    user = await _user(db_session)
    due = (datetime.now(UTC) + timedelta(days=3)).replace(microsecond=0).isoformat()
    async with _client(db_session, user) as client:
        made = await client.post("/todos", json={"content": "Call mom", "due_at": due})
        edited = await client.patch(
            f"/todos/{made.json()['id']}", json={"subtasks": [{"content": "Ask about Sunday"}]}
        )
    assert edited.json()["notify_at"] == made.json()["notify_at"]
    assert edited.json()["due_at"] == made.json()["due_at"]
