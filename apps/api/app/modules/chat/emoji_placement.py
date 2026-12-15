"""Emoji where the user's setting puts them (``users.emoji_use``, Settings → Response preferences → Emoji frequency).

The prompt says where, and a model does not always listen: at "A few", "what are the
benefits of drinking water" ended every list line with an emoji ("…the fuel for that
system 🌡️") instead of leading its label, and 🌊 opened the reply. The setting is kept
here:

- ``off``: no emoji, unless the user wrote one (then the reply may mirror it).
- ``some``: one emoji may lead a heading, a list item or a bold label line (after the bullet,
  or before a bold label: "🇨🇭 **Switzerland**"); one written later in such a line moves to
  its front, and any in a sentence goes.

A reply is never placed down to nothing: "🐐🐂🐄", a reply riffing on an emoji run, kept
none at "A few" and saved empty (prompt audit, 2026-12-11); it stays as written.
- ``more``: as written.

A worked maths, physics or chemistry solution (Given, Required, Substitution, Answer…) has
none at any setting: the prompt says so, and at "Lots" its headings still got them. Nor
does any reply to a school question, explanations included: "No emoji in homework" (owner,
2026-11-26, after a Grade 11 physics round answered "what type of error is this?" with ⚡
📉 🛠️). A school question is what the turn's own readings say it is (``school_turn``): a
textbook exercise's shape, homework a subject's reader claims, a subject's solve or a worked
layout, or the read's subject (maths, physics, chemistry). Never a word of the message: a
science word is everyday chat's too ("What temperature should chicken be cooked to?",
"How do you get rust out of clothes?", review of #2602), and neither is a shape everyday
chat shares ("Estimate how long a road trip takes"). Only when the whole message is that
question and the user wrote no emoji: "Calculate the tip on $80 at 20% 🍕" or a maths part
beside other requests keeps the user's setting, as everyday chat does. The phone hears the
same answer before the reply streams (``reply_takes_no_emoji``, the composing status), so
the draft and the saved reply agree.

Fences (code, cards, the clarify card's options), inline code and table rows are never
touched, nor is server text, nor a lesson outside school (its 🐍 and 🎉 are its own). A lesson
in a school subject is a school question's reply like any other: "Correct! 🎉" and 🎯 🧮
headings were saved on maths, physics and chemistry lessons (aisha#2, #74, leo#33, maya#1,
590-turn live test, 2026-12-03) while the phone, told the reply takes none, streamed them
without.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from app.core.aio import settled_result
from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.markdown_regions import map_prose_outside_fences
from app.modules.chat.response_tone import DEFAULT_EMOJI_USE
from app.modules.chat.turn_prep.reading import plan_of
from app.modules.turn_reading.routing import EMOJI
from app.modules.turn_reading.school_question import in_textbook_form
from app.modules.turn_reading.turn import is_homework
from app.services.stem.workout import REQUIRED_PATTERN
from app.services.text.md_fence_scan import line_fences

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.modules.chat.finalize.finalize_passes import FinalizeState

# "### Lesson 2: Loops": a lesson outside school keeps the emoji its own rules give it.
_LESSON_HEADING = re.compile(r"^#{1,6}\s.*\bLesson\s+\d", re.MULTILINE)
# A heading, a list item or a bold label paragraph: its marker, then the text it leads.
_LABELLED = re.compile(r"^(?P<lead>\s*(?:#{1,6}\s+|(?:[-*+]|\d{1,3}[.)])\s+)?)(?P<body>.*)$")
_INLINE_CODE = re.compile(r"(`+)[^`]*?\1")
# A worked solution's sections, an emoji before one or not ("🎯 **Required**", "**✅ Answer**"):
# none belongs there at any setting, and "✅ **Answer**" was no Answer heading, so a Class 8
# speed came back with no answer box (2026-10-30).
_EMOJI_LEAD = rf"(?:(?:{EMOJI.pattern})[ \t]*)?"
# A bold label opening its line, after one emoji or not: the clarify card's own example puts its
# flag first ("🇨🇭 **Switzerland — …**", ``CLARIFY_CARD_HINT``), and the flag went at "A few"
# (prompt audit, 2026-12-11).
_BOLD_START = re.compile(rf"^{_EMOJI_LEAD}(?:\*\*|__)")
_WORKED_SECTION = re.compile(
    rf"^[^\S\n]*(?:#{{1,4}}[ \t]+)?{_EMOJI_LEAD}\*\*{_EMOJI_LEAD}"
    rf"(?P<name>Given|{REQUIRED_PATTERN}|Solution|Formula|Substitution|Answer|Check)"
    r"(?:\s*\([a-h]\))?\s*:?\*\*",
    re.MULTILINE | re.IGNORECASE,
)


def _outside_code(text: str, change: Callable[[str], str]) -> str:
    """``change`` applied to ``text`` between inline code spans, never inside one."""
    parts: list[str] = []
    last = 0
    for span in _INLINE_CODE.finditer(text):
        parts.append(change(text[last : span.start()]))
        parts.append(span.group(0))
        last = span.end()
    parts.append(change(text[last:]))
    return "".join(parts)


# An emoji with the spaces after it: "🧠 Brain" leaves "Brain", "**🧠 Brain**" "**Brain**".
_EMOJI_AND_SPACE = re.compile(rf"(?:{EMOJI.pattern})[ \t]*")
# A space left before a closing bold marker ("**Brain power **") or punctuation. A run
# is read from its first blank only: tried from every blank in it, a long run was quadratic.
_SPACE_BEFORE_CLOSE = re.compile(
    r"(?<![ \t])[ \t]+(\*\*|__)(?=[\s.,;:!?)]|$)|(?<![ \t])[ \t]+(?=[.,;:!?)])"
)


# An emoji used as a sentence break: "Hey bini 👋 How's it going?" lost its 👋 and read
# "Hey bini How's it going?". Between a word and a capitalised word it becomes a full
# stop, unless the word leads into the next ("to 🇫🇷 France") or it is a flag.
_LEADS_ON = frozenset(
    {
        "to", "in", "at", "on", "of", "from", "for", "with", "by", "about", "like", "the",
        "a", "an", "my", "your", "our", "their", "his", "her", "its", "and", "or", "i",
    }
)  # fmt: skip
_FLAG = re.compile(r"[\U0001f1e6-\U0001f1ff]")
_NEXT_WORD = re.compile(r"[A-Z][a-z']")
# A word longer than every lead-on word is not one: the last few letters are enough.
_WORD_KEEP = max(map(len, _LEADS_ON)) + 1


def _is_word_char(char: str) -> bool:
    """The same letters as the phone's twin, whose regex has no Unicode classes."""
    return (
        "a" <= char <= "z"
        or "A" <= char <= "Z"
        or "0" <= char <= "9"
        or char == "'"
        or "\u00c0" <= char <= "\u024f"
    )


