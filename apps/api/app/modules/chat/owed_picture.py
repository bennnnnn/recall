# ruff: noqa: RUF001 - the lines are written in the app's languages (Turkish dotless i, Cyrillic)
"""A picture the turn's read asked for: drawn by the app, or said in one line not to be.

Every picture path (a solve's scene, a described ```draw block, a maths figure, a chart, a
molecule) asks the same read (``drawn_picture``) whether the message asks to see one, and
each may come back empty: a description that does not check, a chart whose numbers are not
the chat's, a setup no renderer draws. Seven of seven picture requests in a Grade 8 physics
round (2026-11-18) got nothing, with nothing said: a sentence claiming a graph, a Mermaid
flowchart of a hydraulic press, "I can't draw the rays myself". So, last of the picture
passes, the reply is held to what was asked:

- A Mermaid card stands in for no picture. Kept only when the message asks for a flowchart
  or another boxes-and-arrows diagram (``is_mermaid_question``), or when the read asks to
  see nothing: a request to draw, show or animate a thing or a motion is never answered as
  boxes (owner, 2026-11-18).
- A maths, physics or chemistry message whose read asks for a graph, a diagram or a molecule,
  and whose reply carries none of the app's pictures, gets one short line saying so, in the
  reply's language. The reply's text stays, but for its own denials of the picture and the
  programs it offers in its place (``picture_talk``); an empty reply is the line alone.

The saved reply then says what was drawn; the chat's summary reads the pictures it shows
from their fences (``compaction``).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal

from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.drawn_picture import DRAWN_PICTURES, answered_read
from app.modules.chat.figure_turn import shows_it
from app.modules.chat.finalize.finalize_subjects import fallback_text
from app.modules.chat.picture_fences import APP_PICTURES
from app.modules.chat.picture_talk import Kind as TalkKind
from app.modules.chat.picture_talk import (
    asks_for_code,
    without_drawing_code,
    without_picture_talk,
)
from app.modules.chat.reply_language import line_language
from app.modules.turn_reading.diagrams import is_mermaid_question
from app.services.text.md_fence_scan import iter_fences, line_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.turn_prep.context import StreamContext

Kind = Literal["graph", "diagram", "molecule"]

_MERMAID = "mermaid"

_NOT_DRAWN: dict[str, dict[Kind, str]] = {
    "en": {
        "graph": "I couldn't draw this graph.",
        "diagram": "I couldn't draw this diagram.",
        "molecule": "I couldn't draw this molecule.",
    },
    "es": {
        "graph": "No pude dibujar este gráfico.",
        "diagram": "No pude dibujar este diagrama.",
        "molecule": "No pude dibujar esta molécula.",
    },
    "fr": {
        "graph": "Je n'ai pas pu dessiner ce graphique.",
        "diagram": "Je n'ai pas pu dessiner ce schéma.",
        "molecule": "Je n'ai pas pu dessiner cette molécule.",
    },
    "pt": {
        "graph": "Não consegui desenhar este gráfico.",
        "diagram": "Não consegui desenhar este diagrama.",
        "molecule": "Não consegui desenhar esta molécula.",
    },
    "tr": {
        "graph": "Bu grafiği çizemedim.",
        "diagram": "Bu diyagramı çizemedim.",
        "molecule": "Bu molekülü çizemedim.",
    },
    "ru": {
        "graph": "Не удалось нарисовать этот график.",
        "diagram": "Не удалось нарисовать эту схему.",
        "molecule": "Не удалось нарисовать эту молекулу.",
    },
    "am": {
        "graph": "ይህን ግራፍ መሳል አልቻልኩም።",
        "diagram": "ይህን ሥዕላዊ መግለጫ መሳል አልቻልኩም።",
        "molecule": "ይህን ሞለኪውል መሳል አልቻልኩም።",
    },
    "hi": {
        "graph": "मैं यह ग्राफ़ नहीं बना पाया।",
        "diagram": "मैं यह आरेख नहीं बना पाया।",
        "molecule": "मैं यह अणु नहीं बना पाया।",
    },
}


def not_drawn_line(kind: Kind, language: str) -> str:
    """The line in ``language`` (English for one the app lacks)."""
    return _NOT_DRAWN.get(language, _NOT_DRAWN["en"])[kind]


def mermaid_stands_in(decision: TurnDecision | None, line: str) -> bool:
    """The read says the message asks to see a picture that is no boxes-and-arrows diagram:
    a maths, physics or chemistry picture, or anyone's photo or painting of a thing. A
    Mermaid card is then no answer to it. An everyday or code diagram or graph (an
    architecture, a process, a dependency graph) stays the model's to draw as one, and a
    message that names a flowchart, a flow or tree diagram, a mind map or another such
    diagram keeps it whatever its subject."""
    if decision is None or is_mermaid_question(line):
        return False
    # Asked to see the chat's problem, whatever picture the read names (review).
    if shows_it(decision):
        return True
    if decision.picture in (None, "none"):
        return False
    return decision.subject in READ_SUBJECTS or decision.picture in ("photo", "image")


def owed_kind(decision: TurnDecision | None, ctx: StreamContext) -> Kind | None:
    """The picture the app owes the turn: what the read says a maths, physics or chemistry
    message asks to see; or, with no read in, a picture the reply was asked to describe on
    the message's words (``drawing_turn``)."""
    if decision is None:
        return "diagram" if ctx.drawing is not None and ctx.drawing.asked == "words" else None
    if shows_it(decision) and decision.picture not in DRAWN_PICTURES:
        # Asked to see the chat's problem, its picture named none: still owed (review).
        return "molecule" if decision.subject == "chemistry" else "diagram"
    if decision.subject not in READ_SUBJECTS or decision.picture not in DRAWN_PICTURES:
        return None
    picture = decision.picture
    return picture if picture in ("graph", "diagram", "molecule") else None


