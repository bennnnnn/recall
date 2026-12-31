"""The reads a pass asks around its writes (yes or no, or naming a line), each read
twice and held only when both agree (``sentence_reads``): a read that fails or disagrees
leaves things as they were.

The extraction model's own labels did not hold in the second live chat round (2026-12-06):

- ``plans_not_money``: it labelled "User wants to buy a flat in Madrid by 2030 with a
  40,000 € deposit" finance, so with sensitive topics off (every account's default) Sofia's
  goal was dropped five times, even when the prompt said a goal is normal. A finance fact is
  kept as normal when both reads, of its sentence alone, call it a plan or goal and not money
  the user earns, owes or holds ("User has 8,000 € saved" stays private).
- ``asks_to_keep``: "guárdalo", "recuérdalo" and "ricordati che" are a "remember …" the rules
  read only in English. Asked inside the extraction, the model said remember of "I watch porn
  every night" too, so a line counts as asking to keep a private fact only when both reads,
  of the line alone, say it asks.
- ``asks_to_forget``: a delete the extraction model made on a line the rules do not read
  as a forget ("deja de mencionar mi trabajo") keeps that line as a forget to hold only
  when both reads say the line asks to forget or stop mentioning; "I sold my car" is news.
- ``local_preference``: the extracted sentence loses the scope of a request ("for this
  chat"). Compare each proposed preference with the complete source line before it
  can replace a general preference. A second read of the sentence alone cannot do this.
- ``stray_delete``: asked "i told u to stop bringing up my job. and did u save that i hate
  emojis in homework?", the model deleted "User's girlfriend is Mia" in a third of the
  calls, on origin/main as well. A model delete goes when both reads say the user's line
  has nothing to do with the fact it removes; a read that fails leaves the delete.
- ``retires_forget``: a fact told again as news (or asked to be kept) about what a forget
  line named ends that line's hold: "stop mentioning my job", then "I quit, I work at the
  campus library now", must not keep the library job out for 400 days (review of #2876).
  Both reads must name the same line.
- ``restates_forgotten``: told what the user asked to forget, the model still learned "works
  night shifts Mondays, Wednesdays and Fridays" back from a study-plan request. A new fact
  goes when both reads say it is about something the user asked to forget, and its line
  mentions it in passing rather than telling it as news.

Each is asked only when it can change a write: no finance label, no private fact the account
would drop, or no forget asked, and no call is made.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from functools import partial

from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings
from app.gateways import litellm_gateway, mock_llm
from app.models.routing_lanes import ROUTING
from app.modules.memory.sentence_reads import every_read, numbered_messages, plain_yes, read_twice

logger = logging.getLogger(__name__)


class _Answer(BaseModel):
    item: int
    yes: bool = False

    @field_validator("yes", mode="before")
    @classmethod
    def _plain_yes(cls, raw: object) -> bool:
        return plain_yes(raw)


class _Answers(BaseModel):
    items: list[_Answer] = Field(default_factory=list)


_SHAPE = 'Return ONLY JSON (no markdown): {"items": [{"item": 1, "yes": "yes|no"}]} .'

LOCAL_PREFERENCE = (
    "Each item pairs a proposed preference with its complete source message. Is it "
    "a direction for this exchange, mood, task or activity? Yes for a direction with "
    "an end condition, including one in effect until the user asks for a change. "
    "It is still local if it lasts multiple turns. Read in the user's language and "
    "judge only the clause that states the proposed preference. No for a separate "
    "general preference, habit, correction to usual behavior, recurring teaching "
    "style, instruction for future chats or personal fact.\n" + _SHAPE
)
PLANS_NOT_MONEY = (
    "Each numbered line is a fact saved about the user. For each say yes when it is a goal, "
    "plan or wish (buying a flat, saving up for a car, a price or a deposit they aim "
    "for) and states no money they earn, owe or hold now; no when it states their "
    "income, a debt, a loan, an account, or a sum they have saved or hold ('User has 8,000 "
    "€ saved', 'User earns 640 a month'). When unsure, no.\n" + _SHAPE
)
ASKS_TO_KEEP = (
    "Each numbered line is one message a user sent to an assistant. For each say yes when "
    "the message asks the assistant to remember, save, note or keep something about the user "
    "for later, in any language ('remember that…', 'guárdalo', 'recuérdalo', 'ricordati "
    "che…'); no when it only tells something without asking to keep it, asks what the "
    "assistant remembers, or is a story or a joke. When unsure, no.\n" + _SHAPE
)
ASKS_TO_FORGET = (
    "Each numbered line is one message a user sent to an assistant. For each say yes when "
    "the message asks the assistant to forget, delete, or stop mentioning or bringing up "
    "something, in any language ('forget that…', 'deja de mencionar mi trabajo', 'smettila "
    "di parlare di…'); no when it only tells news that changes a fact ('I sold my car', 'I "
    "quit my job'), corrects one, or asks anything else. When unsure, no.\n" + _SHAPE
)

# The read names what the message asks about before it answers: asked straight, it never
# called a delete stray.
STRAY_DELETE = (
    "Each numbered item is a fact saved about the user, then a message the user just sent. "
    "For each, first say what the message asks to forget, stop mentioning or change, then "
    "answer: is the fact about a different subject from that? Say yes when it is (the "
    "message asks to stop mentioning their job; the fact is about their girlfriend). Say no "
    "when the fact is that subject or part of it, when the message makes the fact untrue "
    "('I sold my car' for 'User owns a car'), or when the message says only 'that' or "
    "'it'.\n"
    'Return ONLY JSON (no markdown): {"items": [{"item": 1, "asks_about": "…", '
    '"yes": "yes|no"}]} .'
)


def restates_forgotten_rules(forgotten: Sequence[str]) -> str:
    """The rules for ``restates_forgotten``, with the user's own forget lines quoted."""
    said = "\n".join(f'- "{line}"' for line in forgotten)
    return (
        f"The user told the assistant earlier (their own words):\n{said}\n"
        "So the assistant must not keep or mention what those lines name. Each numbered item "
        "is a fact read from a later message, and that message. For each, say yes when keeping "
        "the fact would keep what one of those lines asked to forget or not mention: the same "
        "thing, or a detail of it (a job's shifts, hours and workplace; a project's "
        "deadlines), and the message only mentions it on the way to something else. Say "
        "no when the fact is about anything else, or when the message's point is to tell it "
        "again as news ('I quit and work at the library now', 'remember I work at Sip & "
        "Grind'). Answer every item.\n" + _SHAPE
    )


