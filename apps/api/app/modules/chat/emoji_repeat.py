"""An emoji fits its line: the one the last replies signed off on is named beside the message.

At "Lots" an 80-message chat about a girlfriend's mother (2026-11-19) ended the opening line
of 58 replies on 💛, whatever the line said. The prompt says each emoji fits its line and is
never the same one reply after reply as a sign-off, and replayed, one run of the chat still
put 💛 in 40 of 80: once a reply ended a sentence on it, the next ones copied it. A finalize
pass then cut that emoji from the new reply, after it had streamed, and the line it ended
ran into the next: "Ha, a blunt one Sounds like you're in the mood…" (owner's banter chat,
2026-12-05). The owner's choice: tell the model, never cut. When one of the last two
replies ended a sentence or a line on an emoji, the note beside the message names it, and
the reply picks another that fits or none (``prompt_sections.CONTEXT_SECTIONS``, after the
history, so the cached prefix stays the same).

Only an emoji that closes a sentence counts: one that leads a heading, a list item or a
label (where "Lots" asks for one), or sits in a list item, a quote, a fence, inline code or
a table row, is no sign-off; nor is a check or a cross (✅ ❌ ✓ ✗), a mark (review,
2026-11-19: a comparison's ✅ and a checked step's ✓).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.modules.chat.continuation_subject import exchange_pairs
from app.modules.chat.emoji_placement import reply_takes_no_emoji, whole_school_question
from app.modules.chat.markdown_regions import map_prose_outside_fences
from app.modules.chat.message_notes import lays_out_its_own
from app.modules.chat.prompt.prompt_repeats import without_part
from app.modules.chat.response_tone import EMOJI_NOTES
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.turn_reading.routing import EMOJI
from app.modules.turn_reading.school_question import in_textbook_form
from app.modules.turn_reading.turn import is_homework

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.modules.chat.turn_prep.context import StreamContext

# The replies looked back on: a sign-off at most once in three replies.
_LOOK_BACK = 2
# An emoji closing a sentence or a line: after a word or punctuation, before a line end or
# the next sentence. One that leads a line (a heading's or a list item's) is never matched.
_CLOSING = re.compile(rf"(?<=\S)[ \t]*(?P<emoji>{EMOJI.pattern})(?=[ \t]*(?:\n|$|[A-Z*]))")
# Lines whose emoji are no sign-off: a table row, a list item, a quote, a heading.
_KEPT_LINE = re.compile(r"^\s*(?:\||[-*+•]\s|\d{1,3}[.)]\s|>|#)")
# The note, as ``repeated_emoji_note`` writes it.
_NOTE_LEAD = "Your last replies ended a sentence on "
_NOTE_ASK = "Choose a different emoji that fits this reply, or none."
_NOTE = re.compile(rf"{re.escape(_NOTE_LEAD)}[^\n]*?\. {re.escape(_NOTE_ASK)}")
# Marks that grade or compare: never a sign-off.
_MARKS = frozenset("✅❌✔☑✓✗✘❎")
# What may stand before an emoji that leads its line: a heading or list marker, bold.
_LABEL_LEAD = re.compile(r"\s*(?:#{1,6}\s+|(?:[-*+]|\d{1,3}[.)])\s+)?(?:\*\*|__)?\s*")


def _closes(line: str, match: re.Match[str]) -> bool:
    """The match ends a sentence, not leads a heading, a list item or a label."""
    if any(char in _MARKS for char in match["emoji"]):
        return False
    return _LABEL_LEAD.fullmatch(line[: match.start("emoji")]) is None


def _prose(line: str) -> bool:
    """A line of plain prose: no table, list, quote or heading, and no inline code."""
    return not _KEPT_LINE.match(line) and "`" not in line


def closing_emoji(text: str) -> list[str]:
    """The emoji ``text`` ends a sentence or a line on, outside fences, code and tables, each
    once, in the order written."""
    found: list[str] = []

    def collect(prose: str) -> str:
        for line in prose.split("\n"):
            if not _prose(line):
                continue
            for match in _CLOSING.finditer(line):
                if _closes(line, match) and match["emoji"] not in found:
                    found.append(match["emoji"])
        return prose

    map_prose_outside_fences(text, collect)
    return found


def repeated_emoji_note(pairs: Sequence[tuple[str, str]]) -> str | None:
    """The note naming the emoji one of the last two replies in ``pairs`` (``(role, content)``,
    oldest first) ended a sentence on, the latest reply's first; None when they ended none."""
    replies = [content for role, content in reversed(pairs) if role == "assistant"][:_LOOK_BACK]
    named: list[str] = []
    for emoji in (emoji for reply in replies for emoji in closing_emoji(reply)):
        if emoji not in named:
            named.append(emoji)
    if not named:
        return None
    return f"{_NOTE_LEAD}{' '.join(named)}. {_NOTE_ASK}"


def repeat_notes(
    query: str, exchange: list[Any], emoji_use: str | None, *, multi: bool, followup: bool
) -> list[str]:
    """The note for this turn, when it may carry an emoji: not with the Emoji setting off, nor
    on a school question by its own readings (a textbook exercise, homework a subject's reader
    claims, a subject's follow-up: ``followup``), whose reply has none, with the exemptions
    ``emoji_placement`` gives it (an emoji of the user's, several requests: ``multi``), nor in
    a lesson, which places its own."""
    school = whole_school_question(
        query,
        multi=lambda: multi,
        school=lambda: followup or is_homework(query) or in_textbook_form(query),
    )
    if emoji_use == "off" or school:
        return []
    if lays_out_its_own(query, exchange):
        return []
    note = repeated_emoji_note(exchange_pairs(exchange))
    return [note] if note else []


def _emoji_parts(content: object) -> list[str]:
    """What a system message says of this reply's emoji: the note above, and the Emoji
    setting's (``response_tone.EMOJI_NOTES``)."""
    if not isinstance(content, str):
        return []
    repeated = [found.group(0) for found in _NOTE.finditer(content)]
    return repeated + [note for note in EMOJI_NOTES if note in content]


def drop_on_school_turn(ctx: StreamContext, settings: Settings) -> None:
    """Both notes go once the read is in and the turn is a school question after all (the
    read's subject, a subject's solve or a worked layout: ``reply_takes_no_emoji``), whose
    reply has no emoji to choose. Told "plenty" beside the message and "never in school
    work", quizzes on derivatives opened "Wait — emoji rule: no emoji in a reply to a school
    question." (2026-12-28)."""
    system = [m for m in ctx.prompt_messages if m.get("role") == "system"]
    if not any(_emoji_parts(message.get("content")) for message in system):
        return
    if not reply_takes_no_emoji(ctx, settings):
        return
    kept: list[dict[str, Any]] = []
    for message in ctx.prompt_messages:
        parts = _emoji_parts(message.get("content")) if message.get("role") == "system" else []
        if not parts:
            kept.append(message)
            continue
        note_prompt_rule("read.no_emoji_repeat")
        rest = str(message["content"])
        for part in parts:
            rest = without_part(rest, part)
        if rest:
            kept.append({**message, "content": rest})
    ctx.prompt_messages = kept
