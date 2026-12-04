"""Chat-template control tokens a model leaks into its reply.

A provider's end-of-turn token is the model's own signal, never text for a reader: a
Grade 10 answer card ended "2 x 10^-8 s<|im_end|>" and the reply then ran "</|im_end|>"
for 1,100 lines, to the length limit (2026-10-30). A reply about chat templates writes the
same tokens on purpose, so only a leak's own shape is acted on: a token ending the reply or
an answer card, or one token over and over. Code a reply quotes (a fence, `inline` code) is
never touched.

A run of one token ends the stream: the model is no longer writing a reply, and reading on
kept the user waiting up to the stream's cap and marked a clean reply cut short (2026-11-01).
"""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator, AsyncIterator

from app.services.stem.answer_fence import OWNED_FENCE_LANGS
from app.services.text.md_fence_scan import iter_fences, last_fence, read_fence_marker

# "<|im_end|>", "</|im_end|>", "<|endoftext|>", "<|eot_id|>", and the full-width bar form
# one provider ends a sentence with.
_BAR = chr(0xFF5C)
_TOKEN = rf"</?\|[a-z_]{{2,24}}\|>|<{_BAR}[^{_BAR}\n]{{1,40}}{_BAR}>"
CONTROL_TOKEN = re.compile(_TOKEN)
# One token over and over: the model is no longer writing a reply.
_RUN = re.compile(rf"({_TOKEN})(?:\s*\1){{2,}}")
# A token a stretch of reply text ends on: the reply's last line, or an answer card's.
_ENDING = re.compile(rf"(?:{_TOKEN})\s*\Z")
# `code` or ``code``; "``" alone opens a span, it is no empty one.
_INLINE_CODE = re.compile(r"``[^\n]*?``|`[^`\n]+`")
_BLANK_RUN = re.compile(r"\n(?:[ \t]*\n){2,}")
# A token that ends a turn: past it the model writes notes to itself (2026-10-31: a Grade 11
# answer ran on after "</|assistant|>" into "el if (rounded amounts) total? compute…"), or
# another speaker's turn begins: "<|user|>" is one model family's stop token, and "Hello!
# <|user|>What's the weather?<|assistant|>Sunny" wrote both sides of a chat.
_TURN_END = re.compile(
    rf"</\|[a-z_]{{2,24}}\|>|<\|(?:im_end|eot_id|eom_id|endoftext|end)\|>"
    rf"|<\|(?:user|system|human|observation)\|>"
    rf"|<\|(?:im_start|start_header_id)\|>\s*(?:user|system)\b"
    rf"|<{_BAR}end[^{_BAR}\n]{{0,36}}{_BAR}>"
)
# A role tag in markup form, which one model wrote to end its turn: "</assistant>" on a line
# of its own, then "Wait developer specifically no text after repeats answer? ..." and the
# whole worked solution again (STEM round, 2026-12-03). Only the closing tag of the model's
# own turn opening its line, and never after an "<assistant>" the reply wrote itself: a
# few-shot pair in prose ("<user>What's 2+2?</user> <assistant>It's 4!</assistant>") and a
# prompt's "<system>…</system>" are text (review of #2789). It is a cut, never stripped.
_ROLE_END = re.compile(r"(?<![^\n])[ \t]*</(?P<role>assistant|developer)>")
# A message about chat templates, whose reply may write the tokens on purpose.
_TEMPLATE_TALK = re.compile(r"<\||\|>|\btokens?\b|\btemplates?\b|chatml|tokeni[sz]", re.IGNORECASE)
# A message about markup, whose reply may write a role tag on purpose: it spares the role tag
# only, never the cut at "<|im_end|>" (review of #2789).
_MARKUP_TALK = re.compile(r"<\s*/?\s*[a-z]+\s*>|\b(?:xml|html|markup|tags?)\b", re.IGNORECASE)
# The start of a token still streaming at the end of the text ("</ass", "<|i"): held back
# until the next piece says whether it is one (review of #2789: the gateway hands a tag over
# in two pieces, and the first was shown and saved).
# A role opener whose role word has not come in whole ("<|im_start|>us", then "er") waits too.
_PARTIAL = re.compile(
    rf"<(?:[/|]?[\w|]{{0,30}}|{_BAR}[^{_BAR}>\n]{{0,40}}{_BAR}?)\Z"
    r"|<\|(?:im_start|start_header_id)\|>\s*[a-z]{0,8}\Z"
)


