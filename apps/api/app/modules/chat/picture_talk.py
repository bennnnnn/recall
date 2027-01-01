"""A reply's sentences that deny or offer the pictures the server drew beside it.

A picture a message asks for is the server's to draw (``figure_turn``, ``drawing_turn``), and
the reply model is told never to speak of it. Two Pro replies (2026-11-27) spoke of it anyway,
falsely beside the pictures drawn under them: "The app has no scene for a block sliding down an
incline in this setup, so here is the picture in words", "The app's picture of the Atwood setup
appears with this reply", "I can draw the three graphs for the first 3 seconds if you want them
as pictures".

The cut is narrow, because a reply's other sentences about pictures are content. A sentence
goes, whole, only when all of these hold (``owed_picture`` calls this once a picture asked for
is drawn):

- it says the app cannot draw or show a picture ("I can't draw diagrams here", "the app has
  no scene for this"), says the app's picture appears with the reply, or offers to draw one
  on the reader's say-so ("I can draw the graphs if you want them", "Shall I sketch it?");
- the kind of picture it names, a graph or a diagram, is one the reply shows;
- it holds nothing else. A leading denial can also be removed on its own, leaving
  a coordinated explanation intact. A reference to motion without a picture noun
  needs an actual animated payload, not just a still diagram.

An offer of a flowchart in the picture's place ("I can explain it, or provide a Mermaid
flowchart of the process") goes too. An offer of code to draw or animate it goes too, whatever
picture it names, and so does a
program that draws or animates (``without_drawing_code``: matplotlib, turtle, a canvas) with
the short line that leads into it: "I can provide the Python code ... to animate a simple
pendulum" came with a matplotlib program beside the app's own pendulum (2026-12-02).

Every other sentence stays whole and as written: a sentence about the user's own app, a chart
of their data, teaching ("I'd draw the free-body diagram first if you solve these by hand"),
and words about a kind of picture the reply does not show. A reply that shows no picture keeps
them all but its denials (the line says it once), and gets the line that says the picture was
not drawn. Fences, tables and quotes are
never read.
"""

from __future__ import annotations

import json
import re
from collections.abc import Set as AbstractSet
from typing import Literal

from app.modules.turn_reading.coding import is_programming_turn
from app.modules.turn_reading.diagrams import is_mermaid_question
from app.modules.turn_reading.see_request import asks_to_see_it, asks_to_see_moving
from app.services.text.md_fence_scan import iter_fences, line_fences
from app.services.text.text_normalize import REPLY_SENTENCE_BREAK

Kind = Literal["graph", "diagram"]

