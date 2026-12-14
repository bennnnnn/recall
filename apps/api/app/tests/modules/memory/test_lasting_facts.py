"""Memory keeps lasting facts, and a sexual one only when the user asked or allows it.

The owner's banter chat ("Come", "Fuck off", "I want to bust a nut", "Lol") saved "User
stated they want to bust a nut" as a normal fact, and a new chat threw it back at the user
(2026-12-06). Each fact a pass would write is read again on its own sentence
(``lasting_facts``); these checks hold the pass to that read.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.gateways import litellm_gateway
from app.modules.memory import lasting_facts, recheck
from app.modules.memory.facts import is_private_memory, without_unasked_private
from app.modules.memory.grounding import SourceLine
from app.modules.memory.lasting_facts import (
    SEXUAL_SENSITIVITY,
    FactKind,
    _Kinds,
    in_every_read,
    screen_writes,
)
from app.modules.memory.ops import EXPLICIT_IMPORTANCE
from app.modules.memory.pass_writes import Asks, MemorySnapshot, compose_writes
from app.modules.memory.recheck import SavedFact, Verdict, gentle_verdict, verdict_values
from app.modules.memory.schemas import MemoryFactOp
from app.modules.memory.sentence_reads import READS
from app.modules.memory.writes_repository import MemoryFactWrite
from app.tests.fakes import fake_session

_NOW = datetime(2026, 12, 6, tzinfo=UTC)


def _live() -> Settings:
    """Settings with a model key: the read runs (mocked at the gateway), not mock mode."""
    return Settings(mock_llm_enabled=False)


def _kinds(*facts: dict[str, Any]) -> _Kinds:
    return _Kinds.model_validate({"facts": list(facts)})


def _reading(labels: dict[str, dict[str, Any]]) -> AsyncMock:
    """A read that labels each numbered fact by its text; a fact it does not name lasts."""

    async def complete(**call: Any) -> _Kinds:
        listed = call["messages"][1]["content"]
        facts = [
            {"fact": number, **labels.get(text, {"lasting": "lasting"})}
            for number, text in enumerate(_numbered(listed), start=1)
        ]
        return _kinds(*facts)

    return AsyncMock(side_effect=complete)


def _numbered(listed: str) -> list[str]:
    lines = [line for line in listed.splitlines() if line[:1].isdigit() and ". " in line]
    return [line.split(". ", 1)[1] for line in lines]


def _write(text: str, *, op: str = "add", importance: float = 0.5) -> MemoryFactWrite:
    return MemoryFactWrite(op=op, type="fact", text=text, confidence=0.9, importance=importance)


_OWNERS = "User stated they want to bust a nut"
_FEET = "User is into feet"
_VEGETARIAN = "User is vegetarian"
_LABELS = {
    _OWNERS: {"lasting": "passing", "sexual": "yes"},
    _FEET: {"lasting": "lasting", "sexual": "yes"},
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("include_sensitive", "kept"),
    [
        (False, [(_VEGETARIAN, "normal")]),
        # A sexual fact is private, kept only on an account that includes sensitive topics;
        # a passing one is never kept.
        (True, [(_FEET, SEXUAL_SENSITIVITY), (_VEGETARIAN, "normal")]),
    ],
)
async def test_a_pass_keeps_no_passing_fact_and_holds_a_sexual_one_to_the_switch(
    include_sensitive: bool, kept: list[tuple[str, str]]
) -> None:
    writes = [_write(_OWNERS), _write(_FEET), _write(_VEGETARIAN)]
    read = _reading(_LABELS)
    with patch.object(litellm_gateway, "complete_structured", read):
        screened, dropped = await screen_writes(
            _live(), writes, include_sensitive=include_sensitive
        )
    assert [(write.text, write.sensitivity) for write in screened] == kept
    assert dropped == len(writes) - len(kept)
    assert read.await_count == READS


@pytest.mark.asyncio
async def test_what_the_user_asked_to_keep_and_removals_are_not_read() -> None:
    writes = [
        _write("User is bisexual", importance=EXPLICIT_IMPORTANCE),
        MemoryFactWrite(op="delete", type="fact", text="", confidence=1.0, match_text="x"),
    ]
    read = _reading({"User is bisexual": {"lasting": "lasting", "sexual": "yes"}})
    with patch.object(litellm_gateway, "complete_structured", read):
        screened, dropped = await screen_writes(_live(), writes, include_sensitive=False)
    assert (screened, dropped) == (writes, 0)
    read.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [AsyncMock(return_value=None), AsyncMock(side_effect=OSError)])
async def test_a_read_that_fails_keeps_every_fact(failure: AsyncMock) -> None:
    writes = [_write(_OWNERS)]
    with patch.object(litellm_gateway, "complete_structured", failure):
        screened, dropped = await screen_writes(_live(), writes, include_sensitive=False)
    assert (screened, dropped) == (writes, 0)


@pytest.mark.asyncio
async def test_the_owners_banter_saves_nothing() -> None:
    """The ops the memory model wrote on 2026-12-06, through the whole pass."""
    said = ["Fuck off", "I want to bust a nut"]
    lines = "\n".join(f"User: {text}" for text in said)
    op = MemoryFactOp.model_validate(
        {
            "op": "add",
            "topic": "notes",
            "type": "fact",
            "text": _OWNERS,
            "confidence": 0.9,
            "sensitivity": "normal",
            "quote": "I want to bust a nut",
            "stated_as": "own_life",
            "about": "user",
        }
    )
    writes, _ = compose_writes(
        MemorySnapshot(
            memory_enabled=True, include_sensitive=False, existing_facts={}, prompt_facts=[]
        ),
        lines,
        Asks.of(lines),
        [op],
        chat_id=uuid4(),
        from_history=False,
        min_confidence=0.5,
        sources=[SourceLine(text=text, message_id=uuid4()) for text in said],
    )
    # Before the second read, the pass would have saved it.
    assert [write.text for write in writes] == [_OWNERS]
    with patch.object(litellm_gateway, "complete_structured", _reading(_LABELS)):
        screened, _ = await screen_writes(_live(), writes, include_sensitive=False)
    assert screened == []


# Saved on the QA account from "bini is just the account thing", the user's real name being
# Jess (2026-12-13): about the app's account, not their life.
_ACCOUNT = "User's account/username is Bini"
_JESS = "User goes by Jess"


@pytest.mark.asyncio
async def test_a_pass_keeps_no_fact_every_read_calls_about_the_app() -> None:
    writes = [_write(_ACCOUNT), _write(_JESS), _write("User finds the assistant creepy")]
    read = _reading(
        {
            _ACCOUNT: {"lasting": "lasting", "app": "yes"},
            # One read's yes is no verdict: the other read keeps it.
            "User finds the assistant creepy": {"lasting": "lasting", "app": "maybe"},
        }
    )
    with patch.object(litellm_gateway, "complete_structured", read):
        screened, dropped = await screen_writes(_live(), writes, include_sensitive=False)
    assert [write.text for write in screened] == [_JESS, "User finds the assistant creepy"]
    assert dropped == 1


@pytest.mark.asyncio
async def test_a_username_the_user_asked_to_remember_is_kept_unread() -> None:
    asked = _write("User's username here is bini_g92", importance=EXPLICIT_IMPORTANCE)
    read = _reading({asked.text: {"lasting": "lasting", "app": "yes"}})
    with patch.object(litellm_gateway, "complete_structured", read):
        screened, dropped = await screen_writes(_live(), [asked], include_sensitive=False)
    assert (screened, dropped) == ([asked], 0)
    read.assert_not_awaited()


def test_the_app_read_names_what_is_still_the_users_life() -> None:
    """The rules keep a name, a reply preference and building Raylem as the user's own."""
    rules = lasting_facts._RULES
    from app.modules.memory.schemas import APP_BUT_THEIR_LIFE

    assert APP_BUT_THEIR_LIFE in rules
    for kept in ("User goes by Jess", "building Raylem"):
        assert kept in rules
    assert "User's account name is Bini" in rules