def shows_a_picture(text: str) -> bool:
    """The reply carries one of the app's pictures."""
    return any(fence.closed and fence.lang in APP_PICTURES for fence in iter_fences(text))


# A picture by name: a diagram, a chart, a graph, a figure, a sketch, a setup.
_NAMES_A_PICTURE = re.compile(
    r"\b(?:diagrams?|flow\s*charts?|charts?|graphs?|plots?|pictures?|figures?|sketch|setup"
    r"|structures?|molecules?|representation|illustration|animation|simulation)\b",
    re.IGNORECASE,
)
# The kind of picture each app fence draws, for the line that says one was not drawn.
_MOLECULE_LANGS = frozenset({"smiles", "chemistry", "molecule", "molecule3d", "mol3d", "3dmol"})
_GRAPH_LANGS = frozenset({"graph", "plot", "chart", "vega", "vega-lite"})


def drawn_kinds(text: str) -> set[TalkKind]:
    """The kinds of the app's pictures ``text`` shows: "graph" for a curve or a chart,
    "diagram" for any other picture (a scene, a figure, a molecule)."""
    langs = {
        fence.lang for fence in iter_fences(text) if fence.closed and fence.lang in APP_PICTURES
    }
    kinds: set[TalkKind] = set()
    if langs & _GRAPH_LANGS:
        kinds.add("graph")
    if langs - _GRAPH_LANGS:
        kinds.add("diagram")
    return kinds


def dropped_kind(raw: str, text: str) -> Kind | None:
    """The kind of the picture the reply as written drew and the reply now shows none of: a
    pass took it out (a check it failed, a structure no renderer draws). None when the reply
    drew none, or still shows one."""
    if shows_a_picture(text):
        return None
    lang = next(
        (fence.lang for fence in iter_fences(raw) if fence.closed and fence.lang in APP_PICTURES),
        None,
    )
    if lang is None:
        return None
    if lang in _MOLECULE_LANGS:
        return "molecule"
    return "graph" if lang in _GRAPH_LANGS else "diagram"