# A picture by name, and the kinds of picture each names.
_GRAPH_WORDS = r"graphs?|plots?|charts?|curves?"
_DIAGRAM_WORDS = (
    r"diagrams?|pictures?|figures?|scenes?|sketch(?:es)?|drawings?|images?|illustrations?"
    r"|animations?|simulations?|videos?(?:\s+files?)?"
)
_PICTURE = rf"(?:{_GRAPH_WORDS}|{_DIAGRAM_WORDS})"
# A straight or a curly apostrophe: models write both.
_APOS = r"['\u2019]"
_NOT = rf"(?:can{_APOS}t|cannot|can\s+not|couldn{_APOS}t|could\s+not|doesn{_APOS}t|won{_APOS}t)"
_SHOWS = r"(?:draw|sketch|plot|render|show|display|animate|produce|create|generate|play)"
# The app speaking of its own pictures, as the prompt names it: "the app has no scene for
# this", "the app can't draw the graph", "the app's picture of the setup appears".
_THE_APP = re.compile(
    rf"\b(?:the|this)\s+app\s+(?:has|have)\s+no\s+(?:\w+\s+){{0,2}}?{_PICTURE}\b"
    rf"|\b(?:the|this)\s+app\s+{_NOT}\s+{_SHOWS}\b[^.!?]{{0,40}}?\b{_PICTURE}\b"
    rf"|\b(?:the|this)\s+app{_APOS}s\s+{_PICTURE}\b[^.!?]{{0,60}}?\b(?:appears?|is\s+(?:shown"
    r"|drawn|attached|below|above)|comes?\s+with)\b"
    # "It only produces a static diagram": beside a scene that moves (live, 2026-12-02).
    rf"|\b(?:the\s+app|it)\s+(?:only|just)\s+(?:produces?|shows?|draws?|gives?|makes?)\s+an?\s+"
    r"(?:static|still)"
    rf"\s+{_PICTURE}\b",
    re.IGNORECASE,
)
# The reply saying it cannot draw: "I can't draw diagrams here", "I'm unable to render it".
_DENIAL = (
    rf"\bI\s*(?:{_NOT}|am\s+unable\s+to|{_APOS}m\s+unable\s+to|am\s+not\s+able\s+to"
    rf"|{_APOS}m\s+not\s+able\s+to)\s+"
)
_CANNOT = re.compile(
    rf"{_DENIAL}{_SHOWS}\b[^.!?]{{0,60}}?\b{_PICTURE}\b",
    re.IGNORECASE,
)
# An offer to draw, asked ("Want me to sketch it?", "Shall I plot the graphs?") or on the
# reader's say-so ("I can draw the three graphs if you want them as pictures"). A plan the
# reply carries out ("I'll show the working") or teaching ("I'd draw the free-body diagram
# first if you solve these by hand") is no offer.
_OFFER_ASKED = re.compile(
    r"\b(?:(?:do\s+you\s+)?want\s+me\s+to|shall\s+I|should\s+I|would\s+you\s+like\s+me\s+to"
    rf"|let\s+me\s+know\s+if\s+you\s+(?:want|would\s+like|need)\s+me\s+to)\s+(?:also\s+)?{_SHOWS}\b",
    re.IGNORECASE,
)
_OFFER_IF = re.compile(
    rf"\b(?:I\s*(?:can|could|{_APOS}ll|will|{_APOS}d|would)(?:\s+(?:also|gladly|happily))?"
    rf"|happy\s+to)\s+{_SHOWS}\b[^.!?]*\b(?:if\s+you(?:{_APOS}d)?\s+(?:want|like|would\s+like"
    r"|prefer|need)|on\s+request|just\s+ask)\b",
    re.IGNORECASE,
)
# An offer of code to draw or animate it ("I can provide the Python code using matplotlib
# that you can run to animate a simple pendulum"): beside the app's own picture, no answer.
_OFFER_CODE = re.compile(
    rf"\b(?:I\s*(?:can|could|{_APOS}ll|will|{_APOS}d|would)|happy\s+to|here\s+is|here{_APOS}s)\b"
    r"[^.!?]{0,60}?\b(?:code|script|program)\b[^.!?]{0,100}?"
    r"\b(?:draw|animate|plot|simulate|visuali[sz]e|render)",
    re.IGNORECASE,
)
# An offer of a flowchart in the picture's place ("I can explain it, or provide a Mermaid
# flowchart of the process"): beside the app's own picture, no answer (live, 2026-12-03).
_OFFER_FLOWCHART = re.compile(
    rf"\b(?:I\s*(?:can|could|{_APOS}ll|will)|happy\s+to)\b[^.!?]*"
    r",?\s+(?:or|instead)\s+(?:I\s+can\s+)?(?:provide|give|create|make|draw|generate|show)\b"
    r"[^.!?]*\b(?:mermaid|flow\s*chart)",
    re.IGNORECASE,
)
_NAMES: dict[Kind, re.Pattern[str]] = {
    "graph": re.compile(rf"\b(?:{_GRAPH_WORDS})\b", re.IGNORECASE),
    "diagram": re.compile(rf"\b(?:{_DIAGRAM_WORDS})\b", re.IGNORECASE),
}
# Content of its own: a number, an equation, or a clause after "but".
_CONTENT = re.compile(r"\d|=|\bbut\b", re.IGNORECASE)
# A list item's or a numbered line's lead, kept with the rest of its line.
_LEAD = re.compile(r"[ \t]*(?:(?:[-*+]|\d{1,3}[.)])[ \t]+)?")
# Lines no sentence is read in: a table row, a quote, an indented block.
_SKIPPED_STARTS = ("|", ">", "    ", "\t")


_DENIED_ACTION = re.compile(_DENIAL, re.IGNORECASE)