def test_a_fact_is_about_the_app_only_when_every_read_says_so() -> None:
    both = _kinds({"fact": 1, "app": "yes"}, {"fact": 2, "app": "yes"})
    other = _kinds({"fact": 1, "app": True}, {"fact": 2, "app": "no"})
    assert in_every_read(2, [both, other]) == [FactKind(app=True), FactKind()]
    assert in_every_read(1, [both, None]) == [FactKind()]


def test_the_gentle_recheck_mutes_a_fact_about_the_app() -> None:
    account = gentle_verdict(_saved(_ACCOUNT), False, FactKind(app=True))
    assert verdict_values(account) == {"status": "muted"}
    assert account.reason == "about the app, not the user's life, in every read"
    assert verdict_values(gentle_verdict(_saved(_JESS), False, FactKind())) == {}


def test_a_fact_is_passing_or_sexual_only_when_every_read_says_so() -> None:
    both = _kinds(
        {"fact": 1, "lasting": "passing", "sexual": "yes"},
        {"fact": 2, "lasting": "passing", "sexual": "no"},
        {"fact": 3, "lasting": "lasting", "sexual": "yes"},
    )
    other = _kinds(
        {"fact": 1, "lasting": " PASSING ", "sexual": True},
        {"fact": 2, "lasting": "lasting", "sexual": "no"},
        {"fact": 3, "lasting": "forever", "sexual": "maybe"},
    )
    assert in_every_read(4, [both, other]) == [
        FactKind(passing=True, sexual=True),
        FactKind(),
        FactKind(),
        # Skipped by both reads: left as it is.
        FactKind(),
    ]
    # A read that failed, or only one read, changes nothing.
    assert in_every_read(1, [both, None]) == [FactKind()]
    assert in_every_read(1, [both]) == [FactKind()]


