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

Code, inline code, links and every fence (a card, a chart's data) are never touched. The
letters cut are the script's own; its punctuation goes only beside them (a full-width colon
after them goes too).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any

from app.modules.chat.markdown_regions import map_prose_outside_fences
from app.modules.turn_reading.script_names import StrayScriptName, names_script_language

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

# Spans of a prose line the pass never reads: inline code, a link's target, a bare URL.
_KEPT_SPAN = re.compile(r"`[^`\n]*`|\]\([^)\s]*\)|<?https?://[^\s>)]+>?")
# Where a line's own text begins: its indentation and a list, heading or quote marker.
_LINE_LEAD = re.compile(r"[ \t]*(?:(?:[-*+]|\d+[.)]|#{1,6}|>)[ \t]+)?")
# A line left with nothing but its markers (and a colon or comma) once the run went.
_EMPTIED = re.compile(r"[ \t]*(?:(?:[-*+]|\d+[.)]|#{1,6}|>)[ \t]*)?[:,.;]?[ \t]*")
# Bold and italic markers, longest first.
_EMPHASIS = ("**", "__", "*", "_")
# What wraps a run with nothing else inside: both sides go with it.
_PAIRS = (
    ("**", "**"), ("__", "__"), ("(", ")"), ("[", "]"), ('"', '"'), ("“", "”"),
    ("\u2018", "\u2019"), ("«", "»"), ("*", "*"), ("'", "'"),
)  # fmt: skip
_OPENERS = "([{/\"'“\u2018«"
# Punctuation that closes onto the word before it: no space in front.
_CLOSERS = ",.;:!?)]}…%"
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
    prose = map_prose_outside_fences(text, lambda block: _KEPT_SPAN.sub(" ", block))
    if not _is_stray(prose, script):
        return text
    return map_prose_outside_fences(text, lambda block: _cut_block(block, script))


def _turn_uses(ctx: StreamContext, script: _Script) -> bool:
    line = ctx.user_message_content or ""
    if names_script_language(line, script.name) or _sends_a_photo(ctx.prompt_messages):
        return True
    return any(script.letter.search(text) for text in _turn_texts(ctx))


def _turn_texts(ctx: StreamContext) -> Iterable[str]:
    yield ctx.user_message_content or ""
    yield ctx.stored_user_message or ""
    for row in ctx.recent_messages or ():
        yield str(getattr(row, "content", "") or "")
    for message in ctx.prompt_messages:
        content = message.get("content")
        if isinstance(content, str):
            yield content
        elif isinstance(content, list):
            yield from (str(part.get("text") or "") for part in content if isinstance(part, dict))


def _sends_a_photo(messages: list[dict[str, Any]]) -> bool:
    """The turn's own line carries a picture, which may show the script."""
    users = [message for message in messages if message.get("role") == "user"]
    content = users[-1].get("content") if users else None
    return isinstance(content, list) and any(
        isinstance(part, dict) and part.get("type") == "image_url" for part in content
    )


def _is_stray(prose: str, script: _Script) -> bool:
    """A few letters among many of other scripts, none beside a script that writes them."""
    if script.beside and re.search(f"[{script.beside}]", prose):
        return False
    found = len(script.letter.findall(prose))
    letters = sum(char.isalpha() for char in prose)
    return 0 < found and found * 5 < letters


def _cut_block(block: str, script: _Script) -> str:
    lines: list[str] = []
    for line in block.split("\n"):
        if not script.letter.search(line):
            lines.append(line)
            continue
        cut = _outside_kept_spans(line, script)
        if line.strip() and _EMPTIED.fullmatch(cut):
            continue
        lines.append(cut)
    return "\n".join(lines)


def _outside_kept_spans(line: str, script: _Script) -> str:
    """The line's runs cut between its kept spans; only its first piece starts the line."""
    parts: list[str] = []
    last = 0
    for span in _KEPT_SPAN.finditer(line):
        parts.append(_cut_runs(line[last : span.start()], script, line_start=last == 0))
        parts.append(span.group(0))
        last = span.end()
    parts.append(_cut_runs(line[last:], script, line_start=last == 0))
    return "".join(parts)


def _cut_runs(piece: str, script: _Script, *, line_start: bool) -> str:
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
        head, used = _join(head, piece[match.end() :], line_start=line_start, ending=ending)
        last = match.end() + used
    return head + piece[last:]


def _join(head: str, rest: str, *, line_start: bool, ending: str = "") -> tuple[str, int]:
    """``head`` and ``rest`` where a run between them went, and how much of ``rest`` went
    with it: what wrapped the run alone, a slash it stood on one side of, a doubled space."""
    if line_start and _LINE_LEAD.fullmatch(head):
        # At the line's start: its text starts on the word after the run.
        kept = rest.lstrip(_BLANK + ",;:./")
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
    used = len(rest) - len(right)
    if line_start and _LINE_LEAD.fullmatch(left):
        return left, used
    if ending and left[-1:] not in ("", *_CLOSERS) and (not right or right[0] not in _CLOSERS):
        return left + ending + (" " if right else ""), used
    tight = not right or right[0] in _CLOSERS or _opens(left) or _closes(left, right)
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
