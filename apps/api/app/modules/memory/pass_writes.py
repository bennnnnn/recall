"""What one extraction pass writes, from the model's ops and the user's own words.

No IO: ``extraction_workflow`` reads the snapshot and the lines under the user's write
lock, asks the model, and applies what ``compose_writes`` returns.
"""

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.modules.memory.commands import (
    forget_requests,
    is_explicit_forget_command,
    is_explicit_memory_command,
    is_memory_correction,
    memory_reset_request,
    remember_requests,
)
from app.modules.memory.fact_quality import (
    FactView,
    is_learning_line,
    is_one_off_schedule_fact,
    texts_to_drop,
)
from app.modules.memory.facts import should_skip_sensitive_persist
from app.modules.memory.forget_match import names_nothing, phrase_names_fact
from app.modules.memory.grounding import (
    Grounding,
    SourceLine,
    ground_fact,
    joins_quotes,
    quoted_line,
)
from app.modules.memory.name_claim import is_unclaimed_user_name
from app.modules.memory.ops import EXPLICIT_IMPORTANCE, MODEL_IMPORTANCE_MAX, normalize_memory_text
from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult
from app.modules.memory.self_facts import stated_fact_writes
from app.modules.memory.slots import answered_slot
from app.modules.memory.task_lines import drop_task_facts
from app.modules.memory.text import classify_memory_sensitivity
from app.modules.memory.topics import parse_topic, topic_memory_type
from app.modules.memory.user_name import as_chosen_name
from app.modules.memory.writes_repository import MemoryFactWrite

logger = logging.getLogger(__name__)

_MATCH_ONLY_OPS = frozenset({"delete"})


@dataclass(frozen=True)
class MemorySnapshot:
    memory_enabled: bool
    include_sensitive: bool
    existing_facts: dict[UUID, str]
    prompt_facts: list[dict[str, str]]
    # When the user last removed or changed memory by hand.
    edited_at: datetime | None = None
    active_facts: tuple[FactView, ...] = ()
    # Their zone: "next Friday" is saved as the date it means on their calendar.
    user_timezone: str | None = None
    # The account name: a name they give that differs is saved as the one they go by.
    profile_name: str | None = None
    # The app's language: in English a Latin-script quote is held to the fact's words.
    locale: str | None = None
    # The user's own forget and stop-mentioning lines (``forget_asks``): learned back from
    # nothing but a plain new statement.
    forgotten: tuple[str, ...] = ()

    @property
    def english(self) -> bool:
        return (self.locale or "en").casefold().startswith("en")


@dataclass(frozen=True)
class Asks:
    """What the lines ask of memory in the user's own words."""

    # "Forget my job", or "stop mentioning my job", which deletes it too.
    forget: bool
    # A correction changes a saved fact by the user's word, like a hand edit.
    correction: bool
    remember: bool

    @property
    def edits(self) -> bool:
        """They change or remove saved facts."""
        return self.forget or self.correction

    @classmethod
    def of(cls, lines: str) -> "Asks":
        forget = is_explicit_forget_command(lines)
        return cls(
            forget=forget,
            correction=is_memory_correction(lines),
            # "Remember my blood type is O+, and stop mentioning my job" still asks to keep
            # the first: a forget beside it drops only what it names (review, #2866).
            remember=is_explicit_memory_command(lines)
            and (not forget or bool(remember_requests(lines))),
        )


