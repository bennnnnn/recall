"""A ```draw block kept out of the live stream: the phone never sees a description.

On a maths turn asking to see a picture the reply may describe it in a ```draw block, JSON
the server checks and draws once the reply is done (``math.drawing``, ``figure_turn``).
The phone shows a fence it does not know as code, so the block is held back as it streams
and kept aside on the turn's accumulator; the text around it streams as it was written. A
line that could still become the block's opener waits for its end, so no opener goes out
in pieces. A block that never closes is never shown either.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from app.modules.chat.stream_accum import StreamAccum
from app.services.md_fence_scan import (
    FenceMarker,
    iter_fences,
    may_become_fence_line,
    read_fence_marker,
)

_LANG = "draw"


class DrawScan:
    """The one rule for what a ```draw block is, live and in a saved reply: a ```draw (or
    ~~~draw) line opens one outside any other fence ("````markdown" around an example keeps
    it as content), a bare fence line of either kind closes it, and one never closed runs to
    the reply's end. ``feed`` each piece; it returns the text around the blocks."""

    def __init__(self, keep: Callable[[str], None]) -> None:
        self._keep_body = keep
        self._line = ""
        # Part of the current line went out already: the rest of it is no fence line.
        self._mid = False
        self._outer: FenceMarker | None = None
        self._fence: FenceMarker | None = None
        self._body: list[str] = []

    def feed(self, chunk: str) -> str:
        self._line += chunk
        out: list[str] = []
        while "\n" in self._line:
            line, self._line = self._line.split("\n", 1)
            out.append(self._take(line, "\n"))
            self._mid = False
        if (
            self._line
            and self._fence is None
            and (self._mid or not may_become_fence_line(self._line))
        ):
            out.append(self._line)
            self._line, self._mid = "", True
        return "".join(out)

    def flush(self) -> str:
        """The stream ended: a line left over is read (a block's closer with no newline
        after it closes it); a block still open is kept, unshown."""
        line, self._line = self._line, ""
        sent = self._take(line, "") if line else ""
        if self._fence is not None:
            self._keep()
        return sent

    def _take(self, line: str, end: str) -> str:
        if self._mid:
            return line + end
        marker = read_fence_marker(line)
        if self._fence is not None:
            if marker is not None and not marker.info:
                self._keep()
            else:
                self._body.append(line)
            return ""
        if self._outer is not None:
            if marker is not None and marker.closes(self._outer):
                self._outer = None
            return line + end
        if marker is not None and marker.lang == _LANG:
            self._fence, self._body = marker, []
            return ""
        if marker is not None:
            self._outer = marker
        return line + end

    def _keep(self) -> None:
        body = "\n".join(self._body).strip()
        if body:
            self._keep_body(body)
        self._fence, self._body = None, []


def without_draw_blocks(text: str) -> tuple[str, list[str]]:
    """``text`` without its ```draw blocks, and their bodies: the rule the stream keeps."""
    bodies: list[str] = []
    scan = DrawScan(bodies.append)
    return scan.feed(text) + scan.flush(), bodies


# The fences a reply writes a picture's description in when it misnames its ```draw block:
# "```json", "```circuit", "```scene" (physics round, 2026-12-02: a vectors block in ```json
# and a circuit in ```circuit were shown as source above "I couldn't draw this diagram").
_MISNAMED = frozenset(
    {"", "json", "circuit", "scene", "diagram", "drawing", "picture", "figure", "wave",
     "vectors", "forces", "beam", "motion", "illustration", "field"}
)  # fmt: skip
_KIND = re.compile(r"^\s*\{")


# A short paragraph that presents the block ("Here is the JSON description for the circuit
# diagram:"): it goes with it.
_PRESENTS = re.compile(r":\s*$")
_SHORT_LEAD = 200


def _lead_start(text: str, start: int) -> int:
    """Where the block's presenting paragraph starts, else the block's own start."""
    head = text[:start].rstrip()
    cut = head.rfind("\n\n") + 2 if "\n\n" in head else 0
    lead = head[cut:].strip()
    presents = lead and len(lead) < _SHORT_LEAD and _PRESENTS.search(lead) and "\n" not in lead
    return cut if presents else start


def without_misnamed_draw_blocks(text: str) -> tuple[str, list[str]]:
    """``text`` without the descriptions written in another fence than ```draw (a JSON
    object naming its "kind"), and their bodies. Only for a turn that asked its reply to
    describe a picture, or asked to see one: elsewhere a JSON fence is content."""
    bodies: list[str] = []
    spans: list[tuple[int, int]] = []
    for fence in iter_fences(text):
        body = text[fence.body_start : fence.body_end].strip()
        if not fence.closed or fence.lang.lower() not in _MISNAMED or not _KIND.match(body):
            continue
        try:
            data = json.loads(body)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("kind"), str):
            bodies.append(body)
            spans.append((_lead_start(text, fence.start), fence.end))
    for start, end in reversed(spans):
        text = text[:start] + text[end:]
    return (re.sub(r"\n{3,}", "\n\n", text) if spans else text), bodies


class DrawFilter:
    """``feed`` each piece of the reply; it returns what the client may be sent. Each block
    is kept on the accumulator, at the place in the shown text it stood."""

    def __init__(self, accum: StreamAccum) -> None:
        self._accum = accum
        self._scan = DrawScan(lambda body: accum.drawings.append((len(accum.shown), body)))

    def feed(self, chunk: str) -> str:
        return self._scan.feed(chunk)

    def flush(self) -> str:
        return self._scan.flush()
