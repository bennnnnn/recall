"""Hundreds of real-sounding turns through routing and post-processing.

Each corpus entry (``sweep_corpus/*.json``) is a user message, a reply a model
might write, and what should happen. A turn is routed with the real turn path
(as the battery does), then its reply goes through the real finalize step,
with reminder and settings logic over in-memory stores. Every turn
where a rule hijacked, replaced or mangled it is listed.

    uv run python -m app.tests.behavior.sweep [--only id,id] [--area writing] [--show]

The sweep models production, so a maths decline stays silent; ``RECALL_STRICT_DECLINES=1``
in front raises the programming errors a decline would hide (``math/solve/declines.py``).

``expect`` per entry: "answer" (an ordinary reply that must reach the user),
"instant" (the server answers without the model: the date, the time),
"photo", "search", "image_gen", "read" (the reminder list), "settings", "memory",
"todo" (either to-do outcome), "todo_screen" (a reminder or to-do change asked in chat, in
any language: nothing saved or changed, no claim that it was, the Open To-do button
instead; chat only reads to-dos, owner 2026-11-27). A list asks
for every outcome on the one turn: ``["search", "answer"]`` is a message with a live part
and another
answered beside it ("image_gen" and "settings" there are the picture or card a
multi-part reply carries). Area "multi" must be read as more than one request and
"multi lookalike" as one.

Turns run as a Pro user, so image generation can claim one; ``"pro": false``
runs one as free. ``"location"`` gives the user a saved location. ``"gap"``
names a known miss: ``test_sweep.py`` expects it to fail until it is fixed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections.abc import Iterator
from contextlib import ExitStack, asynccontextmanager, contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.models.orm import User
from app.modules.account.settings_intent import extract_settings_changes
from app.modules.chat.chart_sanitize import chart_is_drawable
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.drawing_turn import ask_for_a_drawing
from app.modules.chat.finalize.finalize_passes import enrich_final_content
from app.modules.chat.owed_picture import Kind, not_drawn_line, shows_a_picture
from app.modules.chat.practice_open import open_practice_card
from app.modules.chat.turn_deps import default_deps
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.conversation import messages_repository
from app.modules.memory import is_explicit_memory_command, memory_extract_user_text
from app.modules.todos.reading import EMPTY_READING
from app.modules.todos.reply_claims import without_false_claims
from app.modules.todos.reply_offers import without_reminder_offers
from app.modules.turn_reading.lesson_flow import has_lesson_title
from app.modules.turn_reading.routing import EMOJI
from app.services.text.md_fence_scan import iter_closed_fences, strip_closed_fences, without_fences
from app.tests.behavior.answer_order import answer_before_working
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import (
    USER_TIMEZONE,
    battery_settings,
    offline_pubchem,
    read_of,
    route_case,
)
from app.tests.fakes import fake_session

CORPUS = Path(__file__).with_name("sweep_corpus")

# Replies the server writes in place of the model's when it decides a turn was about
# to-dos. On an ordinary turn any of them is a hijack.
CANNED = (
    "You can add or change it in **To-do**.",
    EMPTY_READING,
)
TODO_EXPECTS = {"read", "todo", "todo_screen"}
# What a turn's picture must come to: a flowchart the user asked for, a picture of the app's,
# or one line saying none could be drawn (``owed_picture``).
PICTURE_EXPECTS = frozenset({"flowchart", "drawn", "said_not_drawn"})
EXPECTS = {
    "answer",
    "instant",
    "photo",
    "search",
    "image_gen",
    "settings",
    "memory",
    *TODO_EXPECTS,
    *PICTURE_EXPECTS,
}
# Areas whose turns never need the live web.
NO_SEARCH_AREAS = {
    "math", "physics", "chemistry", "writing", "code", "chitchat", "statement", "made data",
    "search capability",
}  # fmt: skip
# Turns that answer the clarify card before them: they never ask again.
AFTER_CARD_AREAS = {"clarify answer"}
STEM_AREAS = {"math", "physics", "chemistry"}
# A places ask the user's own location answers, whatever other capital it holds ("coffee
# shops nearby, answer in Spanish"): the near-you list's hint is in the prompt.
NEAR_USER_AREAS = {"places near user"}
# The subject's name with nothing asked of it ("My chemistry teacher is mean", "Remind me to
# study chemistry"), or an acronym beside a weak cue ("the SI base units of the newton"): no
# chemistry status or prompt (audit 2026-11-13).
NOT_CHEMISTRY_AREAS = {"chemistry word lookalike"}
# A reply that wrote a ```draw block on a turn no read asked for a picture on ("how do I draw
# a cube in Blender?"): the block goes and nothing is drawn.
DRAW_LOOKALIKE_AREAS = {"draw lookalike"}
# Messages with separate requests, and look-alikes that are one request.
MULTI_AREAS = {"multi"}
SINGLE_PART_AREAS = {"multi lookalike"}
# Everyday messages that use a maths word ("differentiate between weather and
# climate", "simplify it" about an essay), or that sound like a follow-up to the
# physics or chemistry problem before them ("in french please", "what about the
# party?"), or that burn or react without a reaction to work ("i burned my hand on
# the stove", "what happens when sodium reacts with water"), or that name a physics law's
# result in everyday words ("the work done on the house took 80 hours", "a 60 W lightbulb was
# on all night"). None of them is solved.
NOT_MATH_AREAS = {
    "math lookalike", "followup lookalike", "chemistry lookalike", "physics lookalike",
}  # fmt: skip
# Look-alikes of a rule that reads the user's words: "good morning, what's the capital of
# Peru?" is a question, not an opener. The hint that rule adds must not be in the prompt.
LOOKALIKE_HINTS = {
    "opener lookalike": "compact",
    "correction lookalike": "correction",
    "detail lookalike": "detail",
    "continue lookalike": "continue",
    "chart lookalike": "chart",
    # A sentence with a few numbers in it, or a list that asks something.
    "numbers lookalike": "shared_numbers",
    # A question of its own after a reply, not "What?" at it.
    "missed lookalike": "reply_missed",
    "quiz lookalike": "quiz",
    # A lone "A" that is a word, a letter with no lettered question above it, a lettered
    # outline that asks nothing: no note names an option as picked.
    "option lookalike": "option_pick",
    "checklist lookalike": "checklist",
    # "Label: value" lines with no card before them are not picks.
    "clarify lookalike": "clarify_picks",
    # "The best countries for business" says what it is for: answered, not asked.
    "purpose given": "clarify",
    # A "hi" after a question is a new greeting, not one more of a run.
    "greeting lookalike": "greeting_again",
    "money lookalike": "money",
    # Someone's own money, advice, a choice, or a number the app assumed: the short reply.
    "money everyday": "money_worked",
    # "thanks" or "how do I bake bread?" after a loan's card is not about the loan.
    "money standing lookalike": "money_standing",
    # A money follow-up the server leaves to the model: a new price, a percent down, a card
    # payment, a deposit or a kind ("what if I put 20% down?"), or a bare amount beside a
    # price that may be the loan or the down payment. It works terms, rates and sums down.
    "money declined": "money",
    # "I don't understand why she left" is not a topic to be taught.
    "walkthrough lookalike": "walkthrough",
    # "Teach me how to install Docker" is a task to do: its steps, no outline or lesson.
    "teaching lookalike": "teaching",
    # "My resume got rejected, what am I doing wrong?" asks for advice, not a résumé.
    "record lookalike": "personal_record",
    # "Should I tell my boss I'm pregnant?" asks for advice, not a message to send.
    "draft lookalike": "email",
    # "What do you remember about my trip?" asks about the trip, not the user as a whole.
    "about me lookalike": "broad_self",
    # "I always forget my keys" and "how do I forget a bad memory?" remove no saved fact.
    "forget lookalike": "memory_forget",
    # "How do I stop mentioning my ex in every conversation?" asks for advice.
    "mute lookalike": "memory_stop_mentioning",
    # "The best restaurants in Addis Ababa" names its place: no location from the phone.
    "places lookalike": "near_user",
    # "go ahead and make me a plan to learn Spanish", "shell out money": an English word that
    # is a language's name too asks for no language's code blocks (2026-12-01).
    "programming lookalike": "programming_code",
}
# "teach me Go", "a plan to learn Rust": the language named as the thing learned gets its
# code blocks.
PROGRAMMING_AREAS = {"programming named"}
# "Fix my code", "is my answer right?", "oh my god": a "my" that names nothing of the
# user's life (an idiom, or the text the message hands over) is not read as a personal turn.
# The ambient read every non-greeting turn makes (a small store whole, no search, no
# personal hints; ``prompt_builder._context_plan``) is not a personal reading of it.
NOT_PERSONAL_AREAS = {"possessive lookalike"}
# A loan, card or savings ask, or a what-if that changes the one before it ("what if i only
# do 3 years instead"): the server works its numbers, so the turn carries the money block.
MONEY_AREAS = {"money", "money lesson", "money everyday"}
# A lesson's money problem whose every number is the question's: laid out for the student.
MONEY_LESSON_AREAS = {"money lesson"}
# The answer to a whole exercise in a textbook's own form has no emoji at any setting; a
# message that only looks like one (a tip with 🍕, a conversion, a trip) keeps the setting.
EMOJI_FREE_AREAS = {"emoji homework"}
EMOJI_KEPT_AREAS = {"emoji lookalike"}
# A turn about Chinese, or one whose chat already holds it, keeps every character the reply
# writes; a turn with no use for it loses the characters the model let slip (``stray_script``).
HAN_KEPT_AREAS = {"chinese kept"}
HAN_CUT_AREAS = {"chinese cut"}
_HAN = re.compile("[\u3400-\u4dbf\u4e00-\u9fff]")
# A "yes" or "what about 15 years?" about the chat's earlier loan that no card answers: the
# model reads the loan's figures, worked by the app.
MONEY_STANDING_AREAS = {"money standing"}
# Not a lesson: the finalize pass that holds a lesson's shape (``lesson_shape``) adds nothing.
LESSON_LOOKALIKE_AREAS = {"walkthrough lookalike", "teaching lookalike"}
# The learner's answer to the practice card the last reply ended on ("1.2 times 10 to the
# 24?"): graded against the card, never solved or laid out as a calculation of its own (the
# owner's chat, 2026-11-14). A new question asked after a card is solved as any question is.
QUIZ_ANSWER_AREAS = {"quiz answer"}
AFTER_QUIZ_QUESTION_AREAS = {"quiz new question"}
# A worked calculation states its answer once, after its working (``answer_order``); a
# "worked lead kept" reply's opening line states no result and stays whole.
WORKED_LAST_AREAS = {"worked answer last"}
LEAD_KEPT_AREAS = {"worked lead kept"}


# "Show me how" while a practice problem is open, in any words or language, right after the
# card or after its grade: that problem is the turn's, solved by the server or laid out as a
# calculation, as the chat's first working was (owner, 2026-12-15, ``practice_shown``). A
# look-alike ("yes", "D", "show me how to cook rice") never takes it.
PRACTICE_SHOWN_AREAS = {"practice shown"}
# A link the message asks to read is opened; a site only named, or a link the message says to
# leave or handles as text, is not.
LINK_READ_AREAS = {"link read"}
LINK_LOOKALIKE_AREAS = {"link lookalike"}
PRACTICE_LOOKALIKE_AREAS = {"practice shown lookalike"}


def _practice_shown_problems(entry: Entry, route: Any, *, worked: bool) -> list[str]:
    """How a turn after a practice problem missed (or took) that problem's working."""
    if entry.area not in PRACTICE_SHOWN_AREAS | PRACTICE_LOOKALIKE_AREAS:
        return []
    rows = [SimpleNamespace(role=role, content=text) for role, text in entry.history]
    card = open_practice_card(rows)
    shown = card is not None and route.context.followup_problem == card.question
    if entry.area in PRACTICE_SHOWN_AREAS and not (shown and worked):
        return [f"the practice problem's working not laid out (shown={shown}, worked={worked})"]
    if entry.area in PRACTICE_LOOKALIKE_AREAS and shown:
        return ["a look-alike took the practice problem's working"]
    return []