# A short paragraph beside a flowchart that speaks of it ("That diagram is the simplest way
# to see it", "Here's the setup:"): it goes with the flowchart.
_SPEAKS_OF_IT = re.compile(
    rf"{_NAMES_A_PICTURE.pattern}|\b(?:above|below|shown)\b|:\s*$", re.IGNORECASE
)
# What a colon may still lead into once the picture is gone: a list, maths, a table (or a fence).
_LEADS_INTO = re.compile(r"[-*+]\s|\d+[.)]\s|\$\$|\\\[|\|")
_SHORT = 240


def without_flowcharts(text: str) -> str:
    """The reply with its Mermaid cards out, and the one short paragraph just before or
    after each that speaks of it."""
    spans: list[tuple[int, int]] = []
    for fence in iter_fences(text):
        if not fence.closed or fence.lang != _MERMAID:
            continue
        start, end = fence.start, fence.end
        head = text[:start].rstrip()
        cut = head.rfind("\n\n") + 2 if "\n\n" in head else 0
        lead = head[cut:].strip()
        if lead and len(lead) < _SHORT and _SPEAKS_OF_IT.search(lead):
            start = cut
        else:
            rest = text[end:]
            gap = len(rest) - len(rest.lstrip())
            stop = rest.find("\n\n", gap)
            tail = rest[gap : stop if stop >= 0 else len(rest)].strip()
            if not lead and tail and len(tail) < _SHORT and _SPEAKS_OF_IT.search(tail):
                end += stop if stop >= 0 else len(rest)
        spans.append((start, end))
    for start, end in reversed(_merged(spans)):
        text = text[:start] + text[end:]
    return re.sub(r"\n{3,}", "\n\n", text) if spans else text


