"""The turn's read decides Auto's lane and the thinking level (``chat.decision.decided_turn``).

A 100-chat check-up on Pro (2026-11-10) sent 76 of 134 turns to the everyday model by word
rules: easy STEM questions the readers missed thought for up to 28 s there, a hard question
almost never reached the strong model. The read's subject and effort now choose, through
catalog data (``ROUTING.decided``); with no read the word rules still do.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models.orm import User
from app.models.routing_lanes import ROUTING
from app.modules.chat import card_grading
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.lesson.lesson_layout import prompt_lesson_layout
from app.modules.chat.model_routing.decided import (
    Effort,
    decided_lane,
    decided_level,
    math_backups,
)
from app.modules.chat.model_routing.thinking import thinking_level
from app.modules.chat.prompt_constants.conversation import (
    FOLLOW_NOTES,
    PRACTISED_PROBLEM_NOTE,
    SHOW_IT_CARD_NOTE,
    SHOW_IT_DRAW_NOTE,
    SHOW_IT_NOTE,
    SHOWN_IT_NOTE,
)
from app.modules.chat.prompt_constants.lesson_flow import (
    LESSON_ASIDE_NOTE,
    lesson_judge_contract,
    lesson_next_contract,
    lesson_retry_contract,
)
from app.modules.chat.prompt_constants.practice import QUIZ_WHICH_NOTE
from app.modules.chat.prompt_constants.privacy import ADVICE_PERSONALIZE_HINT
from app.modules.chat.quiz_values import Verdict
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.chat.worked.worked_turn import with_worked_contract
from app.services.solving import VerifiedSolveBlock
from app.services.stem.picture_copy import DRAWN_PICTURE_NOTE
from app.tests.fakes import isolated_settings

_LESSON = (
    "## Lesson 1: What a fraction is\n\nA fraction is a part of a whole: 1/2 is one of two "
    "equal parts.\n\nWhich is bigger, 1/2 or 1/3?"
)
_SETTINGS = isolated_settings()
# Pro's stronger everyday model switched on: off on every plan since 2026-12-10 (owner), the
# mechanism kept behind its setting.
_STRONG = isolated_settings(strong_everyday_model_pro=True)


@pytest.fixture(autouse=True)
def _the_server_confirms_each_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server's solve of each answered card agrees with its key: these tests grade by the
    key; ``test_card_grading`` grades against a server that disagrees or has no word."""

    async def confirms(cards: list[dict[str, Any] | None], _settings: Any) -> list[Verdict]:
        return [Verdict(card["answer"] if card else None) for card in cards]

    monkeypatch.setattr(card_grading, "server_verdicts", confirms)


KIRCHHOFF = (
    "Kirchhoff: three branches join A and B. Left: a 10 V battery and 2 Ω; middle: 5 Ω; "
    "right: a 5 V battery and 3 Ω. Find the current in each branch."
)
RUNNERS = (
    "Four runners each ran 100 m in 12 s, 13 s, 14 s and 15 s. Calculate their speeds, chart "
    "them, find the fastest and slowest, and say what you conclude about speed and time."
)
RESISTORS = (
    "Find the equivalent resistance of 10 ohm and 20 ohm in series, then that combination in "
    "parallel with 30 ohm"
)
_POOL = ["free-chat", "smart-chat", "everyday-chat"]
_FREE_POOL = ["everyday-chat", "free-chat"]
_FREE_MATHS = (ROUTING.math_free, "free-chat")
_PAID_MATHS = (ROUTING.math, "free-chat")


def _read(
    subject: str | None, think: bool | None, hard: bool = False, work: bool | None = None
) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": subject, "think": think, "hard": hard, "work": work}
    )


def _done(read: TurnDecision | None) -> asyncio.Future[Any]:
    future: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
    future.set_result(read)
    return future


def _turn(content: str, read: TurnDecision | None, **fields: Any) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": content}],
        run_title=False,
        user_message_content=content,
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan="pro")
    ctx.auto_routed, ctx.thinking = True, "off"
    ctx.fallback_models = ["smart-chat", "everyday-chat"]
    ctx.live_read = _done(read)  # type: ignore[assignment]
    for name, value in fields.items():
        setattr(ctx, name, value)
    return ctx


@pytest.mark.parametrize(
    ("subject", "effort", "level"),
    [
        ("everyday", "none", "light"),
        ("everyday", "low", "hard"),
        ("everyday", "high", "deep"),
        ("code", "low", "hard"),
        # STEM thinks at length only when hard: C17 and C14 waited 11.7 s and 15.5 s at "low".
        ("maths", "low", "light"),
        ("physics", "low", "light"),
        ("chemistry", "low", "light"),
        ("maths", "high", "hard"),
        ("physics", "none", "light"),
    ],
)
def test_the_level_comes_from_the_subject_and_effort(subject: str, effort: Any, level: str) -> None:
    assert decided_level(subject, effort) == level


@pytest.mark.parametrize(
    ("subject", "effort", "lane"),
    [
        # Pro's everyday model answers everyday turns, thinking or not.
        ("everyday", "none", "free-chat"),
        ("everyday", "low", "free-chat"),
        # A hard everyday question goes to the strong lane (the owner's call, 2026-11-10).
        ("everyday", "high", "smart-chat"),
        ("code", "none", "free-chat"),
        # A low code question (E17, a git how-to) stays on the everyday lane, thinking there.
        ("code", "low", "free-chat"),
        ("code", "high", "smart-chat"),
        # STEM nothing verified: the maths lane, whatever subject the readers missed, hard
        # or not (the owner's call, 2026-11-11).
        ("maths", "none", ROUTING.math),
        ("physics", "low", ROUTING.math),
        ("chemistry", "high", ROUTING.math),
        # Money keeps the word rules' lane: its calculator card holds the numbers.
        ("money", "low", None),
    ],
)
def test_the_lane_comes_from_the_catalogs_table(subject: str, effort: Any, lane: str) -> None:
    assert decided_lane(subject, effort, _POOL, strong_everyday=True) == lane


def test_a_plan_without_the_strong_models_gets_its_pools_best() -> None:
    """Free's pool has no smart model: its STEM questions go to its own maths lane,
    hard ones too; its hard everyday questions to the strong lane's model, which it has under
    its everyday name."""
    stem: list[tuple[str, Effort]] = [("maths", "low"), ("physics", "none"), ("chemistry", "high")]
    for subject, effort in stem:
        assert decided_lane(subject, effort, _FREE_POOL, math_lane=_FREE_MATHS) == ROUTING.math_free
    assert decided_lane("everyday", "high", _FREE_POOL) == ROUTING.everyday
    assert decided_lane("everyday", "none", _FREE_POOL) == ROUTING.everyday


@pytest.mark.parametrize(("pool", "chain"), [(_POOL, _PAID_MATHS), (_FREE_POOL, _FREE_MATHS)])
def test_a_stem_lane_falls_back_to_its_backup(pool: list[str], chain: tuple[str, str]) -> None:
    """DeepSeek falls back to Claude Haiku 5.5 on every plan; while the lane's breaker is open,
    or the model is gone, the turn starts on the backup."""
    lane, backup = chain
    assert decided_lane("physics", "none", pool, math_lane=chain) == lane
    assert math_backups("physics", lane, pool) == [backup]
    cooling = frozenset({lane})
    assert decided_lane("maths", "high", pool, cooling=cooling, math_lane=chain) == backup
    switched_off = [alias for alias in pool if alias != lane]
    assert decided_lane("chemistry", "low", switched_off, math_lane=chain) == backup
    assert math_backups("maths", lane, pool, frozenset({backup})) == []
    # Only STEM: a hard everyday question on DeepSeek keeps the pool's order.
    assert math_backups("everyday", lane, pool) == []


def test_a_paid_hard_turn_with_its_lanes_off_gets_the_strongest_model_left() -> None:
    """Review of #2999: with the hard lane and Claude Haiku both off, a hard turn takes the
    strongest model left."""
    pool = [alias for alias in _POOL if alias not in _PAID_MATHS]
    assert decided_lane("code", "high", pool) == "everyday-chat"
    assert decided_lane("maths", "none", pool, math_lane=_PAID_MATHS) == "everyday-chat"


@pytest.mark.asyncio
async def test_an_amharic_everyday_turn_the_read_decided_goes_to_haiku() -> None:
    """The read's everyday lane moves for Amharic too (the owner's pick, 2026-12-14)."""
    trace = begin_turn_trace("new")
    ctx = _turn("ሰላም፣ ዛሬ ምን ልበላ? ቀላል ምግብ ንገረኝ።", _read("everyday", False), model="smart-chat")
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.model == ROUTING.everyday_by_language["am"]
    # The trace says why (review of #3044), and it stays as quick as the lane it left (review 2).
    assert (trace.route or "").endswith(".language")
    assert ctx.thinking == "off"


