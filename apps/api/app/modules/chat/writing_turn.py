"""The copy card, when the turn's read says the message asks for a piece of writing.

"A thesis comes in a draft card, and so does anything the user would copy" (the owner,
2026-11-09), like ChatGPT (2026-12-24: "still write me a thesis doesn't use a card"). A word
list picked the card (``turn_reading.writing_kind``): a thesis, a report, a speech, a summary
and most languages' words for them were not on it, and those turns got everyday chat's rules,
where the card is one clause among many, and came as loose text. The read decides
(``layout_questions.WRITING_QUESTION``, asked in the steps question's call, or by itself in a
lesson), and its note goes beside the message, after the prompt was built, as the steps card's
does (``steps_turn``). No answer in time, and the word list decides.

An email, a message and a social post the words name keep their own rules, which say their
card and ask what an empty request should say.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.modules.chat.decision.follow_kinds import stands_alone
from app.modules.chat.json_output import is_json_request
from app.modules.chat.model_routing.thinking import resumes_a_cut_off_reply
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt_constants.writing import writing_card_note
from app.modules.chat.turn_prep.reading import plan_of
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.turn_reading.coding import is_programming_turn
from app.modules.turn_reading.writing_kind import writing_request_kind

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

_OWN_RULES = frozenset({"email", "message", "social"})


_MARKDOWN = re.compile(r"\bmarkdown\b")
# Refused, before the word or after it (Turkish, Hindi, Amharic); or a subject ("about
# Markdown", "Markdown vs HTML") and a price cut ("a 30% markdown on shoes").
_NO_MARKDOWN = re.compile(
    r"(?:\b(?:no|not|dont|without|avoid|never|sans|pas|sin|sem|без)|n['\u2019]t)\W+(?:\w+\W+){0,4}markdown"
    r"|\bmarkdown[- ](?:free|less|olma|kullanma|के बिना|नहीं|ሳይ)"
    r"|(?:\babout|\bon|%)\s+markdown\b(?!\s+(?:file|format|document|table|readme|guide))"
    r"|\bmarkdown\s+(?:vs|versus|on|sale)\b"
)
# The user's own text, written in Markdown: a heading line; bold or italics.
_HEADING = re.compile(r"^#{1,6} +\S", re.MULTILINE)
# Its own marks only: "f**k this, f**k that", "**asap" and "2*3*4" hold none. Underscores are
# never read as marks: a blank to fill in ("___") and ``__init__`` are the text itself.
EMPHASIS = re.compile(
    r"(?<![\w*])(?P<marks>\*{1,3})(?=[^\s*])(?P<inner>[^*\n]+)(?<=\S)(?P=marks)(?![\w*])"
)
# How many of the user's lines before this one may have asked for the text now changed.
_EARLIER_LINES = 3


def writes_markdown(asked: str) -> bool:
    """The text itself is Markdown: asked for in it ("an essay in Markdown, with headings"),
    or a page of theirs with headings to translate or correct."""
    lowered = asked.casefold()
    wanted = _MARKDOWN.search(lowered) is not None and _NO_MARKDOWN.search(lowered) is None
    return wanted or _HEADING.search(asked) is not None


def keeps_markdown(asked: str) -> bool:
    """The text keeps its marks: it is Markdown, or their own text has bold or italics."""
    return writes_markdown(asked) or EMPHASIS.search(asked) is not None


def markdown_in_hand(ctx: StreamContext) -> bool:
    """The text is Markdown by this line, or by one just before it: "make it shorter" after "a
    README in Markdown". A line that names Markdown, or that the read says follows nothing
    ("write me a thesis on dogs"), says it alone."""
    asked = ctx.user_message_content or ""
    if (
        stands_alone(ctx)
        or writes_markdown(asked)
        or _MARKDOWN.search(asked.casefold()) is not None
    ):
        return writes_markdown(asked)
    said = [row.content for row in ctx.recent_messages or [] if row.role == "user"]
    return any(writes_markdown(line) for line in said[-_EARLIER_LINES:])


def may_be_a_piece(ctx: StreamContext) -> bool:
    """Whether the card's note could go in, so the read is worth its wait: not beside a light
    turn or play, a request with rules of its own, code or JSON."""
    asked = ctx.user_message_content or ""
    if ctx.lightweight_turn or ctx.play or writing_request_kind(asked) in _OWN_RULES:
        return False
    return not (is_json_request(asked) or is_programming_turn(asked))


def writes_a_piece(ctx: StreamContext, read: TurnDecision | None, *, spoken: bool = False) -> bool:
    """The read calls the message a request for a text to copy (the word list does when the read
    gave no answer), and no server path answered it, worked its numbers or lays out its
    working. Never on a spoken turn, whose voice says no card, or on a "Continue", which goes
    on with the cut-off text where it stopped."""
    writes = read.writes if read is not None else None
    if writes is None:
        asked = ctx.user_message_content or ""
        writes = writing_request_kind(asked) == "prose" and not is_programming_turn(asked)
    if spoken or not writes:
        return False
    resumes = read.resumes if read is not None else None
    if resumes_a_cut_off_reply(ctx.user_message_content, ctx.recent_messages, asked=resumes):
        return False
    worked = ctx.server_worked or ctx.worked is not None or ctx.solver_unverified
    return ctx.instant_reply is None and not worked


def put_the_piece_in_a_card(
    ctx: StreamContext, read: TurnDecision | None, settings: Settings
) -> bool:
    """The card's note beside the message, and the turn then marked (``writes_piece``) for
    finalize. True when the message asks for something else beside the piece, which keeps its
    own layout. A text that is Markdown gets no note: a card shows plain text, and the
    phone draws a card holding headings as the reply's own text."""
    if not writes_a_piece(ctx, read, spoken=settings.spoken_turn):
        return False
    asked = ctx.user_message_content or ""
    own_rules = writing_request_kind(asked) in _OWN_RULES or is_json_request(asked)
    if own_rules or markdown_in_hand(ctx):
        return False
    ctx.writes_piece = True
    several = plan_of(asked, settings).several_requests
    note_prompt_rule("read.writing_card")
    note = writing_card_note(own_marks=keeps_markdown(asked), several=several)
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, note)
    return several