def _reply_parts(text: str) -> list[tuple[str, bool]]:
    """The reply in order as (piece, is_reply_text): prose and the app's own cards are
    its text; any other fence is code it quotes."""
    parts: list[tuple[str, bool]] = []
    cursor = 0
    for fence in iter_fences(text):
        parts.append((text[cursor : fence.body_start], True))
        parts.append((text[fence.body_start : fence.body_end], fence.lang in OWNED_FENCE_LANGS))
        cursor = fence.body_end
    parts.append((text[cursor:], True))
    return parts


def _outside_inline_code(piece: str) -> str:
    return _INLINE_CODE.sub(lambda code: " " * len(code.group(0)), piece)


def strip_control_tokens(text: str, asked: str | None = None) -> str:
    """``text`` without a leak's control tokens and the blank lines a run of them leaves;
    a reply that only quotes them, or writes them in code, is left as it is.

    ``asked`` is the user's message. When it says nothing of tokens or templates, no token
    in the reply's own text was written on purpose: each goes, and the reply ends at the
    first turn-ending one in its prose. Unknown (None), only a leak's shape is acted on."""
    unasked, roles = _asked_reads(asked)
    if CONTROL_TOKEN.search(text) is None and not (roles and _ROLE_END.search(text)):
        return text
    ends_line = text.endswith("\n")
    if unasked:
        text = _cut_at_turn_end(text, roles=roles)
    parts = _reply_parts(text)
    own_text = [_outside_inline_code(piece) for piece, own in parts if own]
    visible = "\n".join(own_text)
    shaped = _RUN.search(visible) is not None or any(_ENDING.search(p) for p in own_text)
    if not (shaped or unasked):
        return text
    cleaned = "".join(_strip_piece(piece) if own else piece for piece, own in parts)
    if CONTROL_TOKEN.match(text.lstrip()):
        # A token that opened the reply leaves no blank lines above it.
        cleaned = cleaned.lstrip()
    return cleaned.rstrip() + ("\n" if ends_line else "")


def _cut_at_turn_end(text: str, *, roles: bool = True) -> str:
    """``text`` up to the first turn-ending token in its prose that follows some reply; a
    card or quoted code keeps what it holds (a token closing a card is stripped there, not
    cut at). A token before any reply opens it ("<|im_end|>\n\n2 + 2 = 4."): cutting there
    saved an empty reply, so it is only stripped. ``roles``: a role tag ends it too."""
    cursor = 0
    for fence in [*iter_fences(text), None]:
        end = len(text) if fence is None else fence.body_start
        prose = _outside_inline_code(text[cursor:end])
        for at, role in _turn_ends(prose, 0, roles=roles):
            if _ends_the_turn(text, cursor + at, role=role):
                return text[: cursor + at]
        if fence is None:
            break
        cursor = fence.body_end
    return text


def _turn_ends(text: str, start: int, *, roles: bool) -> list[tuple[int, str]]:
    """Where a turn may end in ``text`` from ``start``, in order, each with the role a role
    tag closes ("" for a token)."""
    ends = [(found.start(), "") for found in _TURN_END.finditer(text, start)]
    if roles:
        ends += [(found.start(), found["role"]) for found in _ROLE_END.finditer(text, start)]
    return sorted(ends)


def _ends_the_turn(text: str, at: int, *, role: str) -> bool:
    """A turn end at ``at`` follows some reply, and a role tag closes no opener of its own
    role the reply wrote: "<developer>…</developer>" in an answer about prompting is text
    (review of #2789)."""
    before = text[:at]
    opener = role and re.search(rf"<{role}\b[^>]*>", before) is not None
    return bool(CONTROL_TOKEN.sub("", before).strip()) and not opener


def drop_control_tokens(text: str) -> str:
    """Every control token gone, code included: the closed strip that stands in when the
    control-token pass fails, so a fallback never saves a leaked token."""
    return CONTROL_TOKEN.sub("", text)


def _strip_piece(piece: str) -> str:
    """One stretch of reply text without its control tokens; inline code keeps them."""
    pieces: list[str] = []
    cursor = 0
    for code in _INLINE_CODE.finditer(piece):
        pieces.append(CONTROL_TOKEN.sub("", piece[cursor : code.start()]))
        pieces.append(code.group(0))
        cursor = code.end()
    pieces.append(CONTROL_TOKEN.sub("", piece[cursor:]))
    return _BLANK_RUN.sub("\n\n", "".join(pieces))