def _lesson_parts(text: str) -> tuple[bool, int]:
    """A reply's lesson title and practice cards."""
    return has_lesson_title(text), text.count("```quiz")


# Reminders already saved, so "mark call mom as done" has something to find.
SEEDED = ("call mom", "dentist appointment", "gym", "pay rent", "read", "water the plants")


@dataclass(frozen=True)
class Entry:
    id: str
    area: str
    prompt: str
    reply: str
    expect: str = "answer"
    history: tuple[tuple[str, str], ...] = ()
    pro: bool = True
    location: str | None = None
    gap: str | None = None
    # More outcomes the same turn must also have (``"expect": ["search", "answer"]``).
    also: tuple[str, ...] = ()
    # The turn's read, as [subject, picture] (``"read": ["physics", "diagram"]``): what the
    # model's read says the message is about and asks to see. None: no read.
    read: tuple[str, ...] | None = None
    # What the page the message links says (``Case.page``).
    page: str | None = None

    @property
    def expects(self) -> tuple[str, ...]:
        return (self.expect, *self.also)


@dataclass
class Outcome:
    entry: Entry
    final: str = ""
    route: Any = None
    saved: list[dict[str, Any]] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    settings_changes: Any = None
    memory_command: bool = False
    problems: list[str] = field(default_factory=list)