def compose_writes(
    snapshot: MemorySnapshot,
    lines: str,
    asks: Asks,
    ops: list[MemoryFactOp],
    *,
    chat_id: UUID,
    from_history: bool,
    min_confidence: float,
    sources: Sequence[SourceLine],
    earlier: str = "",
    told_story: bool = False,
) -> tuple[list[MemoryFactWrite], int]:
    """Every write a pass makes, from the model's ops and the user's own words; no IO.

    ``sources`` are the lines read with their messages, each with the reply it answers
    (``extract_backlog``): every fact the model writes is held to one of them
    (``grounding``). ``earlier`` is the exchange before ``lines``: a
    lone "forget that" drops what the line before it asked to remember.
    """
    ops, joined = without_joined_facts(ops)
    writes, skipped = writes_from_ops(
        ops,
        chat_id=chat_id,
        explicit_remember=asks.remember,
        include_sensitive=snapshot.include_sensitive,
        min_confidence=min_confidence,
        transcript=lines,
        existing_texts=snapshot.existing_facts.values(),
        profile_name=snapshot.profile_name,
        sources=sources,
        english=snapshot.english,
    )
    skipped += joined
    writes, owned = _without_learning_lines(writes)
    skipped += owned
    if not asks.remember:
        # A single task is not a fact about the user (``task_lines``).
        writes, task_facts = drop_task_facts(writes, lines)
        skipped += task_facts
    if asks.forget and not from_history and not any(write.op == "delete" for write in writes):
        writes.extend(
            named_forget_deletes(lines, existing_facts=snapshot.existing_facts, chat_id=chat_id)
            or forget_points_back(lines, earlier, snapshot.existing_facts, chat_id)
        )
    if not asks.forget and not told_story:
        writes.extend(
            stated_fact_writes(
                lines,
                chat_id=chat_id,
                existing_facts=(
                    (str(fact["type"]), str(fact["text"])) for fact in snapshot.prompt_facts
                ),
                already=writes,
                include_sensitive=snapshot.include_sensitive,
                explicit_remember=asks.remember,
                model_ops=ops,
                sources=sources,
            )
        )
    if from_history:
        return _filling_gaps(writes, snapshot), skipped
    return writes + _stale_fact_deletes(snapshot, writes), skipped


_TEXT_OPS = frozenset({"add", "update", "supersede"})


def without_joined_facts(ops: list[MemoryFactOp]) -> tuple[list[MemoryFactOp], int]:
    """The ops without one that writes facts other ops of the pass already write, joined.

    The model wrote "User is vegetarian", "User has a dog named Biscuit" and "User is
    vegetarian and has a dog named Biscuit" from one line: the joined fact is quoted with
    the two others' quotes and nothing more (``grounding.joins_quotes``), so it says them
    again in one row, and a later answer to one of them would replace both.
    """
    quotes = [op.quote for op in ops if op.op in _TEXT_OPS]
    kept = [op for op in ops if op.op not in _TEXT_OPS or not joins_quotes(op.quote, quotes)]
    return kept, len(ops) - len(kept)


def is_story(result: MemoryFactUpdateResult) -> bool:
    """Whether the model judged the whole chat a story (role-play, a test, a tale)."""
    return (result.conversation or "").strip().casefold() == "story"


def told_as_story(result: MemoryFactUpdateResult) -> list[MemoryFactOp]:
    """The model's ops, each read as a story when it judged the whole chat one: a fact
    from a told story is never the user's life, whatever the op said.

    Nor does a story take a saved fact away: "my character just quit her job" deleted the
    user's job (pre-launch review). A real "forget …" in a role-play chat still forgets
    through the user's own words (``named_forget_deletes``)."""
    if not is_story(result):
        return list(result.ops)
    return [
        op.model_copy(update={"stated_as": "story"})
        for op in result.ops
        if op.op not in _MATCH_ONLY_OPS
    ]


def _filling_gaps(writes: list[MemoryFactWrite], snapshot: MemorySnapshot) -> list[MemoryFactWrite]:
    """An earlier chat's lines only add: no change to a saved fact, and no answer to a
    question a saved fact already answers (its slot is held). A slot its fact does not
    answer holds nothing: "User earns 200k" filed under name never keeps a name out."""
    held = {
        answered_slot(fact.get("slot"), str(fact.get("text") or ""))
        for fact in snapshot.prompt_facts
    }
    held.discard(None)
    return [write for write in writes if write.op == "add" and write.slot not in held]


def _without_learning_lines(
    writes: list[MemoryFactWrite],
) -> tuple[list[MemoryFactWrite], int]:
    """No model write adds or rewrites a lesson chat's progress line: the lesson_progress
    job builds it from the lessons. A forget of it is the user's and stays."""
    kept = [
        write
        for write in writes
        if write.op in _MATCH_ONLY_OPS
        or not (is_learning_line(write.text) or is_learning_line(write.match_text))
    ]
    return kept, len(writes) - len(kept)


def _stale_fact_deletes(
    snapshot: MemorySnapshot, writes: list[MemoryFactWrite]
) -> list[MemoryFactWrite]:
    """Deletes for saved facts gone stale (``texts_to_drop``) that no write covers yet."""
    already = {
        normalize_memory_text(write.match_text or "") for write in writes if write.op == "delete"
    }
    fresh = {
        normalize_memory_text(write.text) for write in writes if write.op != "delete" and write.text
    }
    deletes: list[MemoryFactWrite] = []
    for text in texts_to_drop(snapshot.active_facts):
        key = normalize_memory_text(text)
        if key in already or key in fresh:
            continue
        already.add(key)
        deletes.append(
            MemoryFactWrite(
                op="delete", type="fact", text="", confidence=1.0, match_text=text, stale=True
            )
        )
    return deletes