@pytest.mark.asyncio
async def test_an_amharic_school_question_keeps_free_s_maths_lane() -> None:
    """Free's maths lane is its everyday one: a physics question is not moved for its language."""
    ctx = _turn(
        "የ 2 kg ኳስ በ 3 m/s ይጓዛል። ጉልበቱ ስንት ነው?", _read("physics", False), model=ROUTING.everyday
    )
    assert ctx.user is not None
    ctx.user.plan = "free"
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.model == ROUTING.math_free
    assert ctx.thinking == "light"


@pytest.mark.asyncio
async def test_a_hard_amharic_question_keeps_its_thinking_on_free() -> None:
    """Free's hard lane runs under the everyday name: moved for its language, a hard question
    lost its thinking (review of #3286)."""
    ctx = _turn("ሁለት ጀማሪ ወይስ አንድ ልምድ ያለው ልቅጠር?", _read("everyday", True, True))
    assert ctx.user is not None
    ctx.user.plan = "free"
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (ROUTING.everyday, "deep")


@pytest.mark.asyncio
async def test_an_amharic_photo_turn_keeps_the_photo_lane() -> None:
    """An Amharic caption under a photo stays on the photo lane (review 2 of #3044)."""
    picture = [
        {"type": "text", "text": "ይህ ምንድን ነው?"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}},
    ]
    ctx = _turn("ይህ ምንድን ነው?", _read("everyday", False), model="vision-chat")
    ctx.prompt_messages = [{"role": "user", "content": picture}]
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.model == "vision-chat"


@pytest.mark.asyncio
async def test_an_everyday_turn_tries_the_lanes_backup_before_the_rules_model() -> None:
    """Review of #2998: the rules sent "debug this crash" to DeepSeek and the read moved it to
    the everyday lane; when that lane's model fails, Claude Haiku 5.5 answers, and the
    failed model's other name is no backup after it (review of #3286)."""
    ctx = _turn("debug this crash", _read("code", False), model="smart-chat")
    ctx.fallback_models = ["everyday-chat", "free-chat"]
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.model == ROUTING.everyday
    assert ctx.fallback_models == [ROUTING.everyday_backup]


@pytest.mark.asyncio
async def test_a_stem_turn_tries_its_backup_before_the_rules_model() -> None:
    ctx = _turn(RESISTORS, _read("physics", False), model="everyday-chat")
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.model == ROUTING.math
    assert ctx.fallback_models == ["free-chat"]


def test_a_lane_never_goes_to_a_model_whose_breaker_is_open() -> None:
    lane = decided_lane("everyday", "high", _POOL, cooling=frozenset({"smart-chat"}))
    assert lane is not None and lane != "smart-chat"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cooling", "model"),
    [
        # Half-open, past its cool-down: the turn stays on it and claims its probe.
        (frozenset(), "free-chat"),
        # Still cooling: the read's lane passes it over.
        (frozenset({"free-chat"}), ROUTING.everyday),
    ],
)
async def test_a_recovering_model_is_tried_again_by_the_read_s_lane(
    cooling: frozenset[str], model: str
) -> None:
    """Natural-chat replay, 2026-11-19: one slow first token from Pro's everyday model opened
    its breaker, and the read's lane passed the half-open model over too, so no turn tried
    it again and the chat stayed on the fallback for 7 to 17 turns."""
    ctx = _turn("She is my gf", _read("everyday", False), cooling_models=cooling)
    ctx.probe_models = frozenset({"free-chat"})
    ctx.fallback_models = ["everyday-chat", "smart-chat"]
    await decide_from_the_read(ctx, _STRONG)
    assert ctx.model == model


def test_with_no_read_the_word_rules_decide() -> None:
    # The word rules give an easy problem in parts light thinking, as the read does.
    assert thinking_level(RUNNERS) == "light"
    assert thinking_level("```python\nprint(1)\n```\nwhy does this fail?") == "hard"


def test_the_maths_lane_is_no_reason_to_think() -> None:
    """With the maths lane on the strong model, the word rules still give an equation light
    thinking only: the solver checks it."""
    assert thinking_level("solve 2x + 5 = 17") == "light"
    assert thinking_level("integrate x e^x dx") == "light"


@pytest.mark.asyncio
async def test_a_hard_everyday_question_moves_to_the_strong_lane_and_thinks_deep() -> None:
    begin_turn_trace("new")
    ctx = _turn("Should we hire two juniors or one senior?", _read("everyday", True, True))
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == ("smart-chat", "deep")
    # The lane it left runs the same model, so it is no backup.
    assert ctx.fallback_models == ["free-chat"]


_TWENTY_PARTS = "A probe orbits a Kerr black hole.\n" + "\n".join(
    f"{n}. Derive quantity {n} of its orbit." for n in range(1, 21)
)


@pytest.mark.asyncio
async def test_a_question_in_more_parts_than_a_reply_holds_answers_without_thinking() -> None:
    """20 parts: thinking on all of them first took three models to the output cap with no
    answer (2026-11-18). The hard lane stays; the working is the reply."""
    ctx = _turn(_TWENTY_PARTS, _read("everyday", True, True))
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == ("smart-chat", "off")
    assert thinking_level(_TWENTY_PARTS) == "off"
    # A regenerate would think on all 20 again: it answers without thinking too.
    assert thinking_level(_TWENTY_PARTS, regenerate=True) == "off"


@pytest.mark.asyncio
async def test_going_on_after_a_cut_off_reply_writes_the_rest_without_thinking() -> None:
    """ "Continue" after the 20-part reply ran out of room thought 65 s over it again."""
    from types import SimpleNamespace

    cut = SimpleNamespace(
        role="assistant", content="**6.** The asymmetry", completion="interrupted"
    )
    rows = [SimpleNamespace(role="user", content=_TWENTY_PARTS, completion=None), cut]
    ctx = _turn("Continue", _read("physics", True, True), recent_messages=rows)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.thinking == "off"
    assert thinking_level("Weiter", resumes_cut_off=True) == "off"
    # A finished reply leaves the read's level.
    whole = [rows[0], SimpleNamespace(role="assistant", content="All 20.", completion=None)]
    ctx = _turn("Should we hire two juniors or one senior?", _read("everyday", True, True))
    ctx.recent_messages = whole
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.thinking == "deep"


def _cut_off_rows() -> list[Any]:
    cut = SimpleNamespace(
        role="assistant", content="**6.** The asymmetry", completion="interrupted"
    )
    return [SimpleNamespace(role="user", content=_TWENTY_PARTS, completion=None), cut]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "line, resumes, thinking",
    [
        # A new question after a cut (a dropped connection) thinks as any turn would.
        ("Should we hire two juniors or one senior?", None, "deep"),
        ("Should we hire two juniors or one senior?", False, "deep"),
        # Going on, in any words or language, as the read says; with no answer, the phrases.
        ("Weiter bitte", True, "off"),
        ("Continue", None, "off"),
        # The read decides over the phrases.
        ("Continue", False, "deep"),
    ],
)
async def test_only_going_on_with_a_cut_off_reply_skips_thinking(
    line: str, resumes: bool | None, thinking: str
) -> None:
    """Claude on #2496: any message after a cut-off reply lost its thinking pass."""
    read = _read("everyday", True, True).model_copy(update={"resumes": resumes})
    ctx = _turn(line, read, recent_messages=_cut_off_rows())
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.thinking == thinking


def test_the_word_rules_skip_thinking_only_for_a_resume_after_a_cut() -> None:
    from app.modules.chat.model_routing.thinking import resumes_a_cut_off_reply

    rows = _cut_off_rows()
    assert resumes_a_cut_off_reply("Continue", rows)
    assert resumes_a_cut_off_reply("keep going", rows)
    assert not resumes_a_cut_off_reply("Prove that the square root of 2 is irrational", rows)
    assert not resumes_a_cut_off_reply("Continue", rows[:1])


def test_the_read_asks_whether_the_message_goes_on_only_after_a_cut() -> None:
    from app.modules.chat.decision.decider_read import decision_fields
    from app.modules.chat.decision.lesson_questions import lesson_questions

    assert "resumes" in (lesson_questions(_cut_off_rows()) or {})
    assert lesson_questions(_cut_off_rows()[:1]) is None
    base = {
        "subject": {"choice": "everyday"},
        **{name: {"noul": 0.0} for name in ("think", "hard", "live", "asked")},
    }
    assert (decision_fields(base, has_earlier=True) or {})["resumes"] is None
    asked = {**base, "resumes": {"noul": 0.9}}
    assert (decision_fields(asked, has_earlier=True) or {})["resumes"] is True