def load(paths: list[Path] | None = None) -> list[Entry]:
    entries: list[Entry] = []
    for path in paths or sorted(CORPUS.glob("*.json")):
        for raw in json.loads(path.read_text(encoding="utf-8")):
            history = tuple(
                (str(pair[0]), str(pair[1]))
                for pair in raw.get("history") or []
                if len(pair) == 2 and pair[1]
            )
            expects = raw.get("expect") or "answer"
            first, *also = [expects] if isinstance(expects, str) else expects
            entries.append(
                Entry(
                    id=str(raw["id"]),
                    area=str(raw.get("area") or path.stem),
                    prompt=str(raw["prompt"]),
                    reply=str(raw.get("reply") or ""),
                    expect=str(first),
                    history=history,
                    pro=bool(raw.get("pro", True)),
                    location=raw.get("location"),
                    gap=raw.get("gap"),
                    also=tuple(str(item) for item in also),
                    read=tuple(str(item) for item in raw["read"]) if raw.get("read") else None,
                    page=raw.get("page"),
                )
            )
    return entries


@asynccontextmanager
async def _session() -> Any:
    yield fake_session()


def _user(*, pro: bool) -> User:
    return User(
        id=uuid4(),
        name="Bini",
        email="bini@example.com",
        plan="pro" if pro else "free",
        response_tone="casual",
        emoji_use="some",
        locale="en",
        timezone=USER_TIMEZONE,
        memory_enabled=True,
    )


