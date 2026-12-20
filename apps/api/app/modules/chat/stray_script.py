"""Letters of a script nothing in the chat uses, cut from a reply's prose.

The everyday model wrote Chinese inside replies in other languages: "your address or地址/zip
changes" (2026-12-13), and Burmese letters inside Amharic ones. The owner, 2026-12-14: "cut
the chinese characters unless it is teaching chinese or something". So a reply's prose
loses the Chinese characters (and the Burmese letters) a turn has no use for, and the gap
they leave reads as a sentence: "your address or zip changes".

A script stays whenever the turn could want it:

- anything the turn read holds it: the user's line, the chat's earlier messages (a lesson's
  characters, kept, carry the next turn), the prompt (a saved fact, a document, a search);
- the user's line names its language, country or writing, in any app language
  (``turn_reading.script_names``: "how do you say hello in Mandarin?", "en japonés");
- the user's line is a photo, which may show it;
- it is no stray: a fifth or more of the reply's letters, or Chinese beside Japanese kana or
  Korean (that is Japanese or Korean text, which this pass leaves alone either way).

Code (a fence, an indented block, inline code of any backtick run), links (their text and
title too), bare URLs and every fence (a card, a chart's data) are never touched. The
letters cut are the script's own; its punctuation goes only beside them (a full-width colon
after them goes too).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING

from app.modules.chat.markdown_regions import map_prose_outside_fences
from app.modules.chat.prompt_photos import holds_a_photo
from app.modules.turn_reading.script_names import StrayScriptName, names_script_language
from app.services.text.inline_code import read_inline_code_span

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.turn_prep import StreamContext


@dataclass(frozen=True)
class _Script:
    name: StrayScriptName
    # The script's letters, and the punctuation it writes beside them (a class's body each).
    letters: str
    marks: str = ""
    # Text in a script this one is written beside: its letters there are no stray.
    beside: str = ""

    @cached_property
    def letter(self) -> re.Pattern[str]:
        return re.compile(f"[{self.letters}]")

    @cached_property
    def run(self) -> re.Pattern[str]:
        """A run of the script: letters and marks, single words apart ("地址 邮编")."""
        any_ = f"[{self.letters}{self.marks}]"
        return re.compile(f"[{self.letters}]{any_}*(?:[ \\t]+[{self.letters}]{any_}*)*")


_SCRIPTS = (
    _Script(
        "han",
        # CJK ideographs, extension A, compatibility ideographs, the supplementary planes.
        "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f",
        # Ideographic punctuation and full-width forms (the full stop, comma, colon, brackets).
        "\u3000-\u303f\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65",
        # Japanese kana, Korean hangul.
        "\u3040-\u30ff\u31f0-\u31ff\u1100-\u11ff\u3130-\u318f\uac00-\ud7af",
    ),
    _Script("myanmar", "\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f"),
)

# Spans of a prose line the pass never reads besides inline code (``read_inline_code_span``, a
# backtick run of any length): a whole link, its text the reader taps and any title, and a
# bare URL. Neither bracket part reads past a bracket, so a run of "](" stays linear.
_LINK_OR_URL = re.compile(r"!?\[[^\[\]\n]*\]\([^()\n]*\)|<?https?://[^\s>)]+>?")
# A list, heading or quote marker: a line's own text starts after it.
_MARKER = re.compile(r"[-*+]|\d{1,9}[.)]|#{1,6}|>")
# Bold and italic markers, longest first.
_EMPHASIS = ("**", "__", "*", "_")
# What wraps a run with nothing else inside: both sides go with it.
_PAIRS = (
    ("**", "**"), ("__", "__"), ("(", ")"), ("[", "]"), ('"', '"'), ("“", "”"),
    ("\u2018", "\u2019"), ("«", "»"), ("*", "*"), ("_", "_"), ("'", "'"),
)  # fmt: skip
_OPENERS = "([{/\"'“\u2018«"
# Punctuation that closes onto the word before it: no space in front. Amharic's and Hindi's
# stops and commas too ("ቀን ነው ဘယ်လို።" is "ቀን ነው።").
_CLOSERS = ",.;:!?)]}…%።፣፤፥፦।॥"
# What a cut leaves to open a line, or right after a bracket: it goes ("(地址, zip)" is "(zip)").
_LEADING_PUNCT = ",;:./"
_BLANK = " \t"
# A run's last mark that ends its clause stays, as its own: "the setting 地址。Then" is
# "the setting. Then".
_ENDINGS = {
    "\u3002": ".", "\uff0e": ".", "\uff01": "!", "\uff1f": "?", "\uff0c": ",", "\uff1b": ";",
    "\u3001": ",",
}  # fmt: skip


def cut_stray_scripts(state: FinalizeState) -> str:
    """The reply with each stray script's letters cut from its prose (the module docstring)."""
    if state.server_text:
        return state.text
    text = state.text
    for script in _SCRIPTS:
        if script.letter.search(text) and not _turn_uses(state.ctx, script):
            text = cut_script(text, script.name)
    return text