@pytest.mark.asyncio
async def test_an_easy_question_answers_at_once() -> None:
    """E21, a packing list: the check-up thought 4.5 s on it."""
    ctx = _turn("What should I pack for Iceland?", _read("everyday", False), thinking="hard")
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (ROUTING.everyday, "light")


@pytest.mark.asyncio
async def test_stem_the_readers_missed_gets_its_lane_and_the_worked_layout() -> None:
    """P16: no reader claimed it, so it went to the everyday model with heavy thinking and
    the everyday prompt (28 s to the first word)."""
    ctx = _turn(RESISTORS, _read("physics", True), thinking="hard")
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (ROUTING.math, "light")
    assert ctx.worked is not None
    assert any("```worked" in str(m.get("content")) for m in ctx.prompt_messages)


@pytest.mark.parametrize(
    "fields",
    [
        {"verified_subject": VerifiedSolveBlock(text="x = 6", subject="math")},
        {"money": MagicMock(name="money")},
    ],
    ids=["verified", "money"],
)
@pytest.mark.asyncio
async def test_numbers_the_server_worked_keep_their_lane_and_level(fields: dict[str, Any]) -> None:
    ctx = _turn("solve 2x + 5 = 17", _read("maths", True), **fields)
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking, ctx.worked) == ("free-chat", "off", None)


@pytest.mark.asyncio
async def test_a_model_the_user_picked_keeps_it_and_takes_the_level() -> None:
    ctx = _turn("Should we hire two juniors?", _read("everyday", True, True), auto_routed=False)
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == ("free-chat", "deep")


@pytest.mark.parametrize("before", ["off", "escalate"])
@pytest.mark.asyncio
async def test_a_lesson_keeps_its_quick_steps(before: str) -> None:
    ctx = _turn(
        "next",
        _read("maths", True),
        thinking=before,
        recent_messages=[
            SimpleNamespace(role="assistant", content=_LESSON),
            SimpleNamespace(role="user", content="next"),
        ],
    )
    await decide_from_the_read(ctx, _SETTINGS)
    # The lesson's quick lane and level stay, as the word rules keep them (``route``).
    assert (ctx.model, ctx.thinking) == ("free-chat", before)


@pytest.mark.asyncio
async def test_a_regenerate_or_a_dispute_keeps_its_escalation_and_lane() -> None:
    ctx = _turn("that's wrong", _read("everyday", False), thinking="escalate")
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == ("free-chat", "escalate")


@pytest.mark.parametrize("read", [None, _read("everyday", None)], ids=["no read", "no effort"])
@pytest.mark.asyncio
async def test_with_no_answer_the_word_rules_stand(read: TurnDecision | None) -> None:
    trace = begin_turn_trace("new")
    ctx = _turn("Should we hire two juniors?", read, thinking="hard")
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == ("free-chat", "hard")
    assert trace.decision == {"decided_by": "rules"}


@pytest.mark.asyncio
async def test_the_trace_says_the_read_decided() -> None:
    trace = begin_turn_trace("new")
    ctx = _turn("Draw it", _read("chemistry", False))
    await decide_from_the_read(ctx, _SETTINGS)
    assert trace.decision is not None and trace.decision["decided_by"] == "read"
    assert (trace.decision["subject"], trace.decision["effort"]) == ("chemistry", "none")


@pytest.mark.asyncio
async def test_a_read_still_running_is_waited_for_only_when_it_could_move_the_lane() -> None:
    pending: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
    ctx = _turn("hi", None, auto_routed=False)
    ctx.live_read = pending  # type: ignore[assignment]
    await decide_from_the_read(ctx, isolated_settings(live_read_wait_seconds=5))
    assert not pending.cancelled()
    # Auto's lane could move: the turn waits as long as a search would, then the rules stand.
    ctx = _turn("hi", None)
    ctx.live_read = pending  # type: ignore[assignment]
    await decide_from_the_read(ctx, isolated_settings(live_read_wait_seconds=0.01))
    assert pending.cancelled() and ctx.model == "free-chat"


@pytest.mark.asyncio
async def test_a_photo_turn_keeps_the_model_that_reads_it() -> None:
    photo = [{"type": "text", "text": "what is this?"}, {"type": "image_url", "image_url": {}}]
    ctx = _turn("what is this?", _read("everyday", True, True), model="vision-chat")
    ctx.prompt_messages = [{"role": "user", "content": photo}]
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.model == "vision-chat"


@pytest.mark.asyncio
async def test_a_worked_layout_already_set_is_left_alone() -> None:
    layout = WorkedLayout(law_heading=False)
    ctx = _turn(RESISTORS, _read("physics", False), worked=layout)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is layout
    assert not any("```worked" in str(m.get("content")) for m in ctx.prompt_messages)


@pytest.mark.parametrize(
    "content", ["Name this compound: CH3CH2CH2OH", "Give me a practice question for grade 11"]
)
@pytest.mark.asyncio
async def test_a_digit_that_is_no_value_gets_no_worked_layout(content: str) -> None:
    """Live (2026-11-10): "Name this compound: CH3CH2CH2OH" got a Given and a Required."""
    ctx = _turn(content, _read("chemistry", False))
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is None


@pytest.mark.asyncio
async def test_a_hard_stem_problem_still_thinks() -> None:
    """Kirchhoff round two loops: the read calls it hard, and it thinks. An easy textbook
    problem in parts (the four runners) no longer does (owner, 2026-12-03)."""
    ctx = _turn(KIRCHHOFF, _read("physics", True, True))
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (ROUTING.math, "hard")


@pytest.mark.asyncio
async def test_a_low_everyday_question_thinks_on_the_everyday_model() -> None:
    ctx = _turn("How do I fix git push rejected non-fast-forward?", _read("code", True))
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (ROUTING.everyday, "hard")


@pytest.mark.parametrize(
    "fields",
    [
        {"lightweight_turn": True},
        {"user_message_content": "give me the list of the planets as valid JSON"},
    ],
    ids=["small talk", "json ask"],
)
@pytest.mark.asyncio
async def test_a_turn_whose_lane_cannot_move_never_waits_for_the_read(
    fields: dict[str, Any],
) -> None:
    """ "thanks!" waited the whole 1.2 s for a read that could change nothing (review,
    2026-11-10). The wait and the move ask one test (``_lane_may_move``)."""
    pending: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
    ctx = _turn("thanks!", None, **fields)
    ctx.live_read = pending  # type: ignore[assignment]
    await asyncio.wait_for(
        decide_from_the_read(ctx, isolated_settings(live_read_wait_seconds=5)), 0.5
    )
    assert not pending.done() and ctx.model == "free-chat"
    pending.cancel()


@pytest.mark.parametrize("late", [False, True], ids=["in time", "late"])
@pytest.mark.asyncio
async def test_a_turn_after_a_card_waits_for_the_read(late: bool) -> None:
    """ "b" went ungraded whenever the read came in after the prep: a lesson's turn never
    waited for it (review, 2026-11-14). It waits as long as the reply waits for any read;
    later than that, the system prompt's lesson steps stand."""
    loop = asyncio.get_event_loop()
    pending: asyncio.Future[Any] = loop.create_future()
    recent = [
        SimpleNamespace(role="user", content="teach me atoms"),
        SimpleNamespace(role="assistant", content=_LESSON_ONE),
    ]
    ctx = _turn("b", None, recent_messages=recent)
    ctx.live_read = pending  # type: ignore[assignment]
    read = _card_read(["b"], goes_on=True)

    def answer() -> None:
        if not pending.done():  # The reply stopped waiting, and cancelled it.
            pending.set_result(read)

    loop.call_later(0.3 if late else 0.05, answer)
    trace = begin_turn_trace("new")
    await decide_from_the_read(ctx, isolated_settings(live_read_wait_seconds=0.2))
    assert ("read.quiz_answer" in trace.prompt_rules) is not late
    if late:
        assert ctx.prompt_messages == [{"role": "user", "content": "b"}]
    else:
        assert "Exercise 1: the answer given, B (35), is right." in _note(ctx)


@pytest.mark.asyncio
async def test_a_photo_turn_never_waits_for_the_read() -> None:
    photo = [{"type": "text", "text": "what is this?"}, {"type": "image_url", "image_url": {}}]
    pending: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
    ctx = _turn("what is this?", None, model="vision-chat")
    ctx.prompt_messages = [{"role": "user", "content": photo}]
    ctx.live_read = pending  # type: ignore[assignment]
    await asyncio.wait_for(
        decide_from_the_read(ctx, isolated_settings(live_read_wait_seconds=5)), 0.5
    )
    assert not pending.done()
    pending.cancel()


_PYTHON_ASK = "Do you mean Python the programming language, or the snake? 🐍"
_OUTLINE = (
    "Here's how we could learn Python:\n\n1. Variables\n2. Loops\n3. Functions\n\n"
    "Where would you like to start?"
)


