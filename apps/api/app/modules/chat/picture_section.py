"""Where a picture the server drew goes in the reply: under the empty heading the reply gave
it, when its description left one ("### Graph" over "---"), else under the reply.

Both picture passes ask it: the reply's described pictures (``drawing_turn``) and the
figure read's picture (``figure_turn``). "Graph y = 2^x - 1" got an empty "### Graph" with
the graph at the reply's end (STEM round, 2026-12-06).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.modules.chat.picture_fences import GRAPH_LANGS
from app.services.text.md_fence_scan import iter_fences, line_fences

# A picture by name: a diagram, a chart, a graph, a figure, a sketch, a setup.
NAMES_A_PICTURE = re.compile(
    r"\b(?:diagrams?|flow\s*charts?|charts?|graphs?|plots?|pictures?|figures?|sketch|setup"
    r"|structures?|molecules?|representation|illustration|animation|simulation)\b",
    re.IGNORECASE,
)
# A heading's name for each kind of picture; a sketch, a figure or a picture is either.
_NAMES_A_GRAPH = re.compile(r"\b(?:graphs?|plots?|(?<!flow )(?<!flow-)charts?)\b", re.IGNORECASE)
_NAMES_A_DIAGRAM = re.compile(
    r"\b(?:diagrams?|flow[ -]?charts?|structures?|molecules?|setup|animation|simulation)\b",
    re.IGNORECASE,
)
HEADING = re.compile(r"(#{1,6})[ \t]")
_RULE = re.compile(r"(?:[-*_][ \t]*){3,}")


def reply_blocks(text: str) -> list[tuple[str, bool]]:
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


def into_its_section(text: str, pictures: Sequence[str]) -> str | None:
    """``text`` with each of ``pictures`` (fences, in order) under the first heading that
    names its kind and has nothing under it ("### Graph" straight over "---" or the next
    heading): the section the reply wrote that picture's description in, which went. A
    graph goes under a graph, a plot or a chart, any other picture under the other names;
    a sketch, a figure or a picture takes either kind once no heading names its own. A
    picture with no free heading of its kind shares the one an earlier picture of its kind
    took, else goes under the reply. None when no picture finds a heading."""
    blocks = reply_blocks(text)
    sections = [at for at in range(len(blocks)) if _empty_picture_heading(blocks, at)]
    under: dict[int, list[str]] = {}
    rest: list[str] = []
    for picture in pictures:
        at = _section_for(picture, sections, blocks, under)
        if at is None:
            rest.append(picture.strip())
        else:
            under.setdefault(at, []).append(picture.strip())
    if not under:
        return None
    kept: list[str] = []
    for at, (block, _fenced) in enumerate(blocks):
        kept += [block, *under.get(at, [])]
    return "\n\n".join([*kept, *rest]).strip() + "\n"


def _empty_picture_heading(blocks: list[tuple[str, bool]], at: int) -> bool:
    block, fenced = blocks[at]
    own = HEADING.match(block) if not fenced and "\n" not in block else None
    if own is None or NAMES_A_PICTURE.search(block) is None:
        return False
    after, after_fenced = blocks[at + 1] if at + 1 < len(blocks) else ("", False)
    heading = HEADING.match(after) if not after_fenced else None
    return (
        not after
        or (not after_fenced and _RULE.fullmatch(after.strip()) is not None)
        or (heading is not None and len(heading[1]) <= len(own[1]))
    )


def _section_for(
    picture: str, sections: list[int], blocks: list[tuple[str, bool]], under: dict[int, list[str]]
) -> int | None:
    """The heading ``picture`` goes under: a free one naming its kind, else a free one naming
    either kind, else one an earlier picture of its kind took; None when none fits."""
    graph = _is_graph(picture)

    def names(at: int) -> set[bool]:
        heading = blocks[at][0]
        kinds = set()
        if _NAMES_A_GRAPH.search(heading):
            kinds.add(True)
        if _NAMES_A_DIAGRAM.search(heading):
            kinds.add(False)
        return kinds

    free = [at for at in sections if at not in under]
    own = next((at for at in free if graph in names(at)), None)
    either = next((at for at in free if not names(at)), None)
    shared = next((at for at in sections if at in under and _is_graph(under[at][0]) == graph), None)
    return own if own is not None else either if either is not None else shared


def _is_graph(picture: str) -> bool:
    fence = next(iter_fences(picture.strip()), None)
    return fence is not None and fence.lang in GRAPH_LANGS