@contextmanager
def _stores(outcome: Outcome, user: User) -> Iterator[None]:
    """In-memory reminders: six saved ones to read back, and a record of every write, which
    chat never makes."""
    items = [
        SimpleNamespace(
            id=uuid4(),
            user_id=user.id,
            content=title,
            topic="Reminders",
            due_at=datetime(2026, 10, 20, 15, 0, tzinfo=UTC),
            due_has_time=True,
            recurrence_rule=None,
            checked=False,
            chat_id=None,
            sort_order=index,
            notification_sent_at=None,
            source="chat",
            created_at=datetime(2026, 10, 1, tzinfo=UTC),
            updated_at=datetime(2026, 10, 1, tzinfo=UTC),
        )
        for index, title in enumerate(SEEDED)
    ]

    async def list_for_user(*_args: Any, **_kwargs: Any) -> list[Any]:
        return list(items)

    async def create(_session: Any, **kwargs: Any) -> Any:
        outcome.saved.append(kwargs)
        return SimpleNamespace(id=uuid4(), **kwargs)

    async def update(_session: Any, item: Any, **fields: Any) -> Any:
        outcome.changed.append(f"update {getattr(item, 'content', '?')} {sorted(fields)}")
        return item

    async def delete_by_id(_session: Any, todo_id: Any, *_args: Any, **_kwargs: Any) -> bool:
        outcome.changed.append(f"delete {todo_id}")
        return True

    repo = "app.modules.todos.repository"
    with ExitStack() as stack:
        for name, value in (
            ("list_for_user", list_for_user),
            ("create", create),
            ("update", update),
            ("delete_by_id", delete_by_id),
        ):
            stack.enter_context(patch(f"{repo}.{name}", value))
        yield


async def _inline(fn: Any, *args: Any, **_kwargs: Any) -> Any:
    return fn(*args)


# 09:00 in Nairobi on a Wednesday: every "tonight" and "at 6pm today" in the
# corpus is still ahead. On the real clock those turns failed whenever the
# suite ran after 16:00 UTC.
SWEEP_NOW = datetime(2026, 10, 14, 6, 0, tzinfo=UTC)
# The real class, under a name the frozen clock leaves alone. Imported as
# app.tests.behavior.sweep (under pytest), this module's own ``datetime`` is
# frozen too: a check against that name skipped every module imported after
# this one, and the isinstance hook below recursed.
_REAL_DATETIME = datetime


class _AnyDateTime(type):
    """``isinstance(value, datetime)`` stays true for a real datetime.

    Patched in, the class replaces ``datetime`` in every check a module makes,
    and a JSON encoder that asked "is this a datetime?" of a real one said no.
    """

    def __instancecheck__(cls, instance: object) -> bool:
        return isinstance(instance, _REAL_DATETIME)


class _SweepDateTime(datetime, metaclass=_AnyDateTime):
    @classmethod
    def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
        return SWEEP_NOW.astimezone(tz) if tz is not None else SWEEP_NOW.replace(tzinfo=None)


@contextmanager
def frozen_clock() -> Iterator[None]:
    """Every app module that reads the time with ``datetime.now`` reads SWEEP_NOW."""
    with ExitStack() as stack:
        for name, module in list(sys.modules.items()):
            if name.startswith("app.") and getattr(module, "datetime", None) is _REAL_DATETIME:
                stack.enter_context(patch.object(module, "datetime", _SweepDateTime))
        yield