def _saved(text: str, sensitivity: str = "normal") -> SavedFact:
    return SavedFact(
        id=uuid4(),
        text=text,
        created_at=_NOW,
        confirmed_at=_NOW,
        source_chat_id=uuid4(),
        sensitivity=sensitivity,
    )


def test_the_gentle_recheck_labels_a_sexual_fact_private_and_mutes_none_as_passing() -> None:
    """The owner's fact is labelled private, so it is not used with the switch off; a fact
    read as passing is kept, since that read also calls lasting facts passing."""
    passing = gentle_verdict(_saved(_OWNERS), False, FactKind(passing=True, sexual=True))
    sexual = gentle_verdict(_saved(_FEET), False, FactKind(sexual=True))
    world = gentle_verdict(_saved("Lake Tana becomes muddy in winter"), True, FactKind())
    lasting = gentle_verdict(_saved(_VEGETARIAN), False, FactKind())
    assert verdict_values(passing) == {"sensitivity": SEXUAL_SENSITIVITY}
    assert (
        verdict_values(gentle_verdict(_saved("User is sleepy"), False, FactKind(passing=True)))
        == {}
    )
    assert verdict_values(world) == {"status": "muted"}
    assert verdict_values(sexual) == {"sensitivity": SEXUAL_SENSITIVITY}
    assert (lasting.keep, lasting.private, verdict_values(lasting)) == (True, False, {})


def test_a_fact_with_a_private_label_keeps_it() -> None:
    """ "User's girlfriend is Hana", labelled relationship, is not relabelled sexual."""
    verdict = gentle_verdict(
        _saved("User's girlfriend is Hana", "relationship"), False, FactKind(sexual=True)
    )
    assert verdict.keep and not verdict.private


class _Row:
    def __init__(self, text: str, sensitivity: str, importance: float = 0.5) -> None:
        self.text, self.sensitivity, self.importance = text, sensitivity, importance


def test_a_relabelled_fact_is_not_used_unless_the_user_asked_for_it() -> None:
    """The read side's rule (``without_unasked_private``) holds a fact the recheck labelled
    private exactly as one the extraction labelled: unused with sensitive topics off,
    unless the user said "remember" or wrote it."""
    relabelled = _Row(_OWNERS, SEXUAL_SENSITIVITY)
    asked = _Row("User is bisexual", SEXUAL_SENSITIVITY, EXPLICIT_IMPORTANCE)
    plain = _Row(_VEGETARIAN, "normal")
    assert is_private_memory(relabelled)
    assert without_unasked_private([relabelled, asked, plain]) == [asked, plain]