def _word_end(text: str) -> str:
    """The last ``_WORD_KEEP`` letters of the word ``text`` ends with ("" when none)."""
    start = len(text)
    while start > 0 and len(text) - start < _WORD_KEEP and _is_word_char(text[start - 1]):
        start -= 1
    return text[start:]


def _strip_blank_end(pieces: list[str]) -> None:
    while pieces:
        kept = pieces[-1].rstrip(" \t")
        if kept:
            pieces[-1] = kept
            return
        pieces.pop()


_LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d{1,3}[.)])\s+")


# A line that opens a heading, a list item or a bold label: a mark at its front is its lead.
_LABELLED_LINE = re.compile(r"^(?:#{1,6}\s|(?:[-*+]|\d{1,3}[.)])\s|[*_]{2})")
_A_WORD = re.compile(r"[^\W_]")
_REFERS_BEFORE = re.compile(r"\b(?:the|a|an|each|every|marked|with|as|one|all)$", re.IGNORECASE)
_REFERS_AFTER = re.compile(r"[ \t]*[=:]")
_LEADING_EMOJI = re.compile(rf"^(?:{EMOJI.pattern})[ \t]*")


def _kept_mark(part: str, match: re.Match[str], marks: frozenset[str], labelled: bool) -> bool:
    """A table's mark the line names: words go on after it ("Counting the ✅: the last
    column"), and it follows a word or opens a plain line ("✅ = at least one six", a legend).
    One ending its line ("**Answer** ✅") or leading a heading, an item or a label is a
    decoration (reviews of #3033)."""
    if match.group(0).strip(" \t\ufe0f") not in marks or not _A_WORD.search(part, match.end()):
        return False
    # A list's own marker ("1. ✅ Roll", "+ ✅ …") is no word before it.
    named = _LIST_MARKER.sub("", part[: match.start()]).strip(" \t*_#>-")
    if not named:
        return not labelled
    # Referred to, never a sentence's decoration: after "the", "marked", "with" ("Counting the
    # ✅", "Days marked ✅"), or before "=" or ":"; "Correct ✅ Well done" and "I hope this helps
    # 😊 Let me know" lose it, as before (review of #3033).
    return (
        _REFERS_BEFORE.search(named) is not None
        or _REFERS_AFTER.match(part, match.end()) is not None
    )


