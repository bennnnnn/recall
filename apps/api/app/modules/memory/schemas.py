import logging
import re
from datetime import datetime
from typing import Literal, Self, get_args
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, model_validator

from app.models.schemas.common import (
    MemoryOpKind,
    MemorySensitivity,
    MemoryStatus,
    MemoryType,
)
from app.models.schemas.text import UserText
from app.modules.memory.topics import parse_topic, topic_memory_type

_logger = logging.getLogger(__name__)

MEMORY_TEXT_MAX_LENGTH = 4000
# A persisted section may include the server's "As of YYYY-MM-DD: " prefix.


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: MemoryType
    topic: str = "notes"
    text: str
    confidence: float | None
    status: MemoryStatus = "active"
    sensitivity: MemorySensitivity = "normal"
    importance: float | None = None
    last_confirmed_at: datetime | None = None
    source_chat_id: UUID | None = None
    source_chat_title: str | None = None
    source_message_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class MemoryUpdate(BaseModel):
    """The user's edit of one fact: its words only. A fact's status is the server's own
    (recheck's verdict): the Memory page neither mutes nor
    unmutes, so a body naming ``status`` is refused."""

    model_config = ConfigDict(extra="forbid")

    text: UserText = Field(min_length=1, max_length=MEMORY_TEXT_MAX_LENGTH)


class MemorySectionItem(BaseModel):
    """Two near-duplicate facts merged into one: its text and confidence
    (``llm.merge_memory_section``). ``same``: the model's word that the two say one thing
    about the user; left out, or false, both facts stay (``consolidation_workflow``)."""

    same: bool = False
    type: MemoryType
    summary: str = Field(default="", max_length=MEMORY_TEXT_MAX_LENGTH)
    confidence: float = Field(ge=0.0, le=1.0)


_MEMORY_TYPES = frozenset(get_args(MemoryType))
# Words models use for a type that is not one ("goal" is what the goals topic stores).
_TYPE_WORDS = {"goal": "focus", "projects": "project", "preferences": "preference"}


def _op_type(raw: object, topic: object) -> str:
    """The op's type: as given when valid, else its topic's, else what the word means."""
    word = raw.strip().casefold() if isinstance(raw, str) else ""
    if word in _MEMORY_TYPES:
        return word
    named = parse_topic(topic) if isinstance(topic, str) else None
    if named is not None:
        return topic_memory_type(named)
    as_topic = parse_topic(word)
    return _TYPE_WORDS.get(word) or (topic_memory_type(as_topic) if as_topic else "fact")


MEMORY_QUOTE_MAX_LENGTH = 600
MEMORY_SLOT_MAX_LENGTH = 40
_STATED_AS = frozenset(("own_life", "story", "question", "request", "someone_else"))
_SLOT_CHARS = re.compile(r"[^a-z0-9]+")


def _label(raw: object, labels: frozenset[str]) -> str | None:
    """A label the model wrote, or None for an unknown one (the fact is then not kept)."""
    word = raw.strip().casefold().replace(" ", "_") if isinstance(raw, str) else ""
    return word if word in labels else None


def _stated_as(raw: object) -> str | None:
    return _label(raw, _STATED_AS)