def writes_from_ops(
    result_ops: list[MemoryFactOp],
    *,
    chat_id: UUID | None,
    explicit_remember: bool,
    include_sensitive: bool,
    min_confidence: float,
    transcript: str,
    existing_texts: Iterable[str] = (),
    profile_name: str | None = None,
    sources: Sequence[SourceLine] | None = None,
    english: bool = True,
) -> tuple[list[MemoryFactWrite], int]:
    """Writes for the model's ops. With ``sources`` (an extraction pass, not a hand edit)
    a fact that writes text is kept only when grounded in one of those lines."""
    writes: list[MemoryFactWrite] = []
    skipped = 0
    for op in result_ops:
        confidence = float(op.confidence)
        if confidence < min_confidence:
            skipped += 1
            continue
        text = normalize_memory_text(op.text or "")
        sensitivity = op.sensitivity or classify_memory_sensitivity(text)
        asked = explicit_remember or _asked_to_keep(op, sources)
        if should_skip_sensitive_persist(
            sensitivity=sensitivity,
            text=text or op.match_text or "",
            explicit_remember=asked,
            include_sensitive=include_sensitive,
        ) and op.op in {"add", "update", "supersede"}:
            logger.info(
                "Skipping sensitive memory persist op=%s sensitivity=%s",
                op.op,
                sensitivity,
            )
            skipped += 1
            continue
        # A delete names an existing fact by match_text; it writes no text.
        writes_text = op.op not in _MATCH_ONLY_OPS
        if writes_text and not text:
            skipped += 1
            continue
        if not writes_text and sources is not None and quoted_line(op.quote, sources) is None:
            # The model takes a fact away only on words the user wrote ("forget that I
            # …", "I sold my car"), quoted from a line the pass read.
            logger.info("Skipping memory %s the user's lines do not ask for", op.op)
            skipped += 1
            continue
        # The model's slot, only when the fact answers it: a slot replaces older facts.
        slot = answered_slot(op.slot, text) if writes_text else None
        grounds = writes_text and sources is not None
        grounding = _grounding(op, text, slot, sources or (), english) if grounds else None
        source = grounding.line if grounding is not None else None
        if grounding is not None and source is None:
            _log_ungrounded(op, grounding)
            skipped += 1
            continue
        if (
            writes_text
            and not _short_reply(source)
            and is_unclaimed_user_name(text, transcript, existing_texts=existing_texts)
        ):
            logger.info("Skipping memory name the user did not claim")
            skipped += 1
            continue
        if writes_text and is_one_off_schedule_fact(text):
            logger.info("Skipping one-off reminder stored as memory")
            skipped += 1
            continue
        if writes_text:
            # "Call me Sam", or "My name is Bill" on an account named William, is
            # the name they go by, kept beside the profile name.
            text = as_chosen_name(text, transcript, profile_name)
        # No valid topic keeps a matched fact where it is; a new fact then gets
        # the default document for its type.
        topic = parse_topic(op.topic)
        writes.append(
            MemoryFactWrite(
                op=op.op,
                # The document decides the type, so the two never disagree.
                type=topic_memory_type(topic) if topic else op.type,
                text=text,
                confidence=confidence,
                sensitivity=sensitivity,
                # What the user asked to keep is used even with sensitive topics off.
                importance=EXPLICIT_IMPORTANCE
                if asked and writes_text
                else min(float(op.importance), MODEL_IMPORTANCE_MAX),
                match_text=op.match_text,
                source_chat_id=chat_id,
                source_message_id=source.message_id if source else None,
                source_quote=op.quote if source else None,
                slot=slot,
                topic=topic,
            )
        )
    return writes, skipped


def _asked_to_keep(op: MemoryFactOp, sources: Sequence[SourceLine] | None) -> bool:
    """The server's two reads called the op's own line an ask to keep the fact ("guárdalo",
    "ricordati che": the rules read "remember …" in English only; ``pass_reads``), and that line
    is one the pass read.
    "Quiero comprar un piso en Madrid … guárdalo" was dropped as private with sensitive
    topics off, three times in one evening (live chat round 2, 2026-12-06)."""
    return (
        op.remember
        and sources is not None
        and op.op in _TEXT_OPS
        and quoted_line(op.quote, sources) is not None
    )