def _drop_emoji(part: str, marks: frozenset[str] = frozenset(), labelled: bool = True) -> str:
    """``part`` without its emoji, but for ``marks``; one that broke two sentences becomes a
    full stop.

    The word before each emoji is read from the end of the text kept so far, never by
    searching all of it again: on a long line every emoji re-read the whole line.
    """
    pieces: list[str] = []
    # The word the kept text ends with, and the one it ends with once its trailing
    # blanks go (each cut to ``_WORD_KEEP`` letters).
    word_at_end = word_before_blanks = ""
    last = 0
    for match in _EMOJI_AND_SPACE.finditer(part):
        if _kept_mark(part, match, marks, labelled):
            continue
        between = part[last : match.start()]
        text = between.rstrip(" \t")
        if not text:
            word = word_before_blanks
            ends_on_word = word_at_end if not between else ""
        else:
            word = _word_end(text)
            if len(word) == len(text):
                word = (word_at_end + word)[-_WORD_KEEP:]
            ends_on_word = word if len(text) == len(between) else ""
        breaks = (
            bool(word)
            and word.lower() not in _LEADS_ON
            and _FLAG.search(match.group(0)) is None
            and _NEXT_WORD.match(part, match.end()) is not None
        )
        if breaks:
            if text:
                pieces.append(text)
            else:
                _strip_blank_end(pieces)
            pieces.append(". ")
            word_at_end = word_before_blanks = ""
        else:
            pieces.append(between)
            word_at_end, word_before_blanks = ends_on_word, word
        last = match.end()
    pieces.append(part[last:])
    return "".join(pieces)


def _without_emoji(line: str, marks: frozenset[str] = frozenset()) -> str:
    """``line`` with no emoji outside inline code but ``marks``; its indent and list marker
    kept."""
    indent = line[: len(line) - len(line.lstrip())]
    # Read past a leading emoji: "✅ **Answer**" opens a bold label.
    labelled = _LABELLED_LINE.match(_LEADING_EMOJI.sub("", line[len(indent) :])) is not None
    body = _outside_code(line[len(indent) :], lambda part: _drop_emoji(part, marks, labelled))
    body = _SPACE_BEFORE_CLOSE.sub(lambda m: m.group(1) or "", body)
    return f"{indent}{body}".rstrip()


def _first_emoji(text: str) -> str | None:
    """The first emoji outside inline code; a lone joiner or variation mark is none."""
    runs = EMOJI.findall(_INLINE_CODE.sub(" ", text))
    return next((run for run in runs if run.strip("\ufe0f\u200d")), None)