def _follow_read(follow: str, subject: str = "everyday") -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": subject, "think": False, "follow": follow}
    )


def _follow_turn(content: str, read: TurnDecision, **fields: Any) -> StreamContext:
    ctx = _turn(content, read, **fields)
    ctx.prompt_messages = [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "is python hard?"},
        {"role": "assistant", "content": _PYTHON_ASK},
        {"role": "user", "content": content},
    ]
    return ctx


@pytest.mark.parametrize(
    ("follow", "subject", "note"),
    [
        # Pro phone test (2026-11-11): Claude Haiku asked "the language" back on every try,
        # and "Top 5 in Ethiopia" after the world's top universities.
        ("answer", "everyday", FOLLOW_NOTES["answer"]),
        ("change", "everyday", FOLLOW_NOTES["change"]),
        ("answer", "code", FOLLOW_NOTES["answer"]),
        # A new question: nothing to say.
        ("none", "everyday", None),
        # A texted reply to the last one, each kind its own (owner, 2026-11-21): "wdym" was
        # told nothing and asked back what "what do you mean" meant.
        ("explain", "everyday", FOLLOW_NOTES["explain"]),
        ("more", "everyday", FOLLOW_NOTES["more"]),
        ("accept", "everyday", FOLLOW_NOTES["accept"]),
        ("decline", "everyday", FOLLOW_NOTES["decline"]),
        ("pick", "everyday", FOLLOW_NOTES["pick"]),
        ("react", "everyday", FOLLOW_NOTES["react"]),
        # Every subject: "and b?" was read as a change in physics and told nothing
        # (2026-11-18). A calculation laid out or worked by a server path gets none (below).
        ("change", "maths", FOLLOW_NOTES["change"]),
        ("answer", "physics", FOLLOW_NOTES["answer"]),
        ("change", "money", FOLLOW_NOTES["change"]),
        # "Give me a similar one" (physics QA round 2): a practice card, in a school subject;
        # any other "another one" is a change.
        ("practice", "physics", FOLLOW_NOTES["practice"]),
        ("practice", "maths", FOLLOW_NOTES["practice"]),
        ("practice", "everyday", FOLLOW_NOTES["change"]),
    ],
)
@pytest.mark.asyncio
async def test_the_read_says_how_the_message_leans_on_the_conversation(
    follow: str, subject: str, note: str | None
) -> None:
    trace = begin_turn_trace("new")
    ctx = _follow_turn("the language", _follow_read(follow, subject))
    await decide_from_the_read(ctx, _SETTINGS)
    notes = [m["content"] for m in ctx.prompt_messages if m["content"] in FOLLOW_NOTES.values()]
    assert notes == ([note] if note else [])
    if note:
        # Beside the message, after the history: a small model follows the nearest note.
        assert ctx.prompt_messages[-2:] == [
            {"role": "system", "content": note},
            {"role": "user", "content": "the language"},
        ]
        assert f"read.follow_{follow}" in trace.prompt_rules
    else:
        assert not any(rule.startswith("read.follow") for rule in trace.prompt_rules)


@pytest.mark.parametrize(
    "fields",
    [
        {"after_card": True},
        {"recent_messages": [SimpleNamespace(role="assistant", content=_LESSON)]},
        # Numbers a server path worked are the reply's to present (review, 2026-11-11).
        {"verified_subject": VerifiedSolveBlock(text="x = 6", subject="math")},
        {"money": MagicMock(name="money")},
        {
            "recent_messages": [
                SimpleNamespace(role="user", content="teach me python"),
                SimpleNamespace(role="assistant", content=_OUTLINE),
            ]
        },
        # A calculation the subject readers gave the ```worked contract: the block lays it
        # out, whatever the read calls the subject (review, 2026-11-11).
        {"worked": WorkedLayout()},
    ],
    ids=["clarify card", "lesson", "verified", "money", "outline", "worked"],
)
@pytest.mark.asyncio
async def test_a_turn_that_reads_its_reply_its_own_way_gets_no_follow_note(
    fields: dict[str, Any],
) -> None:
    """A card's picks, a lesson's answer and an outline's pick have their own notes, and a
    server path's numbers their own reply."""
    ctx = _follow_turn("variables", _follow_read("answer"), **fields)
    await decide_from_the_read(ctx, _SETTINGS)
    assert not any(m["content"] in FOLLOW_NOTES.values() for m in ctx.prompt_messages)


_DESCRIBED = f"{SHOW_IT_NOTE} {SHOW_IT_DRAW_NOTE}"


@pytest.mark.parametrize(
    ("picture", "fields", "note"),
    [
        # Physics' rules ask the reply to describe its scene: the note says to write it.
        ("diagram", {}, _DESCRIBED),
        # A solve worked the problem again for its picture: the request still gets its note,
        # never the working again ("Small correction: using g = 9.81 …", QA 2026-11-22).
        (
            "diagram",
            {"verified_subject": VerifiedSolveBlock(text="x = 6", subject="math")},
            f"{_DESCRIBED} {SHOW_IT_CARD_NOTE}",
        ),
        ("molecule", {}, SHOW_IT_NOTE),
        # A photo of it is no picture the app draws.
        ("photo", {}, None),
    ],
)
@pytest.mark.asyncio
async def test_a_request_to_see_the_problem_is_told_the_app_draws_it(
    picture: str, fields: dict[str, Any], note: str | None
) -> None:
    """ "can u show me a picture" after a homework answer was asked back "Sure! What would
    you like to see?" or told the model cannot make images (QA round, 2026-11-22)."""
    read = TurnDecision.model_validate(
        {"live": False, "subject": "physics", "think": False, "follow": "draw", "picture": picture}
    )
    ctx = _follow_turn("can u show me a picture", read, **fields)
    await decide_from_the_read(ctx, _SETTINGS)
    notes = [
        m["content"]
        for m in ctx.prompt_messages
        if str(m["content"]).startswith((SHOW_IT_NOTE, SHOWN_IT_NOTE))
    ]
    assert notes == ([note] if note else [])


@pytest.mark.asyncio
async def test_a_request_to_see_the_problem_in_a_lesson_is_told_too() -> None:
    """A homework reply under a lesson heading took every follow note away (review)."""
    read = TurnDecision.model_validate(
        {
            "live": False,
            "subject": "chemistry",
            "think": False,
            "follow": "draw",
            "picture": "molecule",
        }
    )
    lesson = [SimpleNamespace(role="assistant", content=_LESSON)]
    ctx = _follow_turn("can u show me a picture", read, recent_messages=lesson)
    await decide_from_the_read(ctx, _SETTINGS)
    assert any(m["content"] == SHOW_IT_NOTE for m in ctx.prompt_messages)
    assert DRAWN_PICTURE_NOTE not in [m["content"] for m in ctx.prompt_messages]


_SEVEN_X = "Translate the algebraic expression 7x in different word phrases."


@pytest.mark.asyncio
async def test_a_message_that_works_nothing_out_loses_the_readers_layout() -> None:
    """Phone, 2026-11-13: its 7 gave it the ```worked contract, and the reply came under a
    Given and a Required, "phrases" set as a symbol. The read says it works nothing out."""
    trace = begin_turn_trace("new")
    ctx = _turn(_SEVEN_X, _read("maths", False, work=False), worked=WorkedLayout())
    ctx.prompt_messages = with_worked_contract(ctx.prompt_messages)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is None
    assert not any("```worked" in str(m.get("content")) for m in ctx.prompt_messages)
    assert "read.not_worked" in trace.prompt_rules
    assert trace.decision is not None and trace.decision["work"] == "no"


@pytest.mark.parametrize(
    "line",
    [
        # 500-turn chat test (2026-12-03): each was read money and came under a Given and a
        # Required (daniel#11, #159; daniel#12: "why does it look like a homework problem").
        "damn ok. so how much should we save each month to have like 20k in 2 years",
        "perfect. ok last money thing, if i put an extra 100 on the credit card each month (so "
        "500) how much sooner is it paid off vs 400",
    ],
)
@pytest.mark.asyncio
async def test_the_users_own_money_is_answered_plainly(line: str) -> None:
    """A message the read calls money: no worked layout, the numbers in a plain answer,
    whatever the readers gave it for its numbers."""
    trace = begin_turn_trace("new")
    ctx = _turn(line, _read("money", False, work=True), worked=WorkedLayout())
    ctx.prompt_messages = with_worked_contract(ctx.prompt_messages)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is None
    assert not any("```worked" in str(m.get("content")) for m in ctx.prompt_messages)
    assert "read.not_worked" in trace.prompt_rules


@pytest.mark.asyncio
async def test_a_calculation_the_read_calls_work_keeps_the_readers_layout() -> None:
    layout = WorkedLayout()
    ctx = _turn("Solve 3x + 7 = 22.", _read("maths", False, work=True), worked=layout)
    ctx.prompt_messages = with_worked_contract(ctx.prompt_messages)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is layout
    assert any("```worked" in str(m.get("content")) for m in ctx.prompt_messages)