# What a fact is about: the user (or something of theirs), the world, or the app (``grounding``).
_ABOUT = frozenset(("user", "world", "app"))
# What each ``about`` label means: one definition, read by the extraction (``llm``) and the
# gentle recheck (``world_facts`` for user and world, ``lasting_facts`` for the app), so
# each judges a fact by the same rule.
ABOUT_USER = (
    "the user or something of theirs: their life, body, likes and views, how they want "
    "replies, languages, plans, work, history, things they own, their family and pets, the "
    "place they live or grew up"
)
ABOUT_WORLD = "a place, thing, animal, people or truth in general, with no part of the user in it"
# What a fact about Raylem itself is, rather than the user's life (``lasting_facts``), and what
# such a fact may hold that is still theirs.
ABOUT_APP = (
    "Raylem, this assistant and app, or the user's account in it, rather than their own life: "
    "the name or username their account shows or that they sign in with (a Google or Apple "
    "account's included), right or wrong, its settings, voice or plan, who installed or set "
    "it up for them, or what they think of, feel about or test the assistant with"
)
APP_BUT_THEIR_LIFE = (
    "their name or what they want to be called, how they want the assistant to reply, teach "
    "or behave with them (push back more, quiz them after a lesson), who they are (age, "
    "job, family), what they study, practise or work on with it, building or "
    "developing Raylem as their own work, and what they do elsewhere (a YouTube channel, a "
    "shop they run)"
)


def fact_about(raw: object) -> str | None:
    """The model's ``about`` label as stored, or None (the fact is then not kept)."""
    return _label(raw, _ABOUT)


# The questions about the user that have one answer at a time; a "favorite_<thing>"
# key is one too. Anything else the model names ("project") is no slot: facts that add
# up must not replace each other.
MEMORY_SLOTS = frozenset(
    (
        "name",
        "age",
        "gender",
        "home",
        "hometown",
        "school",
        "job",
        "relationship_status",
        "religion",
    )
)


def memory_slot(raw: object) -> str | None:
    """A slot key as stored (``MEMORY_SLOTS`` or ``favorite_<thing>``), else None."""
    if not isinstance(raw, str):
        return None
    key = _SLOT_CHARS.sub("_", raw.strip().casefold()).strip("_")[:MEMORY_SLOT_MAX_LENGTH]
    if key in MEMORY_SLOTS or (key.startswith("favorite_") and len(key) > len("favorite_")):
        return key
    return None


def _quote(raw: object) -> str | None:
    """The quote, cut to the column's room rather than failing the whole op."""
    return raw.strip()[:MEMORY_QUOTE_MAX_LENGTH] if isinstance(raw, str) else None


def _text_with_its_weekday(raw: object, quote: object) -> dict[str, str]:
    """A "Weekday, Month D, YYYY" in the fact whose weekday is not its date's is settled by
    the user's own words, the fact's quote (``memory.fact_dates``). No text: no key, so the
    default stands."""
    if not isinstance(raw, str):
        return {}
    from app.modules.memory.fact_dates import settled_weekdays

    return {"text": settled_weekdays(raw, quote if isinstance(quote, str) else "")}


class MemoryFactOp(BaseModel):
    op: MemoryOpKind
    # Missing or unknown ("goal") follows the topic, so the fact is not dropped.
    type: MemoryType = "fact"
    text: str = Field(default="", max_length=MEMORY_TEXT_MAX_LENGTH)
    confidence: float = Field(ge=0.0, le=1.0)
    sensitivity: MemorySensitivity = "normal"
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    match_text: str | None = Field(default=None, max_length=MEMORY_TEXT_MAX_LENGTH)
    # The memory document: one of the fixed topics (topics.py). Anything else, an old
    # area's ``area:<slug>`` included, is none: the fact keeps its document or gets its
    # type's, so it never fails the whole op.
    topic: str | None = None
    # The user's own words that state the fact, how they said them, and whether they are
    # about the user or the world (``grounding``).
    quote: str | None = Field(default=None, max_length=MEMORY_QUOTE_MAX_LENGTH)
    stated_as: str | None = None
    about: str | None = None
    # The one thing a single-valued fact sets ("home", "job"): a newer one replaces it.
    slot: str | None = None
    # The quoted line asks to keep this fact, in any language ("guárdalo", "ricordati che"): as
    # the user's "remember …" (``pass_writes``). Set only by the server's two reads of the
    # line (``pass_reads``), never by the model's own word.
    remember: bool = False

    @model_validator(mode="before")
    @classmethod
    def _typed(cls, data: object) -> object:
        if isinstance(data, dict):
            return {
                **data,
                # The user's "stop mentioning my job" deletes the fact, as a forget does
                # (owner, 2026-12-05): a model's "mute" is that delete.
                **({"op": "delete"} if data.get("op") == "mute" else {}),
                # A delete is sure or it is not written: one with no confidence ("forget the
                # soccer thing actually", QA chat 2026-12-11) failed the op, and nothing was
                # deleted.
                **(
                    {"confidence": 1.0}
                    if data.get("op") in ("delete", "mute") and data.get("confidence") is None
                    else {}
                ),
                "type": _op_type(data.get("type"), data.get("topic")),
                "topic": parse_topic(raw) if isinstance(raw := data.get("topic"), str) else None,
                "stated_as": _stated_as(data.get("stated_as")),
                "about": fact_about(data.get("about")),
                "slot": memory_slot(data.get("slot")),
                "quote": _quote(data.get("quote")),
                "remember": False,
                **_text_with_its_weekday(data.get("text"), data.get("quote")),
            }
        return data