def _has_motion(text: str) -> bool:
    """Require actual atom transfers or a moving body's sampled path."""
    for fence in iter_fences(text):
        if not fence.closed or fence.lang not in {"chem_scene", "simulation"}:
            continue
        try:
            data = json.loads(text[fence.body_start : fence.body_end])
        except (ValueError, RecursionError):
            continue
        if not isinstance(data, dict):
            continue
        if fence.lang == "chem_scene":
            if data.get("transfers"):
                return True
            continue
        bodies = data.get("bodies")
        if isinstance(bodies, list) and any(
            isinstance(b, dict) and isinstance(b.get("path"), list) and len(b["path"]) > 1
            for b in bodies
        ):
            return True
    return False


def _denies_motion(clause: str) -> bool:
    """Only an implicit reference to the animation. Keep other subjects and conditions."""
    action = _DENIED_ACTION.match(clause)
    if not action or _CONTENT.search(clause):
        return False
    request = clause[action.end() :].strip().rstrip(".!?")
    # A verb with a pronoun and at most one modifier. Never strip a second
    # clause, another named object or a condition on the simulation.
    words = request.split()
    if len(words) > 3 or not all(word.isalpha() for word in words):
        return False
    core = " ".join(words[:2])
    return asks_to_see_moving(core) and asks_to_see_it(core)


def without_picture_talk(
    text: str,
    drawn: AbstractSet[Kind],
    *,
    offers: bool = True,
    code: bool = True,
    flowcharts: bool = True,
) -> str:
    """``text`` without the sentences that deny or offer a kind of picture it shows
    (``drawn``: ``owed_picture.drawn_kinds``); ``text`` itself when none does, or when
    nothing else would be left."""
    moving = "diagram" in drawn and _DENIED_ACTION.search(text) is not None and _has_motion(text)
    owners = line_fences(text)
    lines = text.split("\n")
    out: list[str] = []
    changed = False
    # A line wholly cut: the next one's "However," turned away from it too.
    turned = False
    for index, line in enumerate(lines):
        if owners[index] is not None or line.startswith(_SKIPPED_STARTS) or not line.strip():
            out.append(line)
            continue
        lead_match = _LEAD.match(line)
        lead = lead_match.group(0) if lead_match else ""
        sentences = REPLY_SENTENCE_BREAK.split(line[len(lead) :])
        kept: list[str] = []
        cut, after_cut = False, turned
        for sentence in sentences:
            # Keep the explanation after a coordinated denial. Only split a leading
            # denial, never quoted speech or a clause containing its own calculation.
            parts = _CONTRAST.split(sentence, maxsplit=1)
            denies_motion = moving and _denies_motion(parts[0])
            if denies_motion and len(parts) == 1:
                cut = after_cut = True
                continue
            if (
                len(parts) == 2
                and parts[1].strip()
                and (
                    denies_motion
                    or (
                        (_CANNOT.match(parts[0]) or _THE_APP.match(parts[0]))
                        and _denies_or_offers(parts[0], drawn, offers=False, code=False)
                    )
                )
            ):
                kept.append(_without_turn(parts[1], standalone=True))
                continue
            if _denies_or_offers(sentence, drawn, offers=offers, code=code, flowcharts=flowcharts):
                cut = after_cut = True
                continue
            # "However, I can explain ..." turned away from the sentence that went.
            kept.append(_without_turn(sentence) if after_cut and not kept else sentence)
        turned = cut and not kept
        if kept != sentences:
            changed = True
        if not cut and kept == sentences:
            out.append(line)
            continue
        if kept:
            out.append(lead + " ".join(kept))
            continue
        # A whole paragraph that went leaves one blank line, not two; a paragraph's first line
        # that went leaves the rest of its paragraph a paragraph of its own.
        after = lines[index + 1] if index + 1 < len(lines) else ""
        if out and not out[-1].strip() and not after.strip():
            out.pop()
    result = "\n".join(out).lstrip("\n")
    return result if changed and result.strip() else text


# A sentence's turn from the one before it: "However, I can ...", "I can, however, ...".
_TURN = re.compile(
    r"^(?:however|instead|but)\s*,\s*|(?<=^I can), however,|(?<=^I can) instead,",
    re.IGNORECASE,
)


_CONTRAST = re.compile(r",\s+but\s+", re.IGNORECASE)
_WORD_START = re.compile(r"[a-z]{2,}\b")