def cut_script(text: str, name: StrayScriptName) -> str:
    """``text``'s prose without the letters of the script ``name``, unless they are no stray."""
    script = next(item for item in _SCRIPTS if item.name == name)
    blocks: list[str] = []

    def keep(block: str) -> str:
        blocks.extend(_without_kept(line) for line, code in _code_lines(block) if not code)
        return block

    # The share is read from the prose alone: a code block's letters are no reply's words.
    map_prose_outside_fences(text, keep)
    if not _is_stray("\n".join(blocks), script):
        return text
    return map_prose_outside_fences(text, lambda block: _cut_block(block, script))


def _turn_uses(ctx: StreamContext, script: _Script) -> bool:
    """Anything the turn read holds the script; the user's line, or one before it, names its
    language ("how do you say thank you in Mandarin?", then "show me how it's written"); or a
    photo the model sees, this turn's or an earlier one put back, may show it."""
    if holds_a_photo(ctx.prompt_messages):
        return True
    if any(names_script_language(line, script.name) for line in _user_lines(ctx)):
        return True
    return any(script.letter.search(text) for text in _turn_texts(ctx))


def _read_rows(ctx: StreamContext) -> Iterable[object]:
    """The chat's rows the turn read, less the reply a regenerate redoes: the prompt leaves it
    out (``omit_message_ids``), and its own leak would keep the new reply's."""
    redone = ctx.regenerate_backup.message_id if ctx.regenerate_backup is not None else None
    for row in ctx.recent_messages or ():
        if redone is None or getattr(row, "id", None) != redone:
            yield row


def _user_lines(ctx: StreamContext) -> Iterable[str]:
    yield ctx.user_message_content or ""
    for row in _read_rows(ctx):
        if getattr(row, "role", None) == "user":
            yield str(getattr(row, "content", "") or "")


def _turn_texts(ctx: StreamContext) -> Iterable[str]:
    yield ctx.user_message_content or ""
    yield ctx.stored_user_message or ""
    for row in _read_rows(ctx):
        yield str(getattr(row, "content", "") or "")
    for message in ctx.prompt_messages:
        content = message.get("content")
        if isinstance(content, str):
            yield content
        elif isinstance(content, list):
            yield from (str(part.get("text") or "") for part in content if isinstance(part, dict))


def _is_stray(prose: str, script: _Script) -> bool:
    """A few letters among many of other scripts, none beside a script that writes them."""
    if script.beside and re.search(f"[{script.beside}]", prose):
        return False
    found = len(script.letter.findall(prose))
    letters = sum(char.isalpha() for char in prose)
    return 0 < found and found * 5 < letters


def _code_lines(block: str) -> Iterable[tuple[str, bool]]:
    """Each line of a prose block, and whether it is indented code: four spaces or a tab in,
    after a blank line or another such line."""
    code = False
    blank = True
    for line in block.split("\n"):
        code = (code or blank) and line.startswith(("    ", "\t")) and bool(line.strip())
        blank = not line.strip()
        yield line, code


def _kept_spans(line: str) -> Iterable[tuple[int, int]]:
    """Where the line's inline code, links and bare URLs are, in order."""
    index = 0
    while index < len(line):
        tick = line.find("`", index)
        stop = tick if tick >= 0 else len(line)
        found = _LINK_OR_URL.search(line, index, stop)
        if found is not None:
            yield found.start(), found.end()
            index = found.end()
            continue
        if tick < 0:
            return
        end = read_inline_code_span(line, tick)
        if end is not None:
            yield tick, end
            index = end
            continue
        index = tick + 1
        while index < len(line) and line[index] == "`":
            index += 1


def _without_kept(line: str) -> str:
    """The line with its kept spans blanked out: what the share is read from."""
    parts: list[str] = []
    last = 0
    for start, end in _kept_spans(line):
        parts.append(line[last:start])
        last = end
    parts.append(line[last:])
    return " ".join(parts)


def _cut_block(block: str, script: _Script) -> str:
    lines: list[str] = []
    for line, code in _code_lines(block):
        if code or not script.letter.search(line):
            lines.append(line)
            continue
        cut = _outside_kept_spans(line, script)
        if line.strip() and _emptied(cut):
            continue
        lines.append(cut)
    return "\n".join(lines)