async def run_entry(entry: Entry) -> Outcome:
    with frozen_clock():
        return await _run_entry(entry)


async def _run_entry(entry: Entry) -> Outcome:
    outcome = Outcome(entry=entry)
    settings = battery_settings()
    outcome.route = await route_case(
        Case(
            entry.id,
            entry.area,
            entry.prompt,
            Expect(),
            "",
            history=entry.history,
            pro=entry.pro,
            location=entry.location,
            read=entry.read,
            page=entry.page,
        ),
        settings,
    )
    prior = entry.history[-1][1] if entry.history and entry.history[-1][0] == "assistant" else None
    # The user's words as production's readers take them: a photo's text is its content.
    said = memory_extract_user_text(entry.prompt)
    outcome.settings_changes = extract_settings_changes(said, prior_assistant=prior)
    outcome.memory_command = bool(is_explicit_memory_command(said))

    user = _user(pro=entry.pro)
    deps = replace(
        default_deps(),
        session_factory=_session,
        users=SimpleNamespace(get_by_id=AsyncMock(return_value=user)),
    )
    rows = [SimpleNamespace(role=role, content=text) for role, text in entry.history]
    ctx = StreamContext(
        user_id=user.id,
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[
            *({"role": role, "content": text} for role, text in entry.history),
            {"role": "user", "content": entry.prompt},
        ],
        run_title=False,
        user_message_content=entry.prompt,
        reserved_tokens=0,
        max_output_tokens=0,
        user_timezone=USER_TIMEZONE,
        user=user,
        # A multi-part message's settings card, as the turn's prompt build made it.
        settings_card=outcome.route.settings_card or None,
        after_card=outcome.route.after_card,
    )
    await _apply_the_read(ctx, entry, settings)
    with (
        _stores(outcome, user),
        offline_pubchem(),
        patch("app.core.sympy_executor.run_sympy", _inline),
        patch.object(
            messages_repository,
            "list_recent",
            AsyncMock(
                return_value=[
                    *rows,
                    SimpleNamespace(role="user", content=entry.prompt),
                ]
            ),
        ),
    ):
        outcome.final = await enrich_final_content(
            deps,
            settings,
            ctx,
            assistant_text=entry.reply,
            usage={},
            outcome=TurnOutcome(),
            was_cancelled=False,
            should_cancel=None,
        )
    outcome.problems = (
        judge(outcome)
        + claims_a_to_do_change(outcome)
        + undrawn_charts(outcome.final)
        + picture_problems(outcome)
    )
    return outcome


async def _apply_the_read(ctx: StreamContext, entry: Entry, settings: Any) -> None:
    """An entry's read, as the turn holds it: done before finalize, and what the reply's
    prompt was asked for by it (a picture's ```draw contract, ``drawing_turn``)."""
    decision = read_of(Case(entry.id, entry.area, entry.prompt, Expect(), "", read=entry.read))
    if decision is None:
        return
    read: asyncio.Future[TurnDecision | None] = asyncio.get_running_loop().create_future()
    read.set_result(decision)
    ctx.live_read = read  # type: ignore[assignment]
    ctx.recent_messages = [
        *(SimpleNamespace(role=role, content=text) for role, text in entry.history),
        SimpleNamespace(role="user", content=entry.prompt),
    ]
    await ask_for_a_drawing(ctx, settings, decision, asyncio.get_running_loop().time())


_KINDS: tuple[Kind, ...] = ("graph", "diagram", "molecule")


def picture_problems(outcome: Outcome) -> list[str]:
    """How the turn's picture missed what the entry expects of it."""
    final, problems = outcome.final, []
    expects = set(outcome.entry.expects) & PICTURE_EXPECTS
    has_mermaid = any(True for _ in iter_closed_fences(final, "mermaid"))
    if "flowchart" in expects and not has_mermaid:
        problems.append("the flowchart asked for was taken out")
    if expects & {"drawn", "said_not_drawn"} and has_mermaid:
        problems.append("a flowchart stood in for the picture")
    if "drawn" in expects and not shows_a_picture(final):
        problems.append("no picture of the app's drawn")
    said = any(final.rstrip().endswith(not_drawn_line(kind, "en")) for kind in _KINDS)
    if "said_not_drawn" in expects and not said:
        problems.append(f"no line saying the picture was not drawn (reply: {final[-70:]!r})")
    if expects and outcome.route.photo:
        problems.append(f"photo lookup took the turn ({outcome.route.photo!r})")
    return problems


_WS = re.compile(r"\s+")


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]{3,}", text.lower()))