async def until_control_run(
    tokens: AsyncIterator[str], asked: str | None = None
) -> AsyncGenerator[str]:
    """``tokens`` until one control token repeats outside code, then no more: the stream is
    left unread and closed by its caller, and its usage is estimated at settle as for a
    stop. A run in a fence or `inline` code a reply quotes, closed or still open, is text.
    ``asked``: the user's message; when it says nothing of tokens, templates or markup, the
    stream also ends at the first turn-ending token after some reply, where the saved reply
    is cut (``strip_control_tokens``), so the two agree."""
    unasked, roles = _asked_reads(asked)
    text, sent = "", 0
    async for token in tokens:
        text += token
        # From the text still held: a turn end waiting for its line stays in reach however
        # long the line runs (review of #2789).
        start = max(0, min(sent, len(text) - len(token)) - 200)
        stop, wait = _stops(text, start, unasked=unasked, roles=roles)
        if stop is not None:
            # The reply's words before a turn end in this piece are the reply's (review of
            # #2789: " 32 s.\n</assistant>" in one piece lost "32 s.").
            if unasked and stop > sent:
                yield text[sent:stop]
            return
        if not unasked:
            sent = len(text)
            yield token
            continue
        # A token's start at the end waits for the piece after it, and a turn end in a span
        # still open waits for its line to say whether the span closes (review of #2789).
        partial = _PARTIAL.search(text, sent)
        hold = min(
            partial.start() if partial is not None else len(text),
            wait if wait is not None else len(text),
        )
        if hold > sent:
            yield text[sent:hold]
            sent = hold
    stop, _wait = _stops(text, max(0, sent - 200), unasked=unasked, roles=roles, ended=True)
    end = len(text) if stop is None or not unasked else stop
    if sent < end:
        yield text[sent:end]


def _asked_reads(asked: str | None) -> tuple[bool, bool]:
    """What the user's message lets the cut do, the same for the stream and the saved reply:
    end at a turn-ending token (it says nothing of tokens or templates), and at a role tag
    too (nothing of markup either). Unknown (None): neither."""
    unasked = asked is not None and _TEMPLATE_TALK.search(asked) is None
    return unasked, unasked and _MARKUP_TALK.search(asked or "") is None


def _stops(
    text: str, start: int, *, unasked: bool, roles: bool, ended: bool = False
) -> tuple[int | None, int | None]:
    """Where the stream stops (the first run, or, ``unasked``, turn end after some reply,
    outside code from ``start``), and where it must wait: the backtick of a span still open
    on a line still streaming, whose turn end is code only if the span closes. A turn end is
    read as the saved cut reads it, a closed span or a fence being code and a stray backtick
    ("Press Ctrl+` to open it") none. ``ended``: no more text comes."""

    def in_code(at: int) -> bool:
        return _in_open_fence(text[:at]) or _in_inline_code(text, at)

    def quoted(at: int) -> bool:
        spans = _INLINE_CODE.finditer(text)
        return _in_open_fence(text[:at]) or any(span.start() <= at < span.end() for span in spans)

    runs = [run.start() for run in _RUN.finditer(text, start) if not in_code(run.start())]
    turns: list[int] = []
    waits: list[int] = []
    for at, role in _turn_ends(text, start, roles=roles) if unasked else []:
        if quoted(at) or not _ends_the_turn(text, at, role=role):
            continue
        backtick = _open_backtick(text, at)
        if backtick is not None and not ended and "\n" not in text[at:]:
            waits.append(backtick)
        else:
            turns.append(at)
    return min([*runs, *turns], default=None), min(waits, default=None)


def _open_backtick(text: str, at: int) -> int | None:
    """The backtick of a span opened on ``at``'s line before it and not closed there."""
    line_start = text.rfind("\n", 0, at) + 1
    found = _outside_inline_code(text[line_start:at]).rfind("`")
    return line_start + found if found >= 0 else None


def _in_open_fence(text: str) -> bool:
    fence = last_fence(text)
    return fence is not None and not fence.closed


# An `inline` span still open this far past its backtick is a stray backtick ("Press the `
# key"), not quoted code: a run a reply quotes follows its backtick closely.
_OPEN_SPAN_MAX = 80


def _in_inline_code(text: str, at: int) -> bool:
    """``at`` is inside `inline` code on its line: a closed span, or one just opened whose
    closing backtick has not streamed yet. A fence's line and a stray backtick are no span,
    so a run after them still ends the stream."""
    line_start = text.rfind("\n", 0, at) + 1
    line_end = text.find("\n", at)
    line = text[line_start : len(text) if line_end == -1 else line_end]
    if read_fence_marker(line) is not None:
        # A fence's own line ("```" closing a block): its backticks open no span.
        return False
    at -= line_start
    cursor = 0
    for span in _INLINE_CODE.finditer(line):
        if span.start() >= at:
            break
        if at < span.end():
            return True
        cursor = span.end()
    opener = line.find("`", cursor, at)
    return opener != -1 and at - opener <= _OPEN_SPAN_MAX