def _without_turn(sentence: str, *, standalone: bool = False) -> str:
    """``sentence`` without its turn from a sentence that went, its first letter raised."""
    plain = _TURN.sub("", sentence, count=1)
    if plain == sentence and not standalone:
        return sentence
    # Only an ordinary word is raised: "v stays", "g acts" and "pH" keep their letters.
    return plain[:1].upper() + plain[1:] if _WORD_START.match(plain) else plain


def _denies_or_offers(
    sentence: str,
    drawn: AbstractSet[Kind],
    *,
    offers: bool = True,
    code: bool = True,
    flowcharts: bool = True,
) -> bool:
    """The sentence only denies or offers a kind of picture ``drawn`` holds."""
    if _CONTENT.search(sentence) is not None:
        return False
    if code and drawn and _OFFER_CODE.search(sentence) is not None:
        return True
    if flowcharts and offers and drawn and _OFFER_FLOWCHART.search(sentence) is not None:
        return True
    found = _THE_APP.search(sentence) or _CANNOT.search(sentence)
    if found is None and offers:
        found = _OFFER_ASKED.search(sentence) or _OFFER_IF.search(sentence)
    if found is None:
        return False
    words = sentence[found.start() :]
    return any(_NAMES[kind].search(words) is not None for kind in drawn)


# A program that draws or animates (plotting and graphics libraries), in a fence of code.
_CODE_LANGS = frozenset(
    {"python", "py", "python3", "javascript", "js", "html", "css", "svg", "matlab", ""}
)
_DRAWS = re.compile(
    r"\b(?:matplotlib|pyplot|turtle|pygame|vpython|manim|tkinter|plotly|p5|createCanvas"
    r"|getContext|FuncAnimation)\b"
    r"|@(?:-webkit-)?keyframes\s+[-\w]+\s*\{|<(?:canvas|svg)\b",
    re.IGNORECASE,
)
_LEADS_INTO_CODE = re.compile(r"[:]\s*$")
_SHORT_LEAD = 240


_NAMES_CODE = re.compile(r"\b(?:code|script|program|programs)\b", re.IGNORECASE)


def reply_draws_it(text: str) -> bool:
    """The picture asked for is the reply's own: code that draws it, or a flowchart."""
    return asks_for_code(text) or is_mermaid_question(text)


def asks_for_code(line: str) -> bool:
    """The message asks about code, or for a program: "plot y = x^2 using matplotlib",
    "give me the python code to plot this". Its code is the answer, never a substitute."""
    return (
        is_programming_turn(line)
        or _DRAWS.search(line) is not None
        or _NAMES_CODE.search(line) is not None
    )


def presents_only(lead: str) -> bool:
    """A short one-line paragraph that only presents what follows ("Here is the code:",
    "Its JSON description:"): no number, no "=", no fence. One that holds the answer ("The
    period is T = 2.0 s. To animate it, run:") is content (review of #2718)."""
    return (
        bool(lead)
        and len(lead) < _SHORT_LEAD
        and "\n" not in lead
        and "```" not in lead
        and _LEADS_INTO_CODE.search(lead) is not None
        and _CONTENT.search(lead) is None
    )


def without_drawing_code(text: str) -> str:
    """``text`` without the programs it offers to draw or animate the picture with, and the
    short paragraph that leads into each ("Here is the code:"): beside the app's own
    picture of it they are a substitute, never the answer (physics round, 2026-12-02)."""
    spans: list[tuple[int, int]] = []
    for fence in iter_fences(text):
        body = text[fence.body_start : fence.body_end]
        if not fence.closed or fence.lang.lower() not in _CODE_LANGS or not _DRAWS.search(body):
            continue
        start = fence.start
        head = text[:start].rstrip()
        cut = head.rfind("\n\n") + 2 if "\n\n" in head else 0
        lead = head[cut:].strip()
        if presents_only(lead):
            start = cut
        spans.append((start, fence.end))
    for start, end in reversed(merged_spans(spans)):
        text = text[:start] + text[end:]
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n" if spans else text


def merged_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Spans that overlap as one: two flowcharts may each take the paragraph between them,
    and cut one after the other the second cut's end would run past the text (review)."""
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