@pytest.mark.parametrize(("work", "laid_out"), [(True, True), (False, False), (None, True)])
@pytest.mark.asyncio
async def test_stem_the_readers_missed_is_laid_out_as_the_read_says(
    work: bool | None, laid_out: bool
) -> None:
    """With no word on the work (the text read's), the rules' value test decides."""
    ctx = _turn(RESISTORS, _read("physics", False, work=work))
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.worked is not None) is laid_out


@pytest.mark.asyncio
async def test_a_question_a_subject_declined_keeps_the_layout_its_readers_gave() -> None:
    """Its readers read it: one with no answer as written ("a -5 Ω resistor") was given no
    ```worked block, whose contract would have the model work the value out (live round,
    2026-11-14), and the read does not add one."""
    ctx = _turn(
        "A 10 V battery is connected across a -5 Ω resistor. What current flows?",
        _read("physics", False, work=True),
        solver_unverified=True,
        unverified_subject="physics",
    )
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is None
    assert not any("```worked" in str(m.get("content")) for m in ctx.prompt_messages)


@pytest.mark.asyncio
async def test_a_regenerate_waits_for_the_read_when_its_layout_is_at_stake() -> None:
    """Its lane and escalation stay, but the 7x question regenerated must not come back under
    a Given and a Required because the read was still on its way."""
    loop = asyncio.get_event_loop()
    pending: asyncio.Future[Any] = loop.create_future()
    ctx = _turn(_SEVEN_X, None, thinking="escalate", worked=WorkedLayout())
    ctx.prompt_messages = with_worked_contract(ctx.prompt_messages)
    ctx.live_read = pending  # type: ignore[assignment]
    loop.call_later(0.01, pending.set_result, _read("maths", False, work=False))
    await decide_from_the_read(ctx, isolated_settings(live_read_wait_seconds=1))
    assert (ctx.worked, ctx.thinking, ctx.model) == (None, "escalate", "free-chat")


@pytest.mark.parametrize("content", ["2", "42"])
@pytest.mark.asyncio
async def test_the_reads_work_never_adds_a_layout_the_rules_would_not(content: str) -> None:
    """A lesson's pick or a quiz answer stays plain, whatever the read says of it."""
    ctx = _turn(content, _read("maths", False, work=True))
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is None


@pytest.mark.asyncio
async def test_an_answer_names_the_question_it_answers() -> None:
    """ "To eat", a guess at "Why do cats purr?", got Oakland restaurants (2026-11-15): a word
    rule read food in it. Named the question it answers, it was the cat guess on 5 of 5; the
    recommendation hint stays for an answer that asks for one."""
    asked = "Here's a random one: **Why do cats purr?** 🐱\n\nTake a guess, or I'll explain."
    ctx = _follow_turn(
        "To eat",
        _follow_read("answer"),
        recent_messages=[SimpleNamespace(role="assistant", content=asked)],
    )
    ctx.prompt_messages.insert(
        -1, {"role": "system", "content": f"memory\n\n{ADVICE_PERSONALIZE_HINT}\n\nnotes"}
    )
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.prompt_messages[-2]["content"] == (
        f'{FOLLOW_NOTES["answer"]} Your question it answers: "Why do cats purr?"'
    )
    assert any(ADVICE_PERSONALIZE_HINT in m["content"] for m in ctx.prompt_messages)


@pytest.mark.parametrize(
    ("pick", "quoted"),
    [
        # The pick note names the reply before last's question: the last reply's would
        # point the other way (live, 2026-11-15: "Is it A or B?" got "my last question was
        # 'Want another round?'" on 3 of 3 with it).
        ('Your reply before last asked "Which country gifted it?" with', False),
        # The same question as the last reply's: quoted beside it.
        ('Your last reply asked "Want another round?" with', True),
    ],
)
@pytest.mark.asyncio
async def test_an_answer_quotes_no_question_a_pick_note_contradicts(
    pick: str, quoted: bool
) -> None:
    from app.modules.chat.prompt_constants.list_reference import OPTION_PICK_MARK

    ctx = _follow_turn(
        "Is it A or B?",
        _follow_read("answer"),
        recent_messages=[SimpleNamespace(role="assistant", content="Want another round?")],
    )
    ctx.prompt_messages.insert(-1, {"role": "system", "content": f"{pick} … {OPTION_PICK_MARK}"})
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.prompt_messages[-2]["content"] == FOLLOW_NOTES["answer"] + (
        ' Your question it answers: "Want another round?"' if quoted else ""
    )


# The owner's chat (2026-11-14): Lesson 2 ended on this card, and "1.2 times 10 to the 24?"
# came back laid out Given to Answer, then "you're asking how that compares to the card?".
_MOLES_LESSON = (
    "### Lesson 2: Moles and particles\n\n### 1. Counting particles\n\n$$N = n \\times N_A$$\n\n"
    "### Your turn\n\n```quiz\n"
    '{"label": "Exercise 2", "question": "How many molecules are in 2 mol of water?", '
    '"options": ["6.02 × 10²³", "1.204 × 10²⁴", "2 × 10²³"], "answer": 1, '
    '"explanation": "2 × 6.02 × 10²³."}\n```'
)
_AFTER_CARD = [
    SimpleNamespace(role="user", content="2 mol. continue"),
    SimpleNamespace(role="assistant", content=_MOLES_LESSON),
]


def _card_read(
    picks: list[str] | None,
    *,
    goes_on: bool | None = None,
    follow: str = "answer",
    answers: bool | None = None,
    unplaced: bool | None = None,
) -> TurnDecision:
    """The read after cards; ``answers`` defaults to whether a pick names an option."""
    if answers is None and picks is not None:
        answers = any(pick != "none" for pick in picks)
    return TurnDecision.model_validate(
        {
            "live": False,
            "subject": "chemistry",
            "think": False,
            "follow": follow,
            "work": True,
            "card_picks": picks,
            "answers": answers,
            "unplaced": unplaced,
            "goes_on": goes_on,
        }
    )


def _note(ctx: StreamContext) -> str:
    return str(ctx.prompt_messages[-2]["content"])


@pytest.mark.parametrize(
    ("content", "pick", "verdict"),
    [
        # "b", "the second one", "is it 1.204 x 10^24", "B": the read names option B. The
        # verdict names it by its letter, as the learner counts it, and its words (kebede#36).
        ("b", "b", "Exercise 2: the answer given, B (1.204 × 10²⁴), is right."),
        ("the second one", "b", "Exercise 2: the answer given, B (1.204 × 10²⁴), is right."),
        (
            "a",
            "a",
            "Exercise 2: the answer given, A (6.02 × 10²³), is wrong; the right answer is B "
            "(1.204 × 10²⁴).",
        ),
        (
            "is it 2 × 10^23",
            "c",
            "Exercise 2: the answer given, C (2 × 10²³), is wrong; the right answer is B (1.204",
        ),
        # A value none of the options is: the reply judges whether it means the right one.
        (
            "1.2 times 10 to the 24?",
            "other",
            "Exercise 2: the answer given is none of the options; the right answer is B "
            "(1.204 × 10²⁴).",
        ),
    ],
)
@pytest.mark.parametrize("readers_layout", [False, True], ids=["read's layout", "readers' layout"])
@pytest.mark.asyncio
async def test_an_answer_to_the_card_is_graded_by_the_server(
    content: str, pick: str, verdict: str, readers_layout: bool
) -> None:
    """Told only the right answer's words, the reply graded "b" for B wrong and "a" right, and
    read "the second one" as the third option (review, 2026-11-14)."""
    trace = begin_turn_trace("new")
    fields: dict[str, Any] = {"recent_messages": _AFTER_CARD}
    if readers_layout:
        fields["worked"] = WorkedLayout()
    ctx = _turn(content, _card_read([pick]), **fields)
    if readers_layout:
        ctx.prompt_messages = with_worked_contract(ctx.prompt_messages)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is None
    assert not any("```worked" in str(m.get("content")) for m in ctx.prompt_messages)
    assert verdict in _note(ctx)
    assert "they chose" not in _note(ctx) and "(B)" not in _note(ctx)
    assert ctx.prompt_messages[-1] == {"role": "user", "content": content}
    assert "read.quiz_answer" in trace.prompt_rules
    # Lesson 2's card answered: Lesson 3 comes next, once the answer is right. A wrong pick
    # tries the idea again first ("172.16.8.224?" was followed by Lesson 3 at once, daniel#27,
    # and "b" by Lesson 4, aisha#4; 2026-12-03); a value none of the options is, the reply
    # judges.
    wrong = pick in ("a", "c")
    expected = lesson_retry_contract(2) if wrong else lesson_next_contract(2)
    if pick == "other":
        expected = lesson_judge_contract(2)
    assert any(m["content"] == expected for m in ctx.prompt_messages)
    assert ("read.lesson_retry" in trace.prompt_rules) is wrong