def _merged(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Spans that overlap as one: two flowcharts may each take the paragraph between them,
    and cut one after the other the second cut's end would run past the text (review)."""
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def held_to_the_ask(
    text: str,
    ctx: StreamContext,
    language: str,
    *,
    dropped: Kind | None = None,
    took_out: bool = False,
) -> str:
    """The reply with no stand-in for the picture asked, and the line when none was drawn.
    ``dropped``: the kind of picture the reply as written drew, which a pass took out
    (``dropped_kind``); ``took_out``: a pass took a stand-in out of it (``took_out``)."""
    decision = answered_read(ctx.live_read)
    line = ctx.user_message_content or ""
    out = text
    if mermaid_stands_in(decision, line) and (no_flowcharts := without_flowcharts(out)) != out:
        out = no_flowcharts.strip()
    # A reply that was only a flowchart taken out, only its picture's description dropped,
    # or only its own picture a subject's check took out, says the picture was not drawn:
    # never an empty reply. A photo or a painting asked for is no drawing the app owes: its
    # reply keeps its words with no line (review).
    emptied = not out.strip() and (out != text or ctx.drawing is not None or dropped is not None)
    kind = owed_kind(decision, ctx) or ((dropped or "diagram") if emptied else None)
    if shows_a_picture(out):
        # Drawn as asked: the reply's words about drawing it ("the app has no scene for
        # this", "I can draw the graphs if you want") are false beside it (``picture_talk``).
        if owed_kind(decision, ctx) is None:
            return out
        # A program offered to draw or animate it is no answer beside it either.
        code = not asks_for_code(line)
        # A flowchart the message asks for is no stand-in, nor an offer of one.
        flowcharts = not is_mermaid_question(line)
        kept = without_picture_talk(
            _without_code(out, line), drawn_kinds(out), code=code, flowcharts=flowcharts
        )
        # Its leads into nothing go only where a stand-in came out: "Here's how to read the
        # graph:" over its own sections is a lead (review of #2718).
        return without_orphan_leads(kept) if took_out or kept != out else kept
    if kind is None:
        # A picture nobody asked for, taken out: a lead that presented it ("Here's its
        # structure:") would point at nothing, so it goes too. The line that says a picture
        # was not drawn answers only a message that asked for one: "I couldn't draw this
        # molecule" under a question that asked to see none read as a failure (chemistry
        # round, 2026-12-02). With no such lead the reply stands as it is.
        if dropped is None:
            return out
        placed = in_place_of_the_lead(out, "")
        return re.sub(r"\n{3,}", "\n\n", placed).strip() + "\n" if placed is not None else out
    # A request to see the chat's problem was answered in words what its picture shows:
    # said first, the line leads into them; after them it read as taking them back ("A
    # ball rises 20.4 m … I couldn't draw this diagram.", QA round 2026-11-22).
    note = not_drawn_line(kind, language)
    if owed_kind(decision, ctx) is not None:
        # The line says it was not drawn: the reply's own "I cannot animate this" beside it
        # says so twice, and a program offered in its place is no answer (2026-12-02). Its
        # other words stay, an offer among them.
        talk: TalkKind = "graph" if kind == "graph" else "diagram"
        code = not asks_for_code(line)
        out = without_picture_talk(_without_code(out, line), {talk}, offers=False, code=code)
    if shows_it(decision) and out.strip():
        # Still in place of a lead that presents the missing picture (review).
        placed = in_place_of_the_lead(out, note)
        return placed if placed is not None else f"{note}\n\n{out.strip()}\n"
    return with_the_line(out, note)


def _without_code(text: str, line: str) -> str:
    """The reply without the programs it offers to draw the picture with, unless the message
    asks about code ("give me the python code to plot this"): then the code is the answer."""
    return text if asks_for_code(line) else without_drawing_code(text)


def _leads_into(following: str) -> bool:
    """The paragraph after a lead is something it leads into: a list, maths, a table, a fence."""
    fence = next(iter_fences(following), None)
    return _LEADS_INTO.match(following) is not None or (fence is not None and fence.start == 0)


def with_the_line(text: str, note: str) -> str:
    """``text`` with ``note`` in place of the paragraph that presented the picture not drawn
    (a picture pass took the fence it led into, and its "Here is the graph:" would say one is
    shown just above the line saying none is), else after the text (review)."""
    placed = in_place_of_the_lead(text, note)
    if placed is not None:
        return placed
    return f"{text.rstrip()}\n\n{note}\n" if text.strip() else f"{note}\n"


_HEADING = re.compile(r"(#{1,6})[ \t]")


def without_orphan_leads(text: str) -> str:
    """``text`` without the paragraphs that present a picture and lead into nothing (the
    next block is a heading, another such lead or the end): the sketch, the flowchart or the
    description they led into went ("Here is the diagram:", then "The visual representation
    looks like this:" over a sketch in characters that came off; physics round,
    2026-12-02). A heading straight over a heading of its own level or above goes too: its
    section was the picture. A lead into prose, maths or a picture stays; fences are never
    read."""
    blocks = _blocks(text)
    kept: list[tuple[str, bool]] = []  # (block, is a fence), last first
    for block, fenced in reversed(blocks):
        after, after_fenced = kept[-1] if kept else ("", False)
        heading = _HEADING.match(after) if not after_fenced else None
        if not fenced and _presents(block) and (not after or heading is not None):
            continue
        own = _HEADING.match(block) if not fenced and "\n" not in block else None
        if own is not None and heading is not None and len(heading[1]) <= len(own[1]):
            continue
        kept.append((block, fenced))
    if len(kept) == len(blocks):
        return text
    return "\n\n".join(block for block, _fenced in reversed(kept)).strip() + "\n"


_RULE = re.compile(r"(?:[-*_][ \t]*){3,}")


def into_its_section(text: str, pictures: str) -> str | None:
    """``text`` with ``pictures`` under the first heading that names a picture and has
    nothing under it ("### Graph" straight over "---" or the next heading): the section the
    reply wrote its picture's description in, which went. None when there is none. "Graph
    y = 2^x - 1" got an empty "### Graph" with the graph at the reply's end (STEM round,
    2026-12-06)."""
    blocks = _blocks(text)
    for at, (block, fenced) in enumerate(blocks):
        own = _HEADING.match(block) if not fenced and "\n" not in block else None
        if own is None or _NAMES_A_PICTURE.search(block) is None:
            continue
        after, after_fenced = blocks[at + 1] if at + 1 < len(blocks) else ("", False)
        heading = _HEADING.match(after) if not after_fenced else None
        empty = (
            not after
            or (not after_fenced and _RULE.fullmatch(after.strip()) is not None)
            or (heading is not None and len(heading[1]) <= len(own[1]))
        )
        if not empty:
            continue
        kept = [b for b, _fenced in blocks]
        kept.insert(at + 1, pictures.strip())
        return "\n\n".join(kept).strip() + "\n"
    return None


def _presents(block: str) -> bool:
    lead = block.strip()
    return len(lead) < _SHORT and lead.endswith(":") and _NAMES_A_PICTURE.search(lead) is not None


def _blocks(text: str) -> list[tuple[str, bool]]:
    """The text's blocks in order: each fence whole, each run of prose lines between blank
    lines; with whether it is a fence."""
    owners = line_fences(text)
    lines = text.split("\n")
    blocks: list[tuple[str, bool]] = []
    current: list[str] = []
    owner = None

    def close() -> None:
        if current and any(line.strip() for line in current):
            blocks.append(("\n".join(current).strip("\n"), owner is not None))
        current.clear()

    for index, line in enumerate(lines):
        if owners[index] is not owner or (owner is None and not line.strip()):
            close()
            owner = owners[index]
        if owner is not None or line.strip():
            current.append(line)
    close()
    return blocks


def in_place_of_the_lead(text: str, note: str) -> str | None:
    """``text`` with ``note`` in place of a paragraph presenting a picture that is no longer
    there ("Here is the diagram of the circuit:"); None when no paragraph does."""
    parts = re.split(r"(\n[ \t]*\n)", text.strip())
    for at in range(0, len(parts), 2):
        lead = parts[at].strip()
        following = parts[at + 2].lstrip() if at + 2 < len(parts) else ""
        # A paragraph that presents a picture ("Here is the v-t graph of the motion:"): it
        # names one and ends on a colon, leading into what is no longer there.
        presents = lead.endswith(":") and _NAMES_A_PICTURE.search(lead) is not None
        if len(lead) < _SHORT and presents and not _leads_into(following):
            parts[at] = note
            return "".join(parts).strip() + "\n"
    return None


# The fences a reply's own stand-in for a picture is written in.
_STAND_IN_LANGS = frozenset(
    {"mermaid", "draw", "json", "circuit", "scene", "diagram", "python", "py", "javascript",
     "js", "html", "text", "txt", "plain", "ascii", ""}
)  # fmt: skip
# A line of a picture drawn in characters: two or more slashes.
_STROKED = re.compile(r"[/\\].*[/\\]")


def took_out(raw: str, text: str) -> bool:
    """A pass took one of the reply's stand-ins for a picture out: a flowchart, a program, a
    sketch or a description in a fence of its own, or a line of a sketch in characters."""
    for fence in iter_fences(raw):
        whole = raw[fence.start : fence.end]
        if fence.closed and fence.lang.lower() in _STAND_IN_LANGS and whole not in text:
            return True
    kept = set(text.split("\n"))
    return any(
        _STROKED.search(line) and "$" not in line and line not in kept for line in raw.split("\n")
    )


async def settle_owed_picture(state: FinalizeState) -> str:
    """Finalize's pass: ``held_to_the_ask`` on the reply, committed when it changed."""
    ctx = state.ctx
    # A reply cut off owes no picture: the phone says it was cut off and offers Continue,
    # and the picture may come with the rest (a length cut is no cancel, ``cut_off``). A
    # stopped reply saves as the user saw it. Either one left empty by a pass that took its
    # picture out still says so: never an empty reply.
    if (state.cut_off or state.user_stopped) and state.text.strip():
        return state.text
    locale = ctx.user.locale if ctx.user is not None else None
    language = line_language(ctx.user_message_content or "", locale)
    # A picture of the reply's own that a pass took out is said not drawn, in the reply's
    # language, where the reply would be empty or its lead would point at nothing.
    text = held_to_the_ask(
        state.text,
        ctx,
        language,
        dropped=dropped_kind(state.raw, state.text),
        took_out=took_out(state.raw, state.text),
    )
    if text != state.text:
        # Committed, so a later pass that falls back keeps the line.
        state.committed = fallback_text(text, server_text=state.server_text)
    return text