def _agreed(count: int, reads: Sequence[_Answers | None]) -> list[bool | None]:
    """For each of ``count`` items, what every read said: True all yes, False all no, None
    when one disagreed, left it out, or failed."""
    present = every_read(reads)
    if present is None:
        return [None] * count
    answers = [{answer.item: answer.yes for answer in read.items} for read in present]
    found: list[bool | None] = []
    for index in range(1, count + 1):
        said = {answer.get(index) for answer in answers}
        found.append(said.pop() if len(said) == 1 and None not in said else None)
    return found


async def _read[S: BaseModel](
    settings: Settings,
    rules: str,
    schema: type[S],
    texts: Sequence[str],
    *,
    fixed_rules: bool = True,
) -> S | None:
    """One read; None when it fails, which keeps every item as it was."""
    try:
        return await litellm_gateway.complete_structured(
            settings=settings,
            model_alias=ROUTING.background,
            messages=numbered_messages(rules, texts),
            schema=schema,
            max_tokens=1024,
            fallback_on_invalid=True,
            fixed_instructions=fixed_rules,
        )
    except Exception:
        logger.warning("Memory yes read failed; nothing changed", exc_info=True)
        return None


async def both_answer(
    settings: Settings, rules: str, texts: Sequence[str], *, fixed_rules: bool = True
) -> list[bool | None]:
    """For each text, True when both reads said yes, False when both said no, None when
    they disagreed or a read failed; all None with nothing to read or offline.
    ``fixed_rules``: False when ``rules`` holds this call's own text (no cache mark)."""
    if not texts or mock_llm.should_mock_llm(settings):
        return [None] * len(texts)
    folded = [" ".join(text.split()) for text in texts]
    read = partial(_read, settings, rules, _Answers, fixed_rules=fixed_rules)
    return await read_twice(folded, read, _agreed)