_SQL_LESSON = (
    "### Lesson 1: Selecting data with SELECT\n\n### 1. Pick the columns\n\n"
    "```sql\nSELECT first_name FROM students;\n```\n\n"
    "### 2. Sort the rows\n\n`ORDER BY first_name ASC` sorts names A to Z.\n\n"
    "### Your turn\n\n```quiz\n"
    '{"label": "Exercise 1", "question": "What does this query return?", '
    '"code": "SELECT first_name FROM students WHERE score >= 90 ORDER BY first_name;", '
    '"options": ["The highest scores, high to low", "First names scoring 90 or more, A to Z", '
    '"Every student, unsorted"], "answer": 1}\n```\n\n'
    "Next: filtering with WHERE."
)


@pytest.mark.parametrize(
    ("subject", "server_has_word", "rule"),
    [
        # A card the app checked: graded wrong, the retry contract.
        ("everyday", True, "read.lesson_retry"),
        # A code card the app cannot work out (the QA chat's own): the card's note grades it,
        # and the judge contract's wrong branch is the same retry.
        ("code", False, "read.lesson_judge"),
    ],
)
@pytest.mark.asyncio
async def test_a_wrong_answer_to_a_lessons_card_gets_the_fix_and_a_fresh_card_only(
    monkeypatch: pytest.MonkeyPatch, subject: str, server_has_word: bool, rule: str
) -> None:
    """A wrong pick on a SQL lesson's card came back as the whole lesson again, its sections
    and code under its title: 7 s and about 15,000 tokens (QA chat, 2026-12-13). The contract
    beside the answer asks a tutor's retry: "Not quite", why with the right answer, then the
    title and one fresh card on the same idea, and the lesson is not taught again."""
    if not server_has_word:

        async def no_word(cards: list[Any], _settings: Any) -> list[Verdict | None]:
            return [None for _ in cards]

        monkeypatch.setattr(card_grading, "server_verdicts", no_word)
    trace = begin_turn_trace("new")
    content = "The highest scores, high to low"
    recent = [
        SimpleNamespace(role="user", content="teach me SQL"),
        SimpleNamespace(role="assistant", content=_SQL_LESSON),
    ]
    read = _card_read(["a"]).model_copy(update={"subject": subject})
    ctx = _turn(content, read, recent_messages=recent)
    await decide_from_the_read(ctx, _SETTINGS)
    assert rule in trace.prompt_rules
    assert "read.lesson_next" not in trace.prompt_rules
    assert prompt_lesson_layout(ctx.prompt_messages) == "retry"
    notes = "\n".join(str(m["content"]) for m in ctx.prompt_messages[:-1])
    contract = (
        lesson_retry_contract(1) if server_has_word else lesson_judge_contract(1, unchecked=True)
    )
    assert contract in notes
    # The fix and a fresh card: the title kept so the chat reads the lesson on, its card new.
    assert '"Not quite"' in contract and "what the right answer is" in contract
    assert "`### Lesson 1: <its topic>`" in contract and "### Your turn" in contract
    # Never the lesson again: no sections, no example, nothing new and no next lesson yet.
    assert "Do not teach the lesson again" in contract
    assert "in other words" not in contract and "fresh tiny example" not in contract
    assert "Lesson 2 comes once they get one right" in contract
    # The verdict names the wrong pick against the right option (or the card's answer).
    assert "A (The highest scores, high to low), is" in notes
    assert ctx.prompt_messages[-1] == {"role": "user", "content": content}


@pytest.mark.parametrize(
    ("picks", "follow"),
    [
        # A new question after the card answers none of it, and is worked as any question is.
        (["none"], "solve"),
        (["none"], "none"),
        # No read of the cards (late, or the text read): the rules stand.
        (None, "answer"),
    ],
    ids=["new question", "no option named", "cards unread"],
)
@pytest.mark.asyncio
async def test_a_message_that_answers_no_card_keeps_its_worked_layout(
    picks: list[str] | None, follow: str
) -> None:
    trace = begin_turn_trace("new")
    content = "How many molecules are in 3 mol of carbon dioxide?"
    ctx = _turn(content, _card_read(picks, follow=follow), recent_messages=_AFTER_CARD)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is not None
    assert "read.quiz_answer" not in trace.prompt_rules


@pytest.mark.asyncio
async def test_each_card_of_a_set_gets_its_own_verdict() -> None:
    cards = "\n\n".join(
        "```quiz\n"
        f'{{"label": "Mixed {n}", "question": "Q{n}?", "options": ["x", "y", "z"], "answer": {n % 3}}}'
        "\n```"
        for n in range(1, 4)
    )
    recent = [SimpleNamespace(role="assistant", content=f"A mixed set.\n\n{cards}")]
    ctx = _turn("y, z, x", _card_read(["b", "none", "a"], unplaced=False), recent_messages=recent)
    await decide_from_the_read(ctx, _SETTINGS)
    note = _note(ctx)
    assert "Mixed 1: the answer given, B (y), is right." in note
    assert "Mixed 3: the answer given, A (x), is right." in note
    assert "Mixed 2" not in note


def _mixed_set(options: str = '["x", "y", "z"]') -> list[Any]:
    cards = "\n\n".join(
        "```quiz\n"
        f'{{"label": "Mixed {n}", "question": "Q{n}?", "options": {options}, "answer": {n % 3}}}'
        "\n```"
        for n in range(1, 4)
    )
    return [SimpleNamespace(role="assistant", content=f"A mixed set.\n\n{cards}")]


@pytest.mark.asyncio
async def test_one_answer_that_could_be_any_cards_is_asked_about_first() -> None:
    """A lone "B" after three cards was graded against each of them (review, 2026-11-14):
    the reply asks which question it answers, grades nothing and starts nothing."""
    trace = begin_turn_trace("new")
    read = _card_read(["b", "b", "b"], unplaced=True)
    ctx = _turn("B", read, recent_messages=_mixed_set())
    await decide_from_the_read(ctx, _SETTINGS)
    assert _note(ctx) == QUIZ_WHICH_NOTE
    assert "read.quiz_which" in trace.prompt_rules
    assert "read.quiz_answer" not in trace.prompt_rules


@pytest.mark.asyncio
async def test_one_answer_the_read_places_on_one_card_is_graded() -> None:
    """ "Q2: B" names its card; and one answer only one card takes is that card's."""
    for picks, unplaced in ((["none", "b", "none"], False), (["none", "b", "none"], True)):
        trace = begin_turn_trace("new")
        ctx = _turn("Q2: B", _card_read(picks, unplaced=unplaced), recent_messages=_mixed_set())
        await decide_from_the_read(ctx, _SETTINGS)
        assert "Mixed 2: the answer given, B (y), is wrong; the right answer is C (z)." in _note(
            ctx
        )
        assert "read.quiz_which" not in trace.prompt_rules


@pytest.mark.parametrize(
    ("content", "pick", "verdict"),
    [
        # Blood types O, AB, A, B: "A" is the type A, not the letter A (O) (review, 2026-11-14).
        ("A", "a", "Mixed 1: the answer given, A, is wrong; the right answer is AB."),
        ("a.", "other", "Mixed 1: the answer given, A, is wrong; the right answer is AB."),
        # No option's words are the whole message: the read's letter stands.
        ("is it A?", "a", "Mixed 1: the answer given, O, is wrong; the right answer is AB."),
        # The options are letters: "b" on this card is the type B, and each goes by its words.
        ("b", "b", "Mixed 1: the answer given, B, is wrong; the right answer is AB."),
        ("B, the second one", "b", "Mixed 1: the answer given, AB, is right."),
    ],
)
@pytest.mark.asyncio
async def test_an_options_own_words_beat_its_letter(content: str, pick: str, verdict: str) -> None:
    card = (
        "```quiz\n"
        '{"label": "Mixed 1", "question": "Universal recipient?", "options": ["O", "AB", "A", '
        '"B"], "answer": 1}\n```'
    )
    recent = [SimpleNamespace(role="assistant", content=f"One more.\n\n{card}")]
    ctx = _turn(content, _card_read([pick]), recent_messages=recent)
    await decide_from_the_read(ctx, _SETTINGS)
    assert verdict in _note(ctx)


