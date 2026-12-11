"""How a reply is laid out, read from its Markdown, and whether that is the shape its kind wants.

The owner's shape for every informational reply (2026-11-26): a short intro, a title, the
main items numbered or bulleted with a **bold** name and a short explanation, each item's
members as a nested list under it, subtitles for sections, the key words bold. A one-line
fact stays a line or two; a conversation stays a few plain lines; a maths or physics
workout keeps its own worked layout with its answer card. ``format_eval`` sends
``format_corpus.json`` through the real chat stream and judges each reply here.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Kinds an informational reply answers, laid out to be scanned.
STRUCTURED = frozenset({"overview", "explain", "howto", "tips", "compare", "picks"})
# Kinds whose items have no order: bullets, never numbers (owner, 2026-12-11).
_UNORDERED = frozenset({"overview", "tips"})

_FENCE = re.compile(r"^```.*?^```[^\n]*$", re.MULTILINE | re.DOTALL)
_HEADING = re.compile(r"^(#{1,6})\s+\S")
_ITEM = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$")
_NUMBERED = re.compile(r"^\d+[.)]\s")
_BOLD = re.compile(r"\*\*[^*\n]+\*\*")
# Flags are pairs of regional indicators (🇷🇺), below the pictographs.
_EMOJI = re.compile(r"[\U0001f1e6-\U0001f1ff\U0001f300-\U0001faff\u2600-\u27bf]")
# What may stand before an item's bold name: symbols (emoji, ⭐, ⏰), joiners, selectors, spaces.
_LEAD_CATEGORIES = frozenset({"So", "Sk", "Mn", "Cf", "Zs"})


def _without_lead(text: str) -> str:
    """``text`` without the emoji (a ZWJ sequence, a flag) and spaces before its first word."""
    start = 0
    while start < len(text) and unicodedata.category(text[start]) in _LEAD_CATEGORIES:
        start += 1
    return text[start:]


_SENTENCE = re.compile(r"[.!?](?:\s|$)")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")


@dataclass(frozen=True)
class Shape:
    """What a reply's Markdown holds, outside code and card fences."""

    intro: bool
    intro_sentences: int
    title: bool
    subtitles: int
    items: int
    numbered: int
    intro_bold: bool
    bold_labels: int
    nested: int
    bold: int
    emoji: int
    lines: int
    answer_card: bool
    steps_card: bool
    table: bool


def shape_of(reply: str) -> Shape:
    """The layout of ``reply``: its intro, headings, lists and emphasis."""
    answer_card = "```answer" in reply
    steps_card = "```steps" in reply
    text = _FENCE.sub("", reply)
    lines = [line for line in text.splitlines() if line.strip()]
    first = lines[0] if lines else ""
    intro = bool(first) and not (
        _HEADING.match(first) or _ITEM.match(first) or _TABLE_ROW.match(first)
    )
    headings = [len(m.group(1)) for line in lines if (m := _HEADING.match(line))]
    top = [m for line in lines if (m := _ITEM.match(line)) and not m.group(1)]
    nested = [m for line in lines if (m := _ITEM.match(line)) and m.group(1)]
    return Shape(
        intro=intro,
        intro_sentences=len(_SENTENCE.findall(first)) or (1 if intro else 0),
        title=any(level <= 2 for level in headings),
        subtitles=sum(1 for level in headings if level >= 3),
        items=len(top),
        numbered=sum(1 for line in lines if _NUMBERED.match(line)),
        intro_bold=intro and _BOLD.search(first) is not None,
        bold_labels=sum(1 for m in top if _without_lead(m.group(2)).startswith("**")),
        nested=len(nested),
        bold=len(_BOLD.findall(text)),
        emoji=len(_EMOJI.findall(text)),
        lines=len(lines),
        answer_card=answer_card,
        steps_card=steps_card,
        table=sum(1 for line in lines if _TABLE_ROW.match(line)) >= 3,
    )


def misses(kind: str, shape: Shape) -> list[str]:
    """What the reply's layout lacks for its kind; empty when it is the shape wanted."""
    found: list[str] = []
    if kind in STRUCTURED and (shape.steps_card or (kind == "compare" and shape.table)):
        # The app's step card is its own laid-out list, and a comparison's table its own
        # grid: each takes the list's place, under the short answer and the title (SCAN_LAYOUT).
        if not shape.intro:
            found.append("no intro")
        if not shape.title:
            found.append("no title")
    elif kind in STRUCTURED:
        if not shape.intro:
            found.append("no intro")
        elif shape.intro_sentences > 3:
            found.append("long intro")
        elif not shape.intro_bold:
            found.append("intro not bold")
        if not shape.title:
            found.append("no title")
        # Numbers only when order matters (owner, 2026-12-11): kinds and tips are bullets,
        # a how-to's steps are numbered.
        if kind in _UNORDERED and shape.numbered >= 2:
            found.append("unordered items numbered")
        if kind == "howto" and shape.items >= 2 and shape.numbered < 2:
            found.append("steps not numbered")
        if shape.items < 2 and shape.subtitles < 2:
            found.append("no main items")
        if shape.items >= 2 and shape.bold_labels * 5 < shape.items * 4:
            found.append("items without bold names")
        if kind == "overview" and shape.nested < 2:
            found.append("no nested members")
    elif kind == "fact":
        if shape.title or shape.subtitles:
            found.append("heading on a fact")
        if shape.lines > 4:
            found.append("fact too long")
        if not shape.bold:
            found.append("fact not bold")
    elif kind == "casual":
        if shape.title or shape.subtitles:
            found.append("heading in conversation")
        if shape.items or shape.nested:
            found.append("list in conversation")
    elif kind == "advice":
        # A short everyday answer: its opening line's key phrase bold (owner, 2026-12-11).
        if not shape.intro:
            found.append("no intro")
        elif not shape.intro_bold:
            found.append("intro not bold")
    elif kind == "maths" and not shape.answer_card:
        found.append("no answer card")
    return found