def _line_lead(text: str, *, spaced: bool = True) -> bool:
    """``text`` is a line's indentation and at most one marker (with its space after it when
    ``spaced``): the line's own words have not begun."""
    body = text.lstrip(_BLANK)
    marker = body.rstrip(_BLANK)
    if not marker:
        return True
    if len(marker) > 10 or _MARKER.fullmatch(marker) is None:
        return False
    return not spaced or len(marker) < len(body)


def _emptied(line: str) -> bool:
    """A line left with nothing but its marker (and a colon or comma) once the run went."""
    rest = line.strip(_BLANK)
    if _line_lead(rest, spaced=False):
        return True
    return rest[-1:] in tuple(":,.;") and _line_lead(rest[:-1], spaced=False)


def _outside_kept_spans(line: str, script: _Script) -> str:
    """The line's runs cut between its kept spans; only its first piece starts the line, and
    each piece knows what follows it ("Visit 地址 https://…" keeps its space)."""
    parts: list[str] = []
    last = 0
    for start, end in _kept_spans(line):
        piece = line[last:start]
        parts.append(_cut_runs(piece, script, line_start=last == 0, after=line[start]))
        parts.append(line[start:end])
        last = end
    parts.append(_cut_runs(line[last:], script, line_start=last == 0, after=""))
    return "".join(parts)


def _cut_runs(piece: str, script: _Script, *, line_start: bool, after: str) -> str:
    marks = re.compile(f"[{script.marks}]") if script.marks else None
    head = ""
    last = 0
    for match in script.run.finditer(piece):
        start = match.start()
        # The script's punctuation just before the run goes with it (a full-width bracket).
        while marks is not None and start > last and marks.fullmatch(piece[start - 1]):
            start -= 1
        head += piece[last:start]
        ending = _ENDINGS.get(match.group()[-1], "")
        head, used = _join(
            head, piece[match.end() :], line_start=line_start, ending=ending, after=after
        )
        last = match.end() + used
    return head + piece[last:]


def _join(
    head: str, rest: str, *, line_start: bool, ending: str = "", after: str = ""
) -> tuple[str, int]:
    """``head`` and ``rest`` where a run between them went, and how much of ``rest`` went
    with it: what wrapped the run alone, a slash it stood on one side of, a doubled space.
    ``after`` is what follows ``rest`` on the line (a kept span's first mark)."""
    if line_start and _line_lead(head):
        # At the line's start: its text starts on the word after the run.
        kept = rest.lstrip(_BLANK + _LEADING_PUNCT)
        return head, len(rest) - len(kept)
    left = head.rstrip(_BLANK)
    right = rest.lstrip(_BLANK)
    unwrapped = True
    while unwrapped:
        unwrapped = False
        for opener, closer in _PAIRS:
            if (
                left.endswith(opener)
                and right.startswith(closer)
                and (opener != closer or left.count(opener) % 2 == 1)
            ):
                left = left[: -len(opener)].rstrip(_BLANK)
                right = right[len(closer) :].lstrip(_BLANK)
                unwrapped = True
                break
    # "or地址/zip" is "or zip"; "zip/地址/postcode" is "zip/postcode"; "zip/地址 code" is "zip code".
    if right.startswith("/"):
        right = right[1:].lstrip(_BLANK)
    elif left.endswith("/"):
        left = left[:-1].rstrip(_BLANK)
    if line_start and _line_lead(left, spaced=False):
        # "- **地址**: your street" is "- your street": the marker keeps its space.
        right = right.lstrip(_BLANK + _LEADING_PUNCT)
        return (left + " " if left.strip(_BLANK) else left), len(rest) - len(right)
    if left[-1:] in tuple("([{") and right[:1] in tuple(",;:"):
        right = right[1:].lstrip(_BLANK)
    used = len(rest) - len(right)
    nxt = right[:1] or after
    if ending and left[-1:] not in ("", *_CLOSERS) and nxt not in ("", *_CLOSERS):
        return left + ending + " ", used
    if ending and left[-1:] not in ("", *_CLOSERS) and not nxt:
        return left + ending, used
    tight = not nxt or nxt in _CLOSERS or _opens(left) or _closes(left, right)
    return left + ("" if tight else " "), used


def _opens(left: str) -> bool:
    """``left`` ends on something the next word sits against: a bracket, a slash, or a bold,
    italic or quote mark it opens and has not closed."""
    if not left:
        return False
    if left[-1] in _OPENERS and left[-1] not in "\"'":
        return True
    for marker in (*_EMPHASIS, '"', "'"):
        if left.endswith(marker):
            return left.count(marker) % 2 == 1
    return False


def _closes(left: str, right: str) -> bool:
    """``right`` starts on the bold or italic mark that closes one ``left`` opened: "**Address
    地址**" is "**Address**", never "**Address **", which shows its stars."""
    marker = next((item for item in _EMPHASIS if right.startswith(item)), None)
    return marker is not None and left.count(marker) % 2 == 1