@pytest.mark.parametrize(
    ("follow", "laid_out"),
    [
        # "is it 35 or 52?" replies to the card and answers nothing: talked through. It came
        # back Given to Answer on every try (review, 2026-11-14).
        ("answer", False),
        # A new problem asked after the card stands alone, and keeps its layout.
        ("none", True),
        ("solve", True),
    ],
)
@pytest.mark.asyncio
async def test_a_reply_to_the_card_that_answers_nothing_is_not_laid_out(
    follow: str, laid_out: bool
) -> None:
    read = _card_read(["none"], answers=False, goes_on=False, follow=follow)
    ctx = _turn("is it 35 or 52?", read, recent_messages=_AFTER_CARD, worked=WorkedLayout())
    ctx.prompt_messages = with_worked_contract(ctx.prompt_messages)
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.worked is not None) is laid_out
    assert any("```worked" in str(m.get("content")) for m in ctx.prompt_messages) is laid_out


@pytest.mark.parametrize("lesson", [False, True], ids=["cards", "lesson"])
@pytest.mark.asyncio
async def test_a_question_that_names_an_option_is_not_graded(lesson: bool) -> None:
    """ "can you explain why 18 is wrong" names option C as plainly as "18" does; graded, the
    next lesson followed it (review, 2026-11-14). The read says it gives no answer."""
    trace = begin_turn_trace("new")
    content = "can you explain why 18 is wrong"
    card = _LESSON_ONE.split("### Your turn")[1]
    recent = [SimpleNamespace(role="assistant", content=_LESSON_ONE if lesson else card)]
    ctx = _turn(content, _card_read(["c"], answers=False, goes_on=True), recent_messages=recent)
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.quiz_answer" not in trace.prompt_rules
    assert "read.lesson_next" not in trace.prompt_rules
    aside = any(m["content"] == LESSON_ASIDE_NOTE for m in ctx.prompt_messages)
    assert aside is lesson


_LESSON_ONE = (
    "### Lesson 1: Atoms\n\n### 1. The idea\n\nProtons and neutrons make the nucleus.\n\n"
    "### Your turn\n\n```quiz\n"
    '{"label": "Exercise 1", "question": "17 protons and 18 neutrons: mass number?", '
    '"options": ["17", "35", "18"], "answer": 1}\n```\n\n'
    "Want to try a harder one, or move on to ions?"
)


@pytest.mark.parametrize(
    ("content", "picks", "goes_on", "next_lesson", "graded"),
    [
        ("woah thats a lot lol. ok is it 35?", ["b"], True, True, True),
        ("ok next", ["none"], True, True, False),
        # A pick among the choices the reply offered, or a yes to another offer: neither
        # (review, 2026-11-14: "the first one" was graded "Correct!" and Lesson 2 followed).
        ("the first one", ["none"], False, False, False),
        ("yes", ["none"], False, False, False),
        # A question of its own after the lesson is answered as itself.
        ("why is the electron not in the nucleus?", ["none"], False, False, False),
        # The lesson just above, asked for again, is pointed to, never taught on.
        ("lets start with lesson 1", ["none"], True, False, False),
        # No read of the cards: the system prompt's steps stand.
        ("yes", None, None, False, False),
        # A question between two answers names none and goes on with nothing.
        ("is it 35 or 52?", ["none"], False, False, False),
    ],
)
@pytest.mark.asyncio
async def test_only_an_answer_or_a_go_on_gets_the_next_lesson(
    content: str, picks: list[str] | None, goes_on: bool | None, next_lesson: bool, graded: bool
) -> None:
    trace = begin_turn_trace("new")
    recent = [
        SimpleNamespace(role="user", content="teach me atoms"),
        SimpleNamespace(role="assistant", content=_LESSON_ONE),
    ]
    ctx = _turn(content, _card_read(picks, goes_on=goes_on), recent_messages=recent)
    await decide_from_the_read(ctx, _SETTINGS)
    contract = lesson_next_contract(1)
    assert any(m["content"] == contract for m in ctx.prompt_messages) is next_lesson
    assert ("read.lesson_next" in trace.prompt_rules) is next_lesson
    assert prompt_lesson_layout(ctx.prompt_messages) == ("next" if next_lesson else None)
    assert ("read.quiz_answer" in trace.prompt_rules) is graded
    # What the read says is no answer and no go-on gets the aside note: do that instead.
    aside = goes_on is False and content != "lets start with lesson 1"
    assert any(m["content"] == LESSON_ASIDE_NOTE for m in ctx.prompt_messages) is aside
    assert ctx.prompt_messages[-1] == {"role": "user", "content": content}


@pytest.mark.asyncio
async def test_a_regenerate_grades_the_card_the_message_answered() -> None:
    """Lesson 1's card, "b", then a regenerate of Lesson 2: the pick is Lesson 1's, graded
    against its options, and Lesson 2 is asked for again, never Lesson 3 (review of #2456)."""
    from uuid import uuid4

    from app.modules.chat.turn_prep.context import RegenerateBackup

    redone = SimpleNamespace(
        id=uuid4(),
        role="assistant",
        content=_LESSON_ONE.replace("Lesson 1: Atoms", "Lesson 2: Ions")
        .replace('"17", "35", "18"', '"Na+", "Cl+", "Mg-"')
        .replace("Exercise 1", "Exercise 2"),
    )
    recent = [
        SimpleNamespace(id=uuid4(), role="user", content="teach me atoms"),
        SimpleNamespace(id=uuid4(), role="assistant", content=_LESSON_ONE),
        SimpleNamespace(id=uuid4(), role="user", content="b"),
        redone,
    ]
    trace = begin_turn_trace("new")
    ctx = _turn("b", _card_read(["b"], goes_on=True), recent_messages=recent)
    ctx.regenerate_backup = RegenerateBackup(
        content=redone.content, model=None, message_id=redone.id
    )
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.quiz_answer" in trace.prompt_rules
    assert "35" in _note(ctx) and "Na+" not in _note(ctx)
    assert any(m["content"] == lesson_next_contract(1) for m in ctx.prompt_messages)
    assert not any(m["content"] == lesson_next_contract(2) for m in ctx.prompt_messages)


@pytest.mark.asyncio
async def test_a_word_lesson_is_followed_by_more_words() -> None:
    """Owner, 2026-11-15: after ten idioms, "ok" gave Lesson 2 as three sections named for
    themes ("Money idioms") whose examples held no idiom. The next lesson keeps the words
    shape when the last lesson taught words, and stays a concept lesson otherwise."""
    idioms = (
        "### Lesson 1: Idioms\n\n"
        + "\n\n".join(
            f"### {n}. Phrase {n}\n\n**Meaning:** m{n}\n\n**Example:** e{n}" for n in range(1, 4)
        )
        + '\n\n### Your turn\n\n```quiz\n{"question": "q?", "options": ["a", "b"], "answer": 0}\n```'
    )
    for lesson, words in ((idioms, True), (_LESSON_ONE, False)):
        recent = [SimpleNamespace(role="assistant", content=lesson)]
        ctx = _turn("ok", _card_read(["none"], goes_on=True), recent_messages=recent)
        await decide_from_the_read(ctx, _SETTINGS)
        expected = lesson_next_contract(1, words=words)
        assert any(m["content"] == expected for m in ctx.prompt_messages)


@pytest.mark.parametrize(("follow", "kept"), [("accept", True), ("react", False), ("more", False)])
@pytest.mark.asyncio
async def test_the_word_rules_yes_stays_only_where_the_read_hears_one(
    follow: str, kept: bool
) -> None:
    """ "pls" after a reply that offered nothing asks for more: told "Carry out that offer now"
    by the word rules, the reply redid its last answer (100 texted chats, 2026-11-21)."""
    from app.modules.chat.prompt_constants import CONFIRM_FOLLOW_THROUGH_HINT

    begin_turn_trace("new")
    ctx = _follow_turn("pls", _follow_read(follow, "everyday"))
    ctx.prompt_messages = [
        {"role": "system", "content": f"Rules.\n\n{CONFIRM_FOLLOW_THROUGH_HINT}\n\nMore rules."},
        *ctx.prompt_messages,
    ]
    await decide_from_the_read(ctx, _SETTINGS)
    system = " ".join(m["content"] for m in ctx.prompt_messages if m["role"] == "system")
    assert (CONFIRM_FOLLOW_THROUGH_HINT in system) is kept
    assert "Rules." in system and "More rules." in system


@pytest.mark.parametrize("follow", ["explain", "more"])
@pytest.mark.asyncio
async def test_a_follow_up_asking_it_explained_is_talked_through_not_laid_out(follow: str) -> None:
    """QA (2026-11-22): "explain it simpler pls" after a circumference got the same worked
    layout again, 96% the same reply. The model explains it; no ```worked block, no instant
    reply."""
    layout = WorkedLayout(law_heading=False)
    ctx = _follow_turn("explain it simpler pls", _follow_read(follow, "maths"), worked=layout)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is None
    assert FOLLOW_NOTES[follow] in [m["content"] for m in ctx.prompt_messages]