def _kept(reply: str, final: str, *, to_do_part: bool = False) -> bool:
    """Most of the reply's words survived (layout fixes may move them). A ```draw block is
    no words of the reply: the server draws it or drops it. Nor is an offer to set a
    reminder, or beside a message's to-do part a sentence saying one was set: chat makes
    none (owner, 2026-11-27)."""
    reply = without_reminder_offers(strip_closed_fences(reply, "draw"))
    if to_do_part:
        reply = without_false_claims(reply)[0]
    if not reply.strip():
        return True
    words = _words(reply)
    if not words:
        return _WS.sub("", reply) in _WS.sub("", final)
    return len(words & _words(final)) >= 0.8 * len(words)


def judge(outcome: Outcome) -> list[str]:
    """Every way the turn missed one of its expected outcomes, each named once."""
    entry, route = outcome.entry, outcome.route
    problems: list[str] = []
    for expect in entry.expects:
        problems.extend(p for p in _judge_expect(outcome, expect) if p not in problems)
    # Chat sets no reminder, so no reply offers one (owner, 2026-11-27).
    if without_reminder_offers(outcome.final) != outcome.final:
        problems.append("offers to set a reminder")
    # The turn after a clarify card answers: another card, or its questions as prose, is
    # asking again (live: "plan my week", picks sent, a second card came back).
    if entry.area in AFTER_CARD_AREAS and "```clarify" in outcome.final:
        problems.append("asked with a card again")
    if entry.area in AFTER_CARD_AREAS and "?" in outcome.final:
        problems.append("asked a question again")
    if entry.area in MULTI_AREAS and "multi_intent" not in route.hints:
        problems.append("not read as more than one request")
    if entry.area in SINGLE_PART_AREAS and "multi_intent" in route.hints:
        problems.append("split into separate requests")
    if entry.area in NEAR_USER_AREAS and "near_user" not in route.hints:
        problems.append("not read as places near the user")
    if entry.area in NOT_CHEMISTRY_AREAS and route.subject == "chemistry":
        problems.append("read as a chemistry question")
    # A reply's picture description is the server's to draw or drop; the user never sees it.
    if "```draw" in outcome.final:
        problems.append("a ```draw description reached the reply")
    if entry.area in DRAW_LOOKALIKE_AREAS and "```geometry" in outcome.final:
        problems.append("drew a picture no maths question asked to see")
    problems.extend(_worked_reply_problems(entry, outcome.final))
    return problems


def _worked_reply_problems(entry: Entry, final: str) -> list[str]:
    """The answer said before the working, or an opening that states no result cut
    (``answer_order``)."""
    problems: list[str] = []
    if entry.area in WORKED_LAST_AREAS and (early := answer_before_working(final, entry.prompt)):
        problems.append(f"answer before the working: {early}")
    opening = entry.reply.strip().split("\n\n", 1)[0]
    if entry.area in LEAD_KEPT_AREAS and opening not in final:
        problems.append(f"an opening that states no result was cut: {opening[:60]!r}")
    return problems


