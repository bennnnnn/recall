"""The engagement pushes over real rows: who gets which push, what it says and opens, and
what a delivered one leaves on the user's row (``notifications.engagement``)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.models.orm import Chat, Message, PushToken, User
from app.modules.conversation import history as conversation_history
from app.modules.memory.models import Memory
from app.modules.notifications import engagement
from app.modules.notifications.engagement_copy import engagement_text
from app.modules.notifications.engagement_state import (
    defer_unseen_replies,
    follow_up_entry,
    forget_unseen_replies,
    note_chat_read,
    note_unseen_reply,
)
from app.repositories import users as users_repo

# 16:00 UTC, far from rows another test may leave: the nudge scan reads every user.
NOW = datetime(2033, 6, 1, 16, 0, tzinfo=UTC)
# Quiet hours around NOW: 15:00 to 21:00 UTC. They end past a nudge's hours (10:00 to
# 20:00): an answer held through them goes at their end, not at the next nudge hour.
QUIET = {
    "quiet_hours_enabled": True,
    "quiet_hours_start_minute": 15 * 60,
    "quiet_hours_end_minute": 21 * 60,
}


async def _user(session, **columns: object) -> User:
    user = await users_repo.create(
        session,
        email=f"{uuid4()}@example.com",
        name="Nudged",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    user.timezone = "UTC"
    user.quiet_hours_enabled = False
    for name, value in columns.items():
        setattr(user, name, value)
    session.add(
        PushToken(user_id=user.id, expo_push_token=f"ExponentPushToken[{uuid4()}]", platform="ios")
    )
    await session.flush()
    return user


async def _chat(session, user: User, title: str | None, *, idle: timedelta) -> tuple[Chat, Message]:
    """A chat whose last turn (its reply) was ``idle`` before NOW."""
    at = NOW - idle
    chat = Chat(user_id=user.id, title=title)
    session.add(chat)
    await session.flush()
    asked = at - timedelta(seconds=5)
    session.add(
        Message(
            chat_id=chat.id,
            user_id=user.id,
            role="user",
            content="Is there a night train to Porto?",
            created_at=asked,
        )
    )
    reply = Message(
        chat_id=chat.id,
        user_id=user.id,
        role="assistant",
        content="## Lisbon\n\n**Yes**, the night train to Porto runs daily.",
        created_at=at,
    )
    session.add(reply)
    chat.updated_at = at
    await session.flush()
    return chat, reply


def _learning(session, user: User, chat: Chat, lesson: int) -> None:
    session.add(
        Memory(
            user_id=user.id,
            type="focus",
            topic="goals",
            text=f'Learning Python: reached Lesson {lesson}, Loops (chat "Py"). Covered: Loops',
            status="active",
            source_chat_id=chat.id,
            updated_at=NOW - timedelta(days=3, hours=1),
        )
    )


async def _nudges(session, redis, users: list[User]) -> dict[UUID, engagement.EngagementPush]:
    mine = {user.id for user in users}
    found: dict[UUID, engagement.EngagementPush] = {}
    after = None
    while True:
        pushes, after = await engagement.nudge_page(session, redis, now=NOW, after=after)
        found.update((push.user_id, push) for push in pushes if push.user_id in mine)
        if after is None:
            return found


@pytest.mark.parametrize(
    "idle_days, kind, title, body",
    [
        (1, None, None, None),
        (2, "pick_up", "Pick up where you left off", "Trip to Lisbon"),
        (5, "pick_up", "Pick up where you left off", "Trip to Lisbon"),
    ],
)
async def test_a_quiet_user_is_offered_their_last_chat(
    db_session, fake_redis, idle_days, kind, title, body
):
    user = await _user(db_session)
    chat, _reply = await _chat(db_session, user, "Trip to Lisbon", idle=timedelta(days=idle_days))
    found = await _nudges(db_session, fake_redis, [user])
    push = found.get(user.id)
    assert (push.data["kind"] if push else None) == kind
    if push is not None:
        assert (push.title, push.body) == (title, body)
        assert push.data == {"kind": "pick_up", "chat_id": str(chat.id)}


async def test_the_last_replys_follow_up_question_goes_after_four_days(db_session, fake_redis):
    user = await _user(db_session)
    chat, reply = await _chat(db_session, user, "Trip to Lisbon", idle=timedelta(days=4))
    await _keep_follow_up(
        fake_redis,
        user_id=user.id,
        chat_id=chat.id,
        message_id=reply.id,
        question="Is there a night train to Porto?",
    )
    push = (await _nudges(db_session, fake_redis, [user]))[user.id]
    assert (push.title, push.body) == ("Want to know more?", "Is there a night train to Porto?")
    assert push.data == {
        "kind": "follow_up",
        "chat_id": str(chat.id),
        "question": "Is there a night train to Porto?",
    }


async def test_a_question_under_an_older_reply_is_not_offered(db_session, fake_redis):
    user = await _user(db_session)
    chat, _reply = await _chat(db_session, user, "Trip to Lisbon", idle=timedelta(days=4))
    await _keep_follow_up(
        fake_redis, user_id=user.id, chat_id=chat.id, message_id=uuid4(), question="Old one?"
    )
    push = (await _nudges(db_session, fake_redis, [user]))[user.id]
    assert push.data["kind"] == "pick_up"


@pytest.mark.parametrize("memory_on, kind", [(True, "lesson"), (False, "pick_up")])
async def test_a_lesson_in_progress_comes_first_unless_memory_is_off(
    db_session, fake_redis, memory_on, kind
):
    user = await _user(db_session, memory_enabled=memory_on)
    lessons, _ = await _chat(db_session, user, "Py", idle=timedelta(days=6))
    await _chat(db_session, user, "Groceries", idle=timedelta(days=3))
    _learning(db_session, user, lessons, 3)
    await db_session.flush()
    push = (await _nudges(db_session, fake_redis, [user]))[user.id]
    assert push.data["kind"] == kind
    if kind == "lesson":
        assert (push.title, push.body) == ("Keep learning", "Ready for lesson 4 of Python?")
        assert push.data["chat_id"] == str(lessons.id)


async def test_a_course_in_an_archived_chat_offers_no_lesson(db_session, fake_redis):
    user = await _user(db_session)
    lessons, _ = await _chat(db_session, user, "Py", idle=timedelta(days=6))
    await _chat(db_session, user, "Groceries", idle=timedelta(days=3))
    _learning(db_session, user, lessons, 3)
    lessons.archived = True
    await db_session.flush()
    push = (await _nudges(db_session, fake_redis, [user]))[user.id]
    assert push.data["kind"] == "pick_up"
    assert push.data["chat_id"] != str(lessons.id)


async def test_a_sensitive_chat_title_stays_off_the_lock_screen(db_session, fake_redis):
    user = await _user(db_session)
    await _chat(db_session, user, "My diabetes diet plan", idle=timedelta(days=2))
    push = (await _nudges(db_session, fake_redis, [user]))[user.id]
    assert push.body == "Your last chat is waiting."


@pytest.mark.parametrize(
    "columns",
    [
        {"push_engagement_enabled": False},
        {"push_notifications_enabled": False},
        {"engagement_pushed_at": NOW - timedelta(hours=2)},  # today's push went out
        # Three in a row and no turn since: stopped.
        {"engagement_pushed_at": NOW - timedelta(days=1), "engagement_unanswered": 3},
        {"timezone": "Asia/Tokyo"},  # 01:00 there
    ],
)
async def test_no_nudge(db_session, fake_redis, columns):
    user = await _user(db_session, **columns)
    await _chat(db_session, user, "Trip to Lisbon", idle=timedelta(days=5))
    assert user.id not in await _nudges(db_session, fake_redis, [user])


@pytest.mark.parametrize(
    "idle_days, columns, read",
    [
        # Long quiet is no stop for a user never nudged since their last turn.
        (90, {}, True),
        # Nudged since the last turn and past any nudge that could follow: out of the scan.
        (90, {"nudge_kind": "pick_up", "nudge_pushed_at": NOW - timedelta(days=88)}, False),
        (7, {"nudge_kind": "pick_up", "nudge_pushed_at": NOW - timedelta(days=5)}, False),
        # Still inside the window where a follow-up may come after the pick-up.
        (5, {"nudge_kind": "pick_up", "nudge_pushed_at": NOW - timedelta(days=3)}, True),
        (1, {}, False),  # not quiet long enough for any nudge
        # A follow-up question went since the last turn: nothing new until the next turn.
        (6, {"nudge_kind": "follow_up", "nudge_pushed_at": NOW - timedelta(days=1)}, False),
        # One before the last turn says nothing.
        (6, {"nudge_kind": "follow_up", "nudge_pushed_at": NOW - timedelta(days=8)}, True),
        # After a pick-up its chat's follow-up question may still go.
        (6, {"nudge_kind": "pick_up", "nudge_pushed_at": NOW - timedelta(days=1)}, True),
    ],
)
async def test_the_scan_leaves_out_users_no_nudge_can_reach(
    db_session, fake_redis, idle_days, columns, read
):
    from app.modules.notifications.engagement_repository import nudge_candidates

    user = await _user(db_session, **columns)
    await _chat(db_session, user, "Trip", idle=timedelta(days=idle_days))
    found: set = set()
    after = None
    while True:
        rows = await nudge_candidates(db_session, now=NOW, after=after, limit=500)
        found.update(row[0].id for row in rows)
        if len(rows) < 500:
            break
        after = rows[-1][0].id
    assert (user.id in found) is read


async def test_a_delivered_nudge_is_recorded_and_the_next_waits(db_session, fake_redis):
    user = await _user(db_session, engagement_unanswered=1)
    chat, _ = await _chat(db_session, user, "Trip to Lisbon", idle=timedelta(days=2))
    push = (await _nudges(db_session, fake_redis, [user]))[user.id]
    assert await engagement.record_sent(db_session, [push]) == 1
    await db_session.refresh(user)
    assert (user.engagement_pushed_at, user.nudge_pushed_at, user.nudge_chat_id) == (
        NOW,
        NOW,
        chat.id,
    )
    assert user.engagement_unanswered == 1  # no push since the last turn: the count starts again
    assert user.id not in await _nudges(db_session, fake_redis, [user])


async def _answer_ready(db_session, fake_redis, now: datetime = NOW):
    return await engagement.answer_ready_pushes(db_session, fake_redis, now=now)


async def test_an_answer_saved_after_the_phone_left_is_pushed_a_minute_later(
    db_session, fake_redis
):
    user = await _user(db_session)
    chat, reply = await _chat(db_session, user, "Trip to Lisbon", idle=timedelta(minutes=2))
    await note_unseen_reply(fake_redis, str(reply.id), now=NOW - timedelta(seconds=30))
    assert (await _answer_ready(db_session, fake_redis)).pushes == []  # not a minute yet
    batch = await _answer_ready(db_session, fake_redis, NOW + timedelta(minutes=1))
    [push] = batch.pushes
    # The user's own question, in their words: never the reply's markdown or maths.
    assert (push.title, push.body) == ("Your answer is ready", "Is there a night train to Porto?")
    assert push.data == {"kind": "answer_ready", "chat_id": str(chat.id)}
    # The push carries its entry: the cycle forgets it once the push was tried.
    assert (push.entry, batch.settled, batch.deferred) == (str(reply.id), [], {})


async def test_a_private_chat_title_keeps_a_harmless_answer_off_the_lock_screen(
    db_session, fake_redis
):
    """The chat's title is held to the sensitivity check too: the question may name nothing
    private while the title does."""
    user = await _user(db_session)
    _chat_row, reply = await _chat(db_session, user, "My depression", idle=timedelta(minutes=3))
    await note_unseen_reply(fake_redis, str(reply.id), now=NOW - timedelta(minutes=2))
    [push] = (await _answer_ready(db_session, fake_redis)).pushes
    assert (push.title, push.body) == engagement_text("answer_ready", "en", detail=None)
    assert "Porto" not in push.body


async def _reply_after(db_session, fake_redis, *, title, question, answer):
    """A reply to ``question`` in a chat titled ``title``, unseen for two minutes."""
    user = await _user(db_session)
    chat, reply = await _chat(db_session, user, title, idle=timedelta(minutes=3))
    asked = (await conversation_history.messages_before(db_session, chat.id, reply, limit=1))[0]
    asked.content = question
    reply.content = answer
    await db_session.flush()
    await note_unseen_reply(fake_redis, str(reply.id), now=NOW - timedelta(minutes=2))
    [push] = (await _answer_ready(db_session, fake_redis)).pushes
    return push


@pytest.mark.parametrize(
    "title, question, answer",
    [
        # All ASCII, but Spanish: the sensitivity check reads English only.
        (
            "Trains",
            "Tienes depresion? Es normal sentirse asi a veces, y hablar ayuda",
            "Si, es normal.",
        ),
        # A typed formula is markup on a lock screen.
        ("Algebra", "Solve $x^2 + 1 = 5$ for x", "x = 2 or x = -2."),
        # A harmless title and answer; the question is private.
        (
            "Weekend trip to Lisbon",
            "I'm 8 weeks pregnant, can I drink port on the trip?",
            "No, it's best to skip alcohol entirely while you're expecting, even one glass.",
        ),
        # No title yet, and a question that was only a photo: the subject is unknown.
        (
            None,
            "[Image: /attachments/abc/photo.jpg]",
            "Yes, that is a basil seedling, and it needs sun.",
        ),
        # A PDF sent with no caption: its header and text are the file's, never typed words.
        (
            "Rent letter",
            "[File: /attachments/abc/file]\n[File (application/pdf)]\nDear Sam, your rent of"
            " 1200 is overdue since March and we will start proceedings next week.",
            "This is a late-rent notice.",
        ),
        # A follow-up too short to say anything alone.
        ("Trip to Lisbon", "yes", "Here is the rest of the plan."),
        ("Trip to Lisbon", "go on", "Here is the rest of the plan."),
        ("Algebra", "2", "Then x = 4."),
    ],
)
async def test_a_question_the_check_cannot_clear_shows_no_words(
    db_session, fake_redis, title, question, answer
):
    push = await _reply_after(db_session, fake_redis, title=title, question=question, answer=answer)
    assert (push.title, push.body) == engagement_text("answer_ready", "en", detail=None)


async def test_a_captioned_file_shows_only_the_caption(db_session, fake_redis):
    """Review of #3145: a pasted file's header and text reached the lock screen after the
    caption ("Can you check my essay? [File (text/plain; pasted)] My grandmother…")."""
    asked = (
        "Can you check my essay?\n\n[File: /attachments/abc/file]\n"
        "[File (text/plain; pasted)]\nMy grandmother taught me to bake when I was seven."
    )
    push = await _reply_after(
        db_session, fake_redis, title=None, question=asked, answer="Sure, here are my notes."
    )
    assert push.body == "Can you check my essay?"


async def test_a_short_english_question_still_shows_its_words(db_session, fake_redis):
    """Too short for the language read to name English, and nothing in it says otherwise."""
    push = await _reply_after(
        db_session, fake_redis, title=None, question="Is 17 prime?", answer="Yes, 17 is prime."
    )
    assert push.body == "Is 17 prime?"


@pytest.mark.parametrize(
    "columns, read, settled",
    [
        ({}, True, True),  # the phone read the chat since: seen
        ({"push_engagement_enabled": False}, False, True),
        (QUIET, False, False),  # in quiet hours: waits for their end
    ],
)
async def test_an_answer_owes_no_push(db_session, fake_redis, columns, read, settled):
    user = await _user(db_session, **columns)
    chat, reply = await _chat(db_session, user, "Trip", idle=timedelta(minutes=3))
    await note_unseen_reply(fake_redis, str(reply.id), now=NOW - timedelta(minutes=2))
    if read:
        await note_chat_read(fake_redis, user.id, chat.id, now=NOW - timedelta(minutes=1))
    batch = await _answer_ready(db_session, fake_redis)
    assert batch.pushes == []
    assert (str(reply.id) in batch.settled) is settled
    assert (str(reply.id) in batch.deferred) is not settled


async def test_a_reply_that_finished_while_another_chat_was_open_owes_no_push(
    db_session, fake_redis
):
    # Sent in one chat, opened another while it streamed: the user never left the app.
    user = await _user(db_session)
    _first, reply = await _chat(db_session, user, "Trip", idle=timedelta(minutes=3))
    other, _ = await _chat(db_session, user, "Groceries", idle=timedelta(days=1))
    await note_unseen_reply(fake_redis, str(reply.id), now=NOW - timedelta(minutes=2))
    await note_chat_read(fake_redis, user.id, other.id, now=NOW - timedelta(minutes=1))
    batch = await _answer_ready(db_session, fake_redis)
    assert (batch.pushes, batch.settled) == ([], [str(reply.id)])


@pytest.mark.parametrize(
    "columns",
    [
        {"timezone": "Asia/Tokyo"},  # 01:00 there: no nudge's hours for an answer
        {"engagement_pushed_at": NOW - timedelta(hours=1)},  # a push went out today
    ],
)
async def test_an_answer_goes_at_any_hour_and_after_another_push(db_session, fake_redis, columns):
    user = await _user(db_session, **columns)
    _chat_row, reply = await _chat(db_session, user, "Trip", idle=timedelta(minutes=3))
    await note_unseen_reply(fake_redis, str(reply.id), now=NOW - timedelta(minutes=2))
    [push] = (await _answer_ready(db_session, fake_redis)).pushes
    assert push.entry == str(reply.id)


async def test_a_second_answer_due_in_the_same_minute_goes_the_next_minute(db_session, fake_redis):
    """One push a user a minute: the other answer waits a minute, never dropped."""
    user = await _user(db_session)
    _trip, first = await _chat(db_session, user, "Trip", idle=timedelta(minutes=3))
    _food, second = await _chat(db_session, user, "Groceries", idle=timedelta(minutes=3))
    for reply in (first, second):
        await note_unseen_reply(fake_redis, str(reply.id), now=NOW - timedelta(minutes=2))
    batch = await _answer_ready(db_session, fake_redis)
    [push] = batch.pushes
    [(waiting, due)] = batch.deferred.items()
    assert {push.entry, waiting} == {str(first.id), str(second.id)}
    assert due == NOW.timestamp() + 60 - engagement.ANSWER_READY_WAIT_SECONDS
    assert batch.settled == []
    # What the cycle does with the batch (engagement_push_scheduler), then a minute on.
    assert await engagement.record_sent(db_session, [push]) == 1
    await forget_unseen_replies(fake_redis, [push.entry])
    await defer_unseen_replies(fake_redis, batch.deferred)
    later = await _answer_ready(db_session, fake_redis, NOW + timedelta(minutes=1))
    [next_push] = later.pushes
    assert (next_push.entry, later.deferred, later.settled) == (waiting, {}, [])


async def test_a_reply_in_quiet_hours_is_due_again_when_they_end(db_session, fake_redis):
    user = await _user(db_session, **QUIET)
    _chat_row, reply = await _chat(db_session, user, "Trip", idle=timedelta(minutes=3))
    await note_unseen_reply(fake_redis, str(reply.id), now=NOW - timedelta(minutes=2))
    batch = await _answer_ready(db_session, fake_redis)
    nine = NOW + timedelta(hours=5)
    assert batch.deferred == {
        str(reply.id): nine.timestamp() - engagement.ANSWER_READY_WAIT_SECONDS
    }


async def _keep_follow_up(redis, *, user_id, chat_id, message_id, question) -> None:
    """What chat's related-prompts pipeline writes for a reply's first question."""
    entry = follow_up_entry(
        user_id=str(user_id), chat_id=str(chat_id), message_id=str(message_id), question=question
    )
    assert entry is not None
    await redis.set(*entry)


async def test_a_follow_up_goes_after_a_pick_up_of_the_same_chat(db_session, fake_redis):
    user = await _user(
        db_session,
        engagement_pushed_at=NOW - timedelta(days=2),
        engagement_unanswered=1,
        nudge_pushed_at=NOW - timedelta(days=2),
    )
    chat, reply = await _chat(db_session, user, "Trip to Lisbon", idle=timedelta(days=4))
    user.nudge_chat_id, user.nudge_kind = chat.id, "pick_up"
    await db_session.flush()
    await _keep_follow_up(
        fake_redis, user_id=user.id, chat_id=chat.id, message_id=reply.id, question="Trains?"
    )
    push = (await _nudges(db_session, fake_redis, [user]))[user.id]
    assert push.data["kind"] == "follow_up"
    assert await engagement.record_sent(db_session, [push]) == 1
    await db_session.refresh(user)
    assert (user.nudge_chat_id, user.nudge_kind, user.engagement_unanswered) == (
        chat.id,
        "follow_up",
        2,
    )