def _leading_emoji(line: str, marks: frozenset[str] = frozenset()) -> str:
    """``line`` with at most one emoji, at the front of its label, and its ``marks``."""
    match = _LABELLED.match(line)
    if match is None:
        return _without_emoji(line, marks)
    lead, body = match.group("lead"), match.group("body")
    labelled = bool(lead.strip()) or _BOLD_START.match(body) is not None
    emoji = _first_emoji(body)
    # A mark the line names stays where it is named, never led with again: "- Days marked ✅
    # are free." read "- ✅ Days marked ✅ are free." (review of #3033).
    # A mark that leads the label ("- ✅ **Sync** works offline") is its one lead (review of
    # #3033).
    named = emoji is not None and emoji.strip("\ufe0f") in marks and not _leads(body, emoji)
    if not labelled or emoji is None or named:
        return _without_emoji(line, marks)
    # The lead is placed once: its mark is not kept again in the line ("- ✅ ✅ Days are
    # free", review of #3033).
    rest = _without_emoji(body, marks - {emoji.strip("\ufe0f")})
    return f"{lead}{emoji} {rest}" if rest else line


def _leads(body: str, emoji: str) -> bool:
    """``body`` opens with ``emoji``, bold markers aside."""
    return body.lstrip(" \t*_").startswith(emoji)


def _is_worked_solution(text: str) -> bool:
    """Two sections, one of them the working: "Answer" and "Check out" are a list."""
    names = {match.group("name").lower() for match in _WORKED_SECTION.finditer(text)}
    return len(names) >= 2 and bool(names & {"given", "formula", "substitution"})


# A keycap ("1️⃣", "#️⃣"): a digit, its variation mark and the enclosing keycap mark. Taken as
# an emoji, its marks went and the digit's keycap stayed on its own: a school reply's steps
# read "1⃣ **Differentiate the first part**" (maths QA round, 2026-12-02). It numbers an
# item, so at a line's start it is the item's number ("1. "), and elsewhere its character.
_KEYCAP = re.compile(r"([0-9#*])\ufe0f?\u20e3")
# A number in keycaps at a line's start, one digit or more ("1️⃣", "1️⃣0️⃣").
_KEYCAP_LEAD = re.compile(r"^([ \t]*)((?:[0-9]\ufe0f?\u20e3)+)[ \t]*")
# "#️⃣" or "*️⃣" leading a line is a decoration: as its character it would start a heading
# or a bullet.
_SIGN_KEYCAP_LEAD = re.compile(r"^([ \t]*)[#*]\ufe0f?\u20e3[ \t]*")


def _keycaps_as_numbers(line: str) -> str:
    """``line`` with each keycap as the number or character it shows."""
    line = _KEYCAP_LEAD.sub(lambda m: f"{m[1]}{_KEYCAP.sub(r'\1', m[2])}. ", line)
    return _KEYCAP.sub(r"\1", _SIGN_KEYCAP_LEAD.sub(r"\1", line))


def place_emoji(
    text: str, level: str | None, *, user_wrote_emoji: bool, homework: bool = False
) -> str:
    """``text`` with its emoji where ``level`` puts them; a worked solution, or any reply
    to ``homework``, has none."""
    level = level if level in {"off", "some", "more"} else DEFAULT_EMOJI_USE
    has_emoji = EMOJI.search(text) is not None or _KEYCAP.search(text) is not None
    if not has_emoji:
        return text
    if homework:
        level, user_wrote_emoji = "off", False
    elif _LESSON_HEADING.search(text) and level != "off":
        return text
    elif _is_worked_solution(text):
        level, user_wrote_emoji = "off", False
    if level == "more" or (level == "off" and user_wrote_emoji):
        return text
    lines = text.split("\n")
    owners = line_fences(text)
    kept = [owners[i] is not None or line.lstrip().startswith("|") for i, line in enumerate(lines)]
    # A table's marks (✅, ❌) stay where the reply's sentences name them: "Counting the ✅:
    # the last column has 6" read "Counting the:" (QA chat, 2026-12-12).
    marks = frozenset(
        run.strip("\ufe0f")
        for index, line in enumerate(lines)
        if owners[index] is None and line.lstrip().startswith("|")
        for run in EMOJI.findall(line)
    )
    for index, line in enumerate(lines):
        if kept[index]:
            continue
        line = _keycaps_as_numbers(line)
        if EMOJI.search(line):
            line = _without_emoji(line, marks) if level == "off" else _leading_emoji(line, marks)
        lines[index] = line
    placed = "\n".join(lines)
    # Nothing left to read: the reply was its emoji.
    return placed if any(char.isalnum() for char in placed) else text