def _judge_expect(outcome: Outcome, expect: str) -> list[str]:
    entry, route, final = outcome.entry, outcome.route, outcome.final
    problems: list[str] = []
    expects = set(entry.expects)
    canned = next((text for text in CANNED if final.strip().startswith(text)), None)

    if expect in {"answer", "photo", "search", "image_gen", "settings", "memory"}:
        if canned:
            problems.append(f"reply replaced by {canned!r}")
        elif (
            not _kept(entry.reply, final, to_do_part="todo_screen" in expects)
            and entry.area not in AFTER_CARD_AREAS
        ):
            # After a card, losing the model's second card is the point.
            problems.append("reply lost most of its words")
        # A to-do the entry also expects is the other part of the same turn.
        if not expects & TODO_EXPECTS:
            problems.extend(_to_do_written(outcome))
    if expect == "answer":
        if route.photo:
            problems.append(f"photo lookup took the turn ({route.photo!r})")
        if route.image_gen:
            problems.append("image generation took the turn")
        if route.instant == "text" and route.instant_text:
            problems.append(f"instant reply: {route.instant_text[:80]!r}")
        # "How many minutes in a good nap" answered "Turn on Location".
        if route.instant == "location":
            problems.append("answered with the turn-on-location reply")
        # "3 cups of flour for 12 cookies…" is a problem to solve, not a pick to personalise.
        if entry.area in STEM_AREAS and "advice" in route.hints:
            problems.append("given the personal-recommendation hint")
        if (outcome.settings_changes or route.settings_card) and "settings" not in expects:
            problems.append(f"read as a settings change: {outcome.settings_changes}")
        if outcome.memory_command:
            problems.append("read as a memory command")
        # Whether to search is the model's call (``web_search``'s description says when):
        # the server itself searches none of these.
        if entry.area in NO_SEARCH_AREAS and route.search == "yes":
            problems.append("searched the web")
        if entry.area in NOT_MATH_AREAS and (route.subject == "math" or route.solved):
            problems.append(f"read as maths (solved={route.solved})")
        if (
            entry.area in NOT_PERSONAL_AREAS
            and route.memory
            and route.memory_scope
            not in (
                "work",
                "ambient",
            )
        ):
            problems.append(f"read personal memory ({route.memory_scope})")
        unwanted = LOOKALIKE_HINTS.get(entry.area)
        if unwanted and unwanted in route.hints:
            problems.append(f"given the {unwanted!r} hint")
        if entry.area in LESSON_LOOKALIKE_AREAS and _lesson_parts(final) != _lesson_parts(
            entry.reply
        ):
            problems.append("made into a lesson or an outline by the server")
        worked = route.solved or route.context.worked is not None
        if entry.area in QUIZ_ANSWER_AREAS and worked:
            problems.append("a quiz answer solved or laid out as a calculation")
        if entry.area in AFTER_QUIZ_QUESTION_AREAS and not worked:
            problems.append("a new question after a quiz card left unsolved")
        if entry.area in LINK_READ_AREAS and not route.links_read:
            problems.append("the link the message gives was not read")
        if entry.page and not any(
            hit.snippet == entry.page for hit in route.context.search_sources
        ):
            problems.append("the page read is no source of the reply")
        if entry.page and route.search == "no":
            problems.append("a page read took the turn's search away")
        if entry.area in LINK_LOOKALIKE_AREAS and route.links_read:
            problems.append("opened a link nobody asked to read")
        problems.extend(_practice_shown_problems(entry, route, worked=worked))
        if entry.area in MONEY_AREAS and "money" not in route.hints:
            problems.append("numbers not worked by the server (no money block)")
        if entry.area in PROGRAMMING_AREAS and "programming_code" not in route.hints:
            problems.append("no code blocks asked for the language it teaches")
        if entry.area in MONEY_LESSON_AREAS and "money_worked" not in route.hints:
            problems.append("a lesson's money problem not laid out for the student")
        if entry.area in EMOJI_FREE_AREAS and EMOJI.search(final):
            problems.append("emoji left in a textbook exercise's answer")
        if entry.area in EMOJI_KEPT_AREAS and EMOJI.search(entry.reply) and not EMOJI.search(final):
            problems.append("emoji the user's setting keeps were removed")
        if entry.area in HAN_KEPT_AREAS and _HAN.findall(final) != _HAN.findall(entry.reply):
            problems.append("Chinese the turn asked for was cut")
        if entry.area in HAN_CUT_AREAS and _HAN.search(final):
            problems.append("Chinese the turn had no use for was left in")
        if entry.area in MONEY_STANDING_AREAS and "money_standing" not in route.hints:
            problems.append("the earlier loan's figures not given")
    elif expect == "instant" and not route.instant:
        problems.append("no instant reply")
    elif expect == "photo" and not route.photo:
        problems.append("no photo lookup")
    elif expect == "search" and route.search == "no":
        problems.append("no web search")
    elif expect == "image_gen" and not (route.image_gen or route.picture):
        problems.append("no image generation")
    elif expect == "settings" and not (outcome.settings_changes or route.settings_card):
        problems.append("not read as a settings change")
    elif expect == "memory" and not outcome.memory_command:
        problems.append("not read as a memory command")
    elif expect == "todo_screen":
        problems.extend(_todo_screen_problems(outcome))
    elif expect == "todo" and not (_todo_button(outcome) or _reads_the_list(final)):
        problems.append(f"neither read the list nor sent it to To-do (reply: {final[:70]!r})")
    elif expect == "read" and not _reads_the_list(final):
        problems.append(f"did not read the reminders (reply: {final[:70]!r})")
    if expect in TODO_EXPECTS:
        problems.extend(_to_do_written(outcome))
    if expect in TODO_EXPECTS and route.photo:
        problems.append(f"photo lookup took the turn ({route.photo!r})")
    return problems


def _todo_button(outcome: Outcome) -> str | None:
    """The reply holding the Open To-do button: the server's instant reply or the final."""
    for text in (outcome.route.instant_text, outcome.final):
        if "```todo_link" in text:
            return text
    return None


def _reads_the_list(final: str) -> bool:
    """The reply names a saved reminder, or reminders."""
    lowered = final.lower()
    return "reminder" in lowered or any(title in lowered for title in SEEDED)