@pytest.mark.asyncio
async def test_a_practice_request_is_no_worked_layout() -> None:
    """Physics QA round 2 (2026-12-02): "give me a similar one to practise" got the new problem
    worked out whole, Given to the card. A practice card leaves it to the student."""
    layout = WorkedLayout(law_heading=False)
    ctx = _follow_turn("give me a similar one", _follow_read("practice", "physics"), worked=layout)
    # The earlier problem solved again beside it: the practice note still goes on.
    ctx.verified_subject = MagicMock(subject="physics")
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.worked is None
    assert FOLLOW_NOTES["practice"] in [m["content"] for m in ctx.prompt_messages]
    assert ctx.practising


@pytest.mark.asyncio
async def test_a_yes_to_the_offer_is_told_the_problem_it_practises() -> None:
    """Owner, 2026-12-07: "Yes" to the offer after "convert 777777 m to cm" got an integral,
    the memory's "Learning Integral" lesson, told only "the latest problem a reply worked"."""
    recent = [
        SimpleNamespace(role="user", content="convert 777777 m to cm"),
        SimpleNamespace(
            role="assistant",
            content="```answer\nverified: true\n77777700\\ \\mathrm{cm}\n```\n\n"
            "Want to try a similar problem?\n",
        ),
    ]
    ctx = _follow_turn("Yes", _follow_read("practice", "maths"), recent_messages=recent)
    await decide_from_the_read(ctx, _SETTINGS)
    named = PRACTISED_PROBLEM_NOTE.format(problem="convert 777777 m to cm")
    assert ctx.prompt_messages[-2] == {
        "role": "system",
        "content": f"{FOLLOW_NOTES['practice']} {named}",
    }


@pytest.mark.asyncio
async def test_practice_in_a_lesson_is_the_lessons_own() -> None:
    """Review of #2836: mid-lesson "another one like that" read as practice set the reply as
    a plain question, cutting the lesson's title and its Check answer."""
    ctx = _follow_turn(
        "give me another one like that",
        _follow_read("practice", "maths"),
        recent_messages=[SimpleNamespace(role="assistant", content=_LESSON)],
    )
    await decide_from_the_read(ctx, _SETTINGS)
    assert not ctx.practising


@pytest.mark.asyncio
async def test_an_answer_to_a_question_set_as_text_gets_the_servers_key() -> None:
    """aisha#140 (2026-12-03): an open-ended quiz question set as text, then a wrong answer
    passed as right. The read's "answer" puts the server's result beside the message."""
    question = (
        "Here's a harder one.\n\n**Question 2:** Evaluate the integral "
        "$\\int \\frac{3x + 5}{(x+1)(x-2)}\\,dx$ using partial fraction decomposition."
    )
    answer = "answer: (2/3)ln|x+1| + (11/3)ln|x-2| + C"
    read = TurnDecision.model_validate(
        {"live": False, "subject": "maths", "think": False, "effort": "none", "follow": "answer"}
    )
    trace = begin_turn_trace("new")
    ctx = _turn(
        answer,
        read,
        recent_messages=[
            SimpleNamespace(role="user", content="harder pls", id=None),
            SimpleNamespace(role="assistant", content=question, id=None),
        ],
    )
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.posed_key" in trace.prompt_rules
    assert any("Worked out by the app" in str(m["content"]) for m in ctx.prompt_messages)
    assert ctx.prompt_messages[-1] == {"role": "user", "content": answer}


_WORKED = (
    "**Given**\n\nCost = 5 × $4, revenue = 5 × $6\n\n**Required**\n\nProfit P\n\n"
    "**Answer**\n\n```answer\nverified: false\nP = $10\n```\n\nWant to try a similar problem?"
)
_PLAIN_CARD = (
    "Have a go.\n\n```quiz\n"
    '{"question": "Abebe buys 4 pens at $2 and sells them at $3. Profit?", '
    '"options": ["$4", "$8", "$12", "$2"], "answer": 0, "plain": true}\n```\n'
)


@pytest.mark.parametrize(("worked_first", "reworked"), [(True, True), (False, False)])
@pytest.mark.asyncio
async def test_a_wrong_practice_pick_is_worked_as_the_answer_before_it(
    worked_first: bool, reworked: bool
) -> None:
    """The turn hands the chat to grading (review of #3043): a wrong pick on a practice card
    set after a worked answer is worked again that way, and its verdict is no lead to cut."""
    from app.modules.chat.prompt_constants.practice import WORK_AS_BEFORE

    before = _WORKED if worked_first else "Profit is what is left after costs."
    recent = [
        SimpleNamespace(role="user", content="Meron buys 5 chickens at $4, sells at $6. Profit?"),
        SimpleNamespace(role="assistant", content=before),
        SimpleNamespace(role="user", content="yes"),
        SimpleNamespace(role="assistant", content=_PLAIN_CARD),
    ]
    ctx = _turn("d", _card_read(["d"]), recent_messages=recent)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.grading is True
    assert (WORK_AS_BEFORE in _note(ctx)) is reworked


async def test_a_guided_attempt_keeps_one_question_instead_of_a_lesson_or_working() -> None:
    from app.modules.chat.decision.decider_read import decision_fields
    from app.modules.chat.figure_turn import start_figure
    from app.modules.chat.prompt_constants.teaching import TEACH_CONTRACT

    fields = decision_fields(
        {
            "subject": {"choice": "maths"},
            "think": {"noul": 0.1},
            "hard": {"noul": 0.1},
            "live": {"noul": 0.0},
            "asked": {"noul": 0.0},
            "work": {"noul": 1.0},
            "hint_only": {"noul": 0.99},
            "picture": {"choice": "none"},
        },
        has_earlier=False,
    )
    assert fields
    read = TurnDecision(**fields)
    line = "Teach me how to solve 3(x+4)=27. Let me try it one step at a time."
    ctx = _turn(line, read)
    ctx.prompt_messages.insert(0, dict(role="system", content=TEACH_CONTRACT))
    settings = _SETTINGS
    await decide_from_the_read(ctx, settings)
    assert ctx.worked is None
    assert TEACH_CONTRACT not in str(ctx.prompt_messages)
    assert ctx.guided_hint
    assert ctx.prompt_messages[-1]["content"] == line
    task = start_figure(settings, ctx)
    assert task is None or await task is None


@pytest.mark.parametrize("guide", [True, False])
async def test_guidance_is_scoped_to_the_model_call(guide: bool) -> None:
    from collections.abc import AsyncIterator
    from types import SimpleNamespace

    from app.modules.chat.prompt_constants.teaching import GUIDED_HINT
    from app.modules.chat.transport.stream_accum import StreamAccum
    from app.modules.chat.transport.stream_paths import run_llm_token_stream
    from app.tests.fakes import redis_mock
    from app.tests.modules.chat.chat_test_support import turn_deps

    line = "How can I get started?"
    read = _read("maths", False).model_copy(update={"hint_only": guide})
    ctx = _turn(line, read)
    await decide_from_the_read(ctx, _SETTINGS)
    sent = []

    async def stream(**kwargs: Any) -> AsyncIterator[str]:
        sent.append(kwargs["messages"][-1]["content"])
        kwargs["stream_meta"]["model_alias"] = kwargs["model_alias"]
        yield "ok"

    deps = turn_deps(llm=SimpleNamespace(stream_chat_completion=stream))
    tokens = [
        token
        async for token in run_llm_token_stream(
            deps,
            redis_mock(exists=0),
            _SETTINGS,
            ctx,
            usage={},
            outcome=None,
            on_reasoning=None,
            accum=StreamAccum(),
            should_cancel=None,
        )
    ]
    assert tokens == ["ok"]
    assert sent == [f"{line}\n\n[{GUIDED_HINT}]" if guide else line]
    assert ctx.prompt_messages[-1]["content"] == line


@pytest.mark.parametrize("guide", [True, False])
async def test_hint_without_an_initial_solve_gates_tools_and_drops_late_results(
    guide: bool,
) -> None:
    from app.modules.chat.decision.instant_by_read import instant_reply_by_read
    from app.modules.chat.transport.stream_paths import _LoopGate
    from app.services.solving import VerifiedMathBlock

    line = "Graph y=2x+5 and solve 2x+5=17. Let me do the calculations."
    read = _read("maths", False).model_copy(update={"hint_only": guide})
    ctx = _turn(line, read)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ("sympy" in _LoopGate.of(ctx).skip_tools) is guide

    # The decision can also first become available after the tool loop.
    block = VerifiedMathBlock(text="Checked solution: x=6", canonical_answer="x=6")
    late = _turn(line, read, verified_subject=block)
    late.prompt_messages.insert(0, dict(role="system", content=block.text))
    await decide_from_the_read(late, _SETTINGS)
    assert (late.verified_subject is None) is guide
    assert (block.text in str(late.prompt_messages)) is not guide