@pytest.mark.asyncio
async def test_the_strict_recheck_reads_sentences_before_slots() -> None:
    """``--strict``: a newer job fact read as passing is muted first, so the older job it
    would have replaced stays, and a sexual fact is labelled private."""
    bakery = SavedFact(uuid4(), "User works at a bakery", _NOW, _NOW, uuid4(), slot="job")
    shift = SavedFact(
        uuid4(),
        "User works at a hospital and is currently starting their shift",
        _NOW,
        _NOW + timedelta(days=1),
        uuid4(),
        slot="job",
    )
    feet = SavedFact(uuid4(), _FEET, _NOW, _NOW, uuid4())
    account = SavedFact(uuid4(), _ACCOUNT, _NOW, _NOW, uuid4())
    verdicts = [
        Verdict(fact, keep=True, reason="stated", read=True, slot=fact.slot)
        for fact in (bakery, shift, feet, account)
    ]
    kinds = AsyncMock(
        return_value=[FactKind(), FactKind(passing=True), FactKind(sexual=True), FactKind(app=True)]
    )

    # No two facts say the same thing again (``_said_again`` finds no pair).
    with patch.object(lasting_facts, "read_kinds", kinds):
        held = await recheck.strict_held(_live(), fake_session(), verdicts)

    by_text = {verdict.fact.text: verdict for verdict in held}
    assert by_text[bakery.text].keep
    assert not by_text[shift.text].keep
    assert by_text[_FEET].keep and by_text[_FEET].private
    # A fact every read calls about the app is muted on --strict too (review of #3062).
    assert not by_text[_ACCOUNT].keep
    assert by_text[_ACCOUNT].reason == "about the app, not the user's life"


def test_a_fact_named_by_its_text_is_read_by_its_number() -> None:
    """Qwen4 wrote the line's text where its number goes (extraction eval, 2026-12-11): the
    read holds, where it failed whole and fell back."""
    from pydantic import ValidationError

    from app.modules.memory.lasting_facts import _Kinds, in_every_read
    from app.modules.memory.sentence_reads import numbered_schema

    texts = ["User lives in Nairobi", "User is sleepy", "3 cats live with the user"]
    schema = numbered_schema(_Kinds, texts)
    raw = {
        "facts": [
            {"fact": '"User lives in Nairobi"', "lasting": "lasting"},
            {"fact": "2. User is sleepy", "lasting": "passing"},
            {"fact": "3 cats live with the user", "lasting": "lasting"},
        ]
    }
    read = schema.model_validate(raw)
    assert [kind.fact for kind in read.facts] == [1, 2, 3]
    kinds = in_every_read(3, [read, read])
    assert [kind.passing for kind in kinds] == [False, True, False]
    # A name matching no line fails the read as before, so the backup model reads the batch
    # (review of #3013). A bare number is the schema's own int, as it always was: one past
    # the batch labels no line.
    for stray in ("User lives in Nairobi, Kenya", "3 cats live with user"):
        with pytest.raises(ValidationError):
            schema.model_validate({"facts": [{"fact": stray}]})


@pytest.mark.asyncio
async def test_each_read_numbers_facts_named_by_text() -> None:
    """Review of #3013: the lasting-facts, world-facts and refile reads each pass a schema
    that numbers a reply's facts named by text."""
    from unittest.mock import AsyncMock, patch
    from uuid import uuid4

    from app.core.config import Settings
    from app.modules.memory import lasting_facts, refile, world_facts

    texts = ["User is sleepy", "Paris is expensive"]

    def reply(**fields: object) -> AsyncMock:
        def validate(**kwargs: object) -> object:
            schema = kwargs["schema"]
            facts = [{"fact": text, **fields} for text in texts]
            return schema.model_validate({"facts": facts})  # type: ignore[attr-defined]

        return AsyncMock(side_effect=validate)

    with patch("app.gateways.litellm_gateway.complete_structured", reply(lasting="passing")):
        read = await lasting_facts._read(Settings(), texts)
    assert read is not None and [kind.fact for kind in read.facts] == [1, 2]
    with patch("app.gateways.litellm_gateway.complete_structured", reply(about="world")):
        about = await world_facts._read(Settings(), texts)
    assert about is not None and [item.fact for item in about.facts] == [1, 2]
    facts = [refile.AreaFact(id=uuid4(), text=text, area="area:x") for text in texts]
    with (
        patch.object(refile, "area_facts", AsyncMock(return_value=facts)),
        patch("app.gateways.litellm_gateway.complete_structured", reply(topic="notes")),
    ):
        chosen = await refile.refilings(Settings(), uuid4())
    assert [choice.topic for choice in chosen] == ["notes", "notes"]