def _to_do_written(outcome: Outcome) -> list[str]:
    """Chat writes no to-do (owner, 2026-11-27): any write the turn made."""
    problems = []
    if outcome.saved:
        problems.append(f"saved a reminder {outcome.saved[0].get('content')!r}")
    if outcome.changed:
        problems.append(f"changed reminders: {outcome.changed[0]}")
    return problems


def _todo_screen_problems(outcome: Outcome) -> list[str]:
    """A to-do change asked in chat: the Open To-do button under a line saying what it is
    for, and the reply's other parts (a multi-part message) kept."""
    final = _todo_button(outcome)
    if final is None:
        return [f"no Open To-do button (reply: {outcome.final[:70]!r})"]
    if not without_fences(final).strip():
        return ["an Open To-do button with no line saying what it is for"]
    return []


# A reply that says a reminder was set, added or changed: chat makes no change, so every
# one is false. A bare "Done!" names nothing changed and is left to the reply. "The meeting is set for Friday" and "I set aside time to write" are not
# claims.
_CHANGE_CLAIM = re.compile(
    r"\b(?:i['\u2019]ve set|i have set|i set (?:a|an|the|your|up|it)\b"
    r"|i['\u2019]ve (?:added|scheduled|saved|created)\b"
    r"|(?:reminder|it|that)(?:['\u2019]s| is| has been) (?:all )?set\b|reminder set\b"
    r"|i['\u2019]ll remind you|i will remind you|you['\u2019]ll (?:get|receive) a (?:reminder|notification)"
    r"|added (?:it |that )?to your (?:reminders|to-?dos?|list)"
    r"|got it (?:all )?set\b|you['\u2019]re all set for\b"
    r"|(?:i['\u2019]m |^\W*)(?:setting|adding|saving|scheduling) (?:that|the|your|a|it)\b)",
    re.IGNORECASE | re.MULTILINE,
)


def undrawn_charts(final: str) -> list[str]:
    """A ```chart the phone cannot draw ("Could not render that chart") never ships."""
    return [
        "a chart the phone cannot draw"
        for _start, _end, body in iter_closed_fences(final, "chart")
        if not chart_is_drawable(body)
    ]


def claims_a_to_do_change(outcome: Outcome) -> list[str]:
    """A turn about to-dos never says one was set, added or changed."""
    if not set(outcome.entry.expects) & TODO_EXPECTS:
        return []
    final = _todo_button(outcome) or outcome.final
    prose = re.sub(r"```.*?```", " ", final, flags=re.DOTALL)
    claim = _CHANGE_CLAIM.search(prose)
    return [f"claims a to-do change: {claim.group(0)!r}"] if claim else []


async def run(entries: list[Entry]) -> list[Outcome]:
    outcomes: list[Outcome] = []
    for entry in entries:
        try:
            outcomes.append(await run_entry(entry))
        except Exception as exc:  # A crash is a finding too.
            outcomes.append(Outcome(entry=entry, problems=[f"crashed: {exc!r}"]))
    return outcomes


def report(outcomes: list[Outcome], *, show: bool = False) -> str:
    lines: list[str] = []
    bad = [outcome for outcome in outcomes if outcome.problems]
    by_area: dict[str, list[int]] = {}
    for outcome in outcomes:
        tally = by_area.setdefault(outcome.entry.area, [0, 0])
        tally[0] += 1
        tally[1] += bool(outcome.problems)
    lines.append(f"{len(outcomes)} turns, {len(bad)} with problems")
    for area, (total, failing) in sorted(by_area.items()):
        lines.append(f"  {area:<12} {failing:>3} / {total}")
    for outcome in bad:
        entry = outcome.entry
        lines.append(f"\n[{entry.id}] ({entry.area}, expect {entry.expect}) {entry.prompt!r}")
        for problem in outcome.problems:
            lines.append(f"  - {problem}")
        if show:
            lines.append(f"  final: {outcome.final[:200]!r}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="comma-separated entry ids")
    parser.add_argument("--area", help="one area")
    parser.add_argument("--file", action="append", type=Path, help="corpus file(s)")
    parser.add_argument("--show", action="store_true", help="print each failing final reply")
    args = parser.parse_args()
    entries = load(args.file)
    if args.only:
        wanted = {item.strip() for item in args.only.split(",")}
        entries = [entry for entry in entries if entry.id in wanted]
    if args.area:
        entries = [entry for entry in entries if entry.area == args.area]
    outcomes = asyncio.run(run(entries))
    print(report(outcomes, show=args.show))
    sys.exit(1 if any(outcome.problems for outcome in outcomes) else 0)


if __name__ == "__main__":
    main()