MEMORY_REPLY_MAX_LENGTH = 400


class MemoryFactUpdateResult(BaseModel):
    # The extraction model's read of the whole chat: "story" when the user tells a story,
    # role-plays or tests rather than telling their life (``told_as_story``).
    conversation: str | None = None
    ops: list[MemoryFactOp] = Field(default_factory=list)
    # A direct memory edit also says, in a sentence, what changed.
    reply: str = Field(default="", max_length=MEMORY_REPLY_MAX_LENGTH)
    # Ops the model wrote that did not validate (salvage_partial): never in the schema.
    _dropped: int = PrivateAttr(default=0)

    @property
    def dropped(self) -> int:
        return self._dropped

    @classmethod
    def salvage_partial(cls, data: dict[str, object]) -> Self | None:
        """The ops that validate (and the reply), when the model's whole reply does not.

        ``gateways/structured_completion`` asks any schema that has this.
        """
        raw_ops = data.get("ops")
        if not isinstance(raw_ops, list):
            return None
        valid: list[MemoryFactOp] = []
        for item in raw_ops:
            if not isinstance(item, dict):
                continue
            try:
                valid.append(MemoryFactOp.model_validate(item))
            # The model writes these ops: a date past the calendar overflows in a validator.
            except (ValidationError, TypeError, ArithmeticError):
                _logger.debug("Skipping invalid memory fact op", exc_info=True)
        raw_reply = data.get("reply")
        reply = raw_reply.strip()[:MEMORY_REPLY_MAX_LENGTH] if isinstance(raw_reply, str) else ""
        if not valid and not reply:
            return None
        conversation = data.get("conversation")
        result = cls(
            ops=valid,
            reply=reply,
            conversation=conversation if isinstance(conversation, str) else None,
        )
        result._dropped = len(raw_ops) - len(valid)
        return result


class MemoryDocumentOut(BaseModel):
    """One memory document: every fact with the same topic."""

    key: str
    group: Literal["you", "topics"]
    title: str
    summary: str
    updated_at: datetime | None
    facts: list[MemoryOut]


class MemoryDocumentsOut(BaseModel):
    documents: list[MemoryDocumentOut]
    # True while memory reads the user's recent chats for the first time.
    scanning: bool = False
    # True at the active-fact cap: nothing new is saved until the user removes some.
    full: bool = False


MEMORY_INSTRUCTION_MAX_LENGTH = 500


class MemoryInstructIn(BaseModel):
    instruction: UserText = Field(min_length=1, max_length=MEMORY_INSTRUCTION_MAX_LENGTH)
    # The document the user is looking at, if any.
    topic: UserText | None = Field(default=None, max_length=64)


class MemoryInstructOut(BaseModel):
    reply: str
    applied: int
    # Edits the model proposed that could not be read or did not land.
    dropped: int = 0
    documents: list[MemoryDocumentOut]