async def both_say_yes(settings: Settings, rules: str, texts: Sequence[str]) -> list[bool]:
    """For each text, whether both reads said yes (each text read on one line: a pasted
    "2. …" would shift the numbering)."""
    return [answer is True for answer in await both_answer(settings, rules, texts)]


class _Note(BaseModel):
    item: int
    forgets: str = ""


class _Notes(BaseModel):
    items: list[_Note] = Field(default_factory=list)


# Each forget line, in a few words: what it asks to forget, and nothing else it says.
FORGET_NOTE_RULES = (
    "Each numbered item is a line in which the user asked the assistant to forget or stop "
    "mentioning something. A line may also ask a question, ask for something or ask to keep "
    "something: leave those out. For each, write in a few words only the thing about the "
    "user it asks to forget or stop mentioning.\n"
    'Return ONLY JSON (no markdown): {"items": [{"item": 1, "forgets": "…"}]} .'
)


async def forget_notes(settings: Settings, forgotten: Sequence[str]) -> list[str] | None:
    """What each forget line asks to forget, in a few words; None when the read fails or
    leaves a line out. The retire read matches facts to these, never to the lines: a line
    that also asks to keep something ("… y recuerda lo del piso") otherwise matched the
    thing it kept (replays of #2876)."""
    if not forgotten or mock_llm.should_mock_llm(settings):
        return None
    read = await _read(
        settings, FORGET_NOTE_RULES, _Notes, [" ".join(line.split()) for line in forgotten]
    )
    notes = {note.item: note.forgets.strip() for note in read.items} if read else {}
    found = [notes.get(index, "") for index in range(1, len(forgotten) + 1)]
    return found if all(found) else None


class _Pick(BaseModel):
    item: int
    # The letters ("A") of every forgotten thing on the fact's subject; the subject is the
    # read's own note first.
    lines: list[str] = Field(default_factory=list)


class _Picks(BaseModel):
    items: list[_Pick] = Field(default_factory=list)


def retires_forget_rules(notes: Sequence[str]) -> str:
    """The rules for ``retired_forgets``, with what each forget line asks to forget
    lettered (numbers beside the numbered items read as item numbers)."""
    said = "\n".join(f"{_letter(index)}: {note}" for index, note in enumerate(notes))
    return (
        "The user asked the assistant to forget or stop mentioning these things about "
        f"them:\n{said}\n"
        "Each numbered item is a fact the user has just told in a new message. For each, "
        "write the fact's subject in a few words, then list the letters "
        "above that name that same subject, or an empty list. A fact that only says they "
        "want something left out or not mentioned gets an empty list.\n"
        'Return ONLY JSON (no markdown): {"items": [{"item": 1, "subject": "…", '
        '"lines": ["A"]}]} .'
    )


def _letter(index: int) -> str:
    """The line's letter (the store keeps 20 lines: A to T)."""
    return chr(ord("A") + index)


def _line_number(letter: str) -> int:
    """1 for "A", 2 for "B"; 0 for "none" or anything else."""
    letter = letter.strip().upper()
    return ord(letter) - ord("A") + 1 if len(letter) == 1 and "A" <= letter <= "Z" else 0


def _same_lines(count: int, reads: Sequence[_Picks | None]) -> list[frozenset[int]]:
    """For each item, the lines every read named; none when a read failed."""
    present = every_read(reads)
    if present is None:
        return [frozenset()] * count
    answers = [
        {pick.item: {_line_number(line) for line in pick.lines} - {0} for pick in read.items}
        for read in present
    ]
    return [
        frozenset(set.intersection(*(said.get(index, set()) for said in answers)))
        for index in range(1, count + 1)
    ]


async def both_name_lines(
    settings: Settings, rules: str, texts: Sequence[str], *, fixed_rules: bool = True
) -> list[frozenset[int]]:
    """For each text, the line numbers both reads named; none offline or with none read.
    ``fixed_rules``: False when ``rules`` holds this call's own text (no cache mark)."""
    if not texts or mock_llm.should_mock_llm(settings):
        return [frozenset()] * len(texts)
    folded = [" ".join(text.split()) for text in texts]
    read = partial(_read, settings, rules, _Picks, fixed_rules=fixed_rules)
    return await read_twice(folded, read, _same_lines)