# A line this short is the user answering for themselves ("Biniam" to "What should I call
# you?", "ስሜ ሳራ ነው"), not a pasted problem whose names are other people's.
_SHORT_REPLY_WORDS = 8


def _short_reply(source: SourceLine | None) -> bool:
    """A name read off a short line of the user's stands on the quote alone; any other
    (a hand edit's, or one from a pasted word problem) must be claimed in their words."""
    return source is not None and len(source.text.split()) <= _SHORT_REPLY_WORDS


def _log_ungrounded(op: MemoryFactOp, grounding: Grounding) -> None:
    """Why a fact was dropped: the check's own reason, a fixed phrase, never the user's words."""
    logger.info(
        "Skipping memory fact not stated by the user op=%s reason=%s", op.op, grounding.reason
    )


def _grounding(
    op: MemoryFactOp,
    text: str,
    slot: str | None,
    sources: Sequence[SourceLine],
    english: bool,
) -> Grounding:
    """The line that states the op's fact about the user, or why none does.

    "Remember …" stands in for own_life only on the line the fact is quoted from: one
    role-play opener that says "remember" must not keep every story fact of the pass.
    """
    line = quoted_line(op.quote, sources)
    return ground_fact(
        quote=op.quote,
        fact=text,
        stated_as=op.stated_as,
        about=op.about,
        lines=sources,
        explicit_remember=line is not None
        and (op.remember or is_explicit_memory_command(line.text)),
        english=english,
        slot=slot,
        named=op.slot,
    )


def named_forget_deletes(
    transcript: str,
    *,
    existing_facts: dict[UUID, str],
    chat_id: UUID | None,
) -> list[MemoryFactWrite]:
    """Delete stored facts the user named when the model returned no delete."""
    return _named_fact_ops("delete", forget_requests(transcript), existing_facts, chat_id)


def forget_points_back(
    lines: str, earlier: str, existing_facts: dict[UUID, str], chat_id: UUID
) -> list[MemoryFactWrite]:
    """ "Remember I'm vegetarian", then "Actually, forget that": delete what it remembered.

    Only for one line that names nothing; a line that names a fact the store lacks
    ("forget my old address") deletes nothing. The earlier line must be the remember
    and nothing else: after "Remember I'm vegetarian, and suggest a dinner", "that" may
    be the dinner, and the model decides.
    """
    said = [line for line in lines.splitlines() if line.strip()]
    if len(said) != 1 or not all(names_nothing(phrase) for phrase in forget_requests(lines)):
        return []
    asked: list[str] = []
    for line in earlier.splitlines():
        if not line.startswith("User:"):
            continue
        body = line.removeprefix("User:").strip().rstrip(" .!")
        asked.extend(
            phrase
            for phrase in remember_requests(body)
            if body.casefold().endswith(phrase.casefold())
        )
    return _named_fact_ops("delete", asked, existing_facts, chat_id)


def _named_fact_ops(
    op: str,
    phrases: list[str],
    existing_facts: dict[UUID, str],
    chat_id: UUID | None,
) -> list[MemoryFactWrite]:
    return [
        MemoryFactWrite(
            op=op,
            type="fact",
            text="",
            confidence=1.0,
            match_text=fact_text,
            source_chat_id=chat_id,
        )
        for fact_text in existing_facts.values()
        if any(phrase_names_fact(phrase, fact_text) for phrase in phrases)
    ]


def forget_lines(ops: Sequence[MemoryFactOp], sources: Sequence[SourceLine]) -> list[str]:
    """The user's lines the model's deletes quote: a forget or stop-mentioning the rules do
    not read ("deja de mencionar mi trabajo"), for ``forget_asks`` to hold. The quote must be
    in a line the pass read; the line is kept whether or not it named a saved fact, as a
    forget of something not saved yet still holds."""
    lines: list[str] = []
    for op in ops:
        if op.op != "delete":
            continue
        line = quoted_line(op.quote, sources)
        if line is not None and line.text not in lines:
            lines.append(line.text)
    return lines


def without_reset_requests(transcript: str) -> str:
    """Drop "forget everything you know about me" lines: a card the user taps does that."""
    lines = [
        line
        for line in transcript.splitlines()
        if memory_reset_request(line.removeprefix("User:").strip()) is None
    ]
    return "\n".join(lines).strip()