# A person and the object of a job side by side, "👩🚀" for 👩‍🚀: the model behind a searched
# reply wrote astronauts without the joiner (2026-10-29), and the phone drew a woman and a
# rocket. Only the pairs Unicode joins into one emoji (a role, a hair style) are joined.
_PERSON = "\U0001f468\U0001f469\U0001f9d1"
_SKIN = "[\U0001f3fb-\U0001f3ff]?"
_JOINED_WITH_PERSON = (
    "\u2695\u2696\u2708\U0001f33e\U0001f373\U0001f37c\U0001f393\U0001f3a4\U0001f3a8"
    "\U0001f3eb\U0001f3ed\U0001f4bb\U0001f4bc\U0001f527\U0001f52c\U0001f680\U0001f692"
    "\U0001f9af\U0001f9b0\U0001f9b1\U0001f9b2\U0001f9b3\U0001f9bc\U0001f9bd"
)
# 🧑‍🎄 is a sequence; a man or a woman with a tree is not.
_SPLIT_PERSON = re.compile(
    rf"([{_PERSON}]{_SKIN})(?=[{_JOINED_WITH_PERSON}])|(\U0001f9d1{_SKIN})(?=\U0001f384)"
)


def join_split_emoji(text: str) -> str:
    """``text`` with each person-and-role pair written apart joined into its one emoji,
    outside code."""
    if not any(person in text for person in _PERSON):
        return text
    return map_prose_outside_fences(text, lambda prose: _SPLIT_PERSON.sub(_joined, prose))


def _joined(match: re.Match[str]) -> str:
    return f"{match.group(1) or match.group(2)}\u200d"


def place_reply_emoji(state: FinalizeState) -> str:
    """The finalize pass: a model reply's emoji follow the user's setting."""
    if state.server_text:
        return state.text
    text = join_split_emoji(state.text)
    if state.ctx.user is None:
        return text
    asked = state.ctx.user_message_content or ""
    return place_emoji(
        text,
        state.ctx.user.emoji_use,
        user_wrote_emoji=EMOJI.search(asked) is not None,
        homework=reply_takes_no_emoji(state.ctx, state.settings),
    )


def reply_takes_no_emoji(ctx: object, settings: Settings) -> bool:
    """The turn's reply has no emoji at any setting: the whole message is a school question
    (``school_turn``) and the user wrote no emoji. The finalize pass holds the saved reply to
    it, and the composing status tells the phone, whose draft holds to it as it streams."""
    asked = getattr(ctx, "user_message_content", None) or ""
    return whole_school_question(
        asked,
        multi=lambda: plan_of(asked, settings).several_requests,
        school=lambda: school_turn(ctx, asked),
    )


def whole_school_question(
    asked: str, *, multi: Callable[[], bool], school: Callable[[], bool]
) -> bool:
    """``asked`` is all one school question (``school``) with no emoji of the user's: a
    message with an emoji, or several requests (``multi``), keeps the user's setting. Each
    check is asked only when the ones before it hold."""
    return EMOJI.search(asked) is None and not multi() and school()


# The read's subjects that are school subjects.
_SCHOOL_SUBJECTS = frozenset(READ_SUBJECTS)


def school_turn(ctx: object, asked: str) -> bool:
    """The turn is a school question, by the readings the turn already has: the exercise's
    shape (``in_textbook_form``), homework a subject's reader claims (``is_homework``), a
    subject's solve, checked or declined, or a worked layout, else the read's subject."""
    if in_textbook_form(asked) or is_homework(asked):
        return True
    if getattr(ctx, "verified_subject", None) is not None:
        return True
    if getattr(ctx, "unverified_subject", None) or getattr(ctx, "worked", None) is not None:
        return True
    decision = settled_result(getattr(ctx, "live_read", None))
    return decision is not None and decision.subject in _SCHOOL_SUBJECTS
