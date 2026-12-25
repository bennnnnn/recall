"""PostgreSQL: deleting and capping facts end to end (M1, M8, M11, M13)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.orm import Chat, Memory, Message, MessageChunk
from app.modules.memory import repository as memories_repo
from app.modules.memory.writes_repository import MemoryFactWrite, apply_fact_ops
from app.repositories import users as users_repo

_LISBON = [1.0] + [0.0] * 1535
_NAIROBI = [0.0, 1.0] + [0.0] * 1534
_OTHER = [0.0, 0.0, 1.0] + [0.0] * 1533
_FAR = [0.0, 0.0, 0.0, 1.0] + [0.0] * 1532


async def _user(session):
    return await users_repo.create(
        session,
        email=f"{uuid4()}@example.com",
        name="Test User",
        avatar_url=None,
        google_sub=str(uuid4()),
    )


async def _chunk(session, user_id, text: str, vector: list[float], *, role: str = "user"):
    chat = Chat(user_id=user_id, title="t")
    session.add(chat)
    await session.flush()
    message = Message(chat_id=chat.id, user_id=user_id, role=role, content=text)
    session.add(message)
    await session.flush()
    chunk = MessageChunk(
        user_id=user_id,
        message_id=message.id,
        chat_id=chat.id,
        role=role,
        chunk_index=0,
        text=f"User: {text}",
        embedding=vector,
    )
    session.add(chunk)
    await session.flush()
    return chunk


async def _chunk_texts(session, user_id) -> list[str]:
    rows = await session.execute(select(MessageChunk.text).where(MessageChunk.user_id == user_id))
    return sorted(row[0] for row in rows)


async def _facts(session, user_id) -> list[tuple[str, str]]:
    rows = await session.execute(select(Memory).where(Memory.user_id == user_id))
    return sorted((memory.text, memory.status) for memory in rows.scalars())


def _write(op: str, text: str = "", *, match: str | None = None, importance: float = 0.5):
    return MemoryFactWrite(
        op=op, type="profile", text=text, confidence=0.9, match_text=match, importance=importance
    )


@pytest.mark.asyncio
async def test_deleting_a_fact_deletes_its_history_and_the_snippets_repeating_it(db_session):
    """M13: "I live in Nairobi" → "moved to Lisbon" → delete Lisbon → no Nairobi anywhere."""
    user = await _user(db_session)
    await apply_fact_ops(
        db_session, user.id, [_write("add", "User lives in Nairobi")], None, active_cap=150
    )
    await apply_fact_ops(
        db_session,
        user.id,
        [_write("supersede", "User lives in Lisbon", match="User lives in Nairobi")],
        None,
        active_cap=150,
    )
    lisbon = (
        await db_session.execute(
            select(Memory).where(Memory.user_id == user.id, Memory.status == "active")
        )
    ).scalar_one()
    lisbon.embedding = _LISBON
    await _chunk(db_session, user.id, "I just moved to Lisbon, love it", _LISBON)
    await _chunk(db_session, user.id, "I live in Nairobi near Westlands", _NAIROBI)
    await _chunk(db_session, user.id, "what's a good pasta recipe", _OTHER)
    await db_session.flush()

    assert await memories_repo.delete_by_id(db_session, user.id, lisbon.id, commit=False)

    assert await _facts(db_session, user.id) == []
    # The Lisbon line by its vector; the Nairobi line by name from the old version.
    assert await _chunk_texts(db_session, user.id) == ["User: what's a good pasta recipe"]


@pytest.mark.asyncio
async def test_deleting_a_fact_deletes_the_replies_that_name_it_too(db_session):
    """ "Here's everything I have on you: … Job: Sip & Grind in Pilsen" is far from the fact's
    vector, and brought a deleted job back as "I can also see from your earlier chats" (live
    chat round 2, jordan#152): a line of either role that names all of it goes."""
    user = await _user(db_session)
    await apply_fact_ops(
        db_session,
        user.id,
        [_write("add", "User works at Sip & Grind in Pilsen on weekends")],
        None,
        active_cap=150,
    )
    job = (await db_session.execute(select(Memory).where(Memory.user_id == user.id))).scalar_one()
    job.embedding = _LISBON
    listing = "Here's everything I have on you: school UIC. Job: weekends at Sip & Grind in Pilsen"
    await _chunk(db_session, user.id, listing, _FAR, role="assistant")
    await _chunk(db_session, user.id, "Sip & Grind has good matcha", _FAR, role="assistant")
    await db_session.flush()

    assert await memories_repo.delete_by_id(db_session, user.id, job.id, commit=False)

    # The listing names Sip, Grind and Pilsen; the matcha line names only two of them.
    assert await _chunk_texts(db_session, user.id) == ["User: Sip & Grind has good matcha"]


@pytest.mark.asyncio
async def test_a_reply_goes_only_by_two_whole_names(db_session):
    """One short name ("React") would take every reply saying "reaction", and a part of a
    word is no name: a reply goes only when it names two or more, each whole (review of
    #2876)."""
    user = await _user(db_session)
    await apply_fact_ops(
        db_session,
        user.id,
        [
            _write("add", "User uses React for frontend work"),
            _write("add", "User works at Sip & Grind in Pilsen on weekends"),
        ],
        None,
        active_cap=150,
    )
    facts = (await db_session.execute(select(Memory).where(Memory.user_id == user.id))).scalars()
    for fact in facts:
        fact.embedding = _LISBON
    kept = ["Balance the reaction first", "Grinding coffee in Pilsen is a Sipsmith thing"]
    for text in kept:
        await _chunk(db_session, user.id, text, _FAR, role="assistant")
    await db_session.flush()

    for fact in (
        await db_session.execute(select(Memory).where(Memory.user_id == user.id))
    ).scalars():
        assert await memories_repo.delete_by_id(db_session, user.id, fact.id, commit=False)

    assert sorted(await _chunk_texts(db_session, user.id)) == sorted(f"User: {t}" for t in kept)


@pytest.mark.asyncio
async def test_clearing_all_memory_empties_past_chat_recall(db_session):
    user = await _user(db_session)
    await apply_fact_ops(
        db_session, user.id, [_write("add", "User lives in Nairobi")], None, active_cap=150
    )
    await _chunk(db_session, user.id, "what's a good pasta recipe", _OTHER)
    assert await _facts(db_session, user.id) != []
    assert await _chunk_texts(db_session, user.id) != []

    await memories_repo.delete_all_for_user(db_session, user.id, commit=False)

    assert await _facts(db_session, user.id) == []
    assert await _chunk_texts(db_session, user.id) == []


@pytest.mark.asyncio
async def test_a_forget_deletes_a_fact_recheck_muted(db_session):
    """A muted fact is on no Memory page (owner, 2026-12-05), but a forget still reaches it:
    deleted with the past-chat snippets that repeat it, and gone from every list."""
    user = await _user(db_session)
    await apply_fact_ops(
        db_session, user.id, [_write("add", "User works at Uber")], None, active_cap=150
    )
    fact = (await db_session.execute(select(Memory).where(Memory.user_id == user.id))).scalar_one()
    fact.status = "muted"
    fact.embedding = _OTHER
    await _chunk(db_session, user.id, "my Uber shift ran late again", _OTHER)

    applied: list[str] = []
    await apply_fact_ops(
        db_session,
        user.id,
        [_write("delete", match="User works at Uber")],
        None,
        active_cap=150,
        applied=applied,
        forgotten_at=datetime.now(UTC),
    )

    assert applied == ["delete"]
    assert await _facts(db_session, user.id) == []
    assert await _chunk_texts(db_session, user.id) == []
    assert await memories_repo.list_for_user(db_session, user.id) == []


@pytest.mark.parametrize(("purge_history", "left"), [(False, 2), (True, 1)])
@pytest.mark.asyncio
async def test_a_removal_purges_chat_snippets_only_when_the_user_asked(
    db_session, purge_history, left
):
    """The memory model's own delete keeps chat history; the user's purges it."""
    user = await _user(db_session)
    text = "User is solving x^2 - 5x + 6 = 0"
    await apply_fact_ops(db_session, user.id, [_write("add", text)], None, active_cap=150)
    fact = (await db_session.execute(select(Memory).where(Memory.user_id == user.id))).scalar_one()
    fact.embedding = _LISBON
    await _chunk(db_session, user.id, "factor x^2 - 7x + 12 for me", _LISBON)
    await _chunk(db_session, user.id, "what's a good pasta recipe", _OTHER)
    await db_session.flush()

    await apply_fact_ops(
        db_session,
        user.id,
        [_write("delete", match=text)],
        None,
        active_cap=150,
        forgotten_at=datetime.now(UTC) if purge_history else None,
    )

    assert len(await _chunk_texts(db_session, user.id)) == left


@pytest.mark.asyncio
async def test_a_stale_fact_dropped_in_a_users_pass_keeps_chat_snippets(db_session):
    """A pass the user edited also drops stale facts in passing; those keep chat history."""
    user = await _user(db_session)
    text = "User is solving x^2 - 5x + 6 = 0"
    await apply_fact_ops(db_session, user.id, [_write("add", text)], None, active_cap=150)
    fact = (await db_session.execute(select(Memory).where(Memory.user_id == user.id))).scalar_one()
    fact.embedding = _LISBON
    await _chunk(db_session, user.id, "factor x^2 - 7x + 12 for me", _LISBON)
    await db_session.flush()

    stale = MemoryFactWrite(
        op="delete", type="fact", text="", confidence=1.0, match_text=text, stale=True
    )
    await apply_fact_ops(
        db_session, user.id, [stale], None, active_cap=150, forgotten_at=datetime.now(UTC)
    )

    assert await _facts(db_session, user.id) == []
    assert await _chunk_texts(db_session, user.id) == ["User: factor x^2 - 7x + 12 for me"]


@pytest.mark.asyncio
async def test_a_short_add_never_overwrites_a_richer_fact(db_session):
    """M1: an add matches by exact text only."""
    user = await _user(db_session)
    rich = "User uses React Native and FastAPI for Recall"
    await apply_fact_ops(db_session, user.id, [_write("add", rich)], None, active_cap=150)
    await apply_fact_ops(
        db_session, user.id, [_write("add", "User uses React Native")], None, active_cap=150
    )

    assert await _facts(db_session, user.id) == [
        ("User uses React Native", "active"),
        (rich, "active"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("importance", [0.5, 1.0])
async def test_at_the_cap_nothing_new_is_saved_and_nothing_saved_goes(db_session, importance):
    """At the cap a new fact, learned or asked for, is refused and noted; no saved fact is
    pushed out to make room (pre-launch review: the cap deleted hand edits silently)."""
    from app.modules.memory.ops import MEMORY_FULL

    user = await _user(db_session)
    writes = [
        MemoryFactWrite(op="add", type="focus", text=f"User is busy with task {n}", confidence=0.9)
        for n in range(4)
    ]
    await apply_fact_ops(db_session, user.id, writes, None, active_cap=4)
    newest = MemoryFactWrite(
        op="add", type="focus", text="User is vegetarian", confidence=0.9, importance=importance
    )
    applied: list[str] = []

    await apply_fact_ops(db_session, user.id, [newest], None, active_cap=4, applied=applied)

    assert applied == [MEMORY_FULL]
    facts = await _facts(db_session, user.id)
    assert ("User is vegetarian", "active") not in facts
    assert facts == sorted((f"User is busy with task {n}", "active") for n in range(4))


@pytest.mark.asyncio
async def test_at_the_cap_a_slots_new_answer_still_replaces_the_old(db_session):
    """A new home replaces the old one: memory does not grow, so the cap allows it."""
    user = await _user(db_session)
    home = MemoryFactWrite(
        op="add", type="profile", text="User lives in Denver", confidence=0.9, slot="home"
    )
    fillers = [
        MemoryFactWrite(op="add", type="focus", text=f"User is busy with task {n}", confidence=0.9)
        for n in range(2)
    ]
    await apply_fact_ops(db_session, user.id, [home, *fillers], None, active_cap=3)
    moved = MemoryFactWrite(
        op="add", type="profile", text="User lives in Lyon", confidence=0.9, slot="home"
    )

    await apply_fact_ops(db_session, user.id, [moved], None, active_cap=3)

    facts = dict(await _facts(db_session, user.id))
    assert facts["User lives in Lyon"] == "active"
    assert facts["User lives in Denver"] == "superseded"


@pytest.mark.asyncio
async def test_a_removal_names_its_fact_exactly_never_by_part(db_session):
    """ "User uses React" names no other fact: a delete of it never takes "User
    builds Recall with React Native" (a match inside the text did)."""
    user = await _user(db_session)
    rich = "User builds Recall with React Native and FastAPI"
    await apply_fact_ops(db_session, user.id, [_write("add", rich)], None, active_cap=150)

    applied: list[str] = []
    await apply_fact_ops(
        db_session,
        user.id,
        [
            _write("delete", match="User uses React"),
            _write("delete", match="Recall with React Native"),
        ],
        None,
        active_cap=150,
        applied=applied,
    )

    assert applied == []
    assert await _facts(db_session, user.id) == [(rich, "active")]


@pytest.mark.asyncio
async def test_deleting_a_fact_drops_the_snippets_of_its_line_and_its_words(db_session):
    """H5: the fact's own message and every user line that says its quote go, however far
    their vectors are from the fact; an unrelated chat stays."""
    user = await _user(db_session)
    source = await _chunk(
        db_session, user.id, "any snack ideas? I'm allergic to peanuts btw", _OTHER
    )
    again = await _chunk(
        db_session, user.id, "planning a party, and I'm allergic to peanuts so", _NAIROBI
    )
    unrelated = await _chunk(db_session, user.id, "what's a good pasta recipe", _LISBON)
    write = MemoryFactWrite(
        op="add",
        type="fact",
        text="User is allergic to peanuts",
        confidence=0.9,
        source_message_id=source.message_id,
        source_quote="I'm allergic to peanuts",
    )
    await apply_fact_ops(db_session, user.id, [write], None, active_cap=150)
    fact = (await db_session.execute(select(Memory).where(Memory.user_id == user.id))).scalar_one()
    assert fact.source_quote == "I'm allergic to peanuts"
    # Far from every line: the similarity purge alone dropped none of them.
    fact.embedding = _FAR
    await db_session.flush()
    assert again.text != unrelated.text

    assert await memories_repo.delete_by_id(db_session, user.id, fact.id, commit=False)

    assert await _chunk_texts(db_session, user.id) == [unrelated.text]


@pytest.mark.asyncio
async def test_a_short_quote_drops_only_its_own_line(db_session):
    """ "34" says too little to look for elsewhere: only the line it came from goes."""
    user = await _user(db_session)
    source = await _chunk(db_session, user.id, "34 years old, why", _OTHER)
    await _chunk(db_session, user.id, "page 34 of the reader is hard", _NAIROBI)
    write = MemoryFactWrite(
        op="add",
        type="profile",
        text="User is 34 years old",
        confidence=0.9,
        source_message_id=source.message_id,
        source_quote="34",
    )
    await apply_fact_ops(db_session, user.id, [write], None, active_cap=150)
    fact = (await db_session.execute(select(Memory).where(Memory.user_id == user.id))).scalar_one()

    assert await memories_repo.delete_by_id(db_session, user.id, fact.id, commit=False)

    assert await _chunk_texts(db_session, user.id) == ["User: page 34 of the reader is hard"]


@pytest.mark.asyncio
async def test_the_reply_to_the_deleted_line_goes_with_it(db_session):
    """It names nothing, so neither the fact's words nor its vector find it."""
    said, fact = "I have asthma, can I run?", "User has asthma"
    user = await _user(db_session)
    chat = Chat(user_id=user.id, title="t")
    db_session.add(chat)
    await db_session.flush()
    lines = []
    turns = [
        ("user", "hello"),
        ("assistant", "Hi, what's up?"),
        ("user", said),
        ("assistant", "Start slowly, and keep it handy."),
        ("user", "thanks, and pasta?"),
        ("assistant", "Try carbonara."),
    ]
    for minute, (role, text) in enumerate(turns):
        at = datetime(2026, 11, 1, 9, minute, tzinfo=UTC)
        row = Message(chat_id=chat.id, user_id=user.id, role=role, content=text, created_at=at)
        db_session.add(row)
        await db_session.flush()
        lines.append(row)
        db_session.add(
            MessageChunk(
                user_id=user.id, message_id=row.id, chat_id=chat.id, role=role,
                chunk_index=0, text=text, embedding=_OTHER,
            )
        )  # fmt: skip
    write = MemoryFactWrite(
        op="add", type="fact", text=fact, confidence=0.9,
        source_message_id=lines[2].id, source_quote=said.split(",")[0],
    )  # fmt: skip
    await apply_fact_ops(db_session, user.id, [write], None, active_cap=150)
    saved = (await db_session.execute(select(Memory).where(Memory.user_id == user.id))).scalar_one()
    saved.embedding = _FAR
    await db_session.flush()

    assert await memories_repo.delete_by_id(db_session, user.id, saved.id, commit=False)

    gone = {lines[2].content, lines[3].content}
    kept = [text for _role, text in turns if text not in gone]
    assert await _chunk_texts(db_session, user.id) == sorted(kept)
