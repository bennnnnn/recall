"""The reply's tokens on their way to the phone: scaffolding out, a ```worked block laid out.

A turn whose calculation no solver checked asks the model for its solution as a ```worked
block of records (``worked_solution``). ``WorkedFilter`` reads the block as it streams and
puts out the layout instead (``worked_render``): each record is laid out as soon as its
line ends, so the reply streams as it did, section by section, never as raw records. The
text around the block passes through unchanged. A block with no valid record is shown as
the model wrote it; a model that writes no block gets today's reply.

``ReplyFilter`` chains the scaffold filter and this one for ``stream_paths``. The text the
phone was sent stays a prefix of the reply: a record out of order (a given after the
substitution) would move what was drawn, so the saved reply takes the corrected text, and
``done`` carries it (``StreamAccum.rewritten``).
"""

from __future__ import annotations

import logging

from app.modules.chat.draw_stream import DrawFilter
from app.modules.chat.name_use import NameSpare, OpeningNameHold
from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.transport.stream_scaffold import ScaffoldFilter
from app.modules.chat.worked.worked_asks import fitted, plain_notes, worked_givens
from app.modules.chat.worked.worked_render import WorkedLayout, render_worked
from app.modules.chat.worked.worked_solution import (
    Answer,
    Formula,
    RecordModel,
    Step,
    assemble,
    read_language,
    read_record,
    with_check,
)
from app.modules.chat.worked.worked_text import units_in_working
from app.services.text.md_fence_scan import FenceMarker, read_fence_marker

logger = logging.getLogger(__name__)

_LANG = "worked"
_OPENERS = tuple(run * 3 + _LANG for run in "`~")
# A block that never closes is cut off here, so a runaway reply is not held forever.
MAX_BLOCK_CHARS = 16_000


def _may_open(partial: str) -> bool:
    """Whether a line still being written could become the block's opener."""
    compact = partial.replace(" ", "").replace("\t", "").lower()
    # Spaces alone may still lead to it; they are held too, so nothing drawn moves.
    return bool(partial) and any(opener.startswith(compact) for opener in _OPENERS)


class WorkedFilter:
    """Reads a reply as it streams; ``text`` is the reply with its block laid out."""

    def __init__(self, layout: WorkedLayout) -> None:
        self._layout = layout
        # The finished text: prose and closed blocks.
        self._done = ""
        self._line = ""
        # The open block: its fence, its records, its lines as written.
        self._fence: FenceMarker | None = None
        self._records: list[RecordModel] = []
        self._raw: list[str] = []
        self._raw_chars = 0
        # A check updates a record without changing the count. Invalidate
        # the layout on either kind of change.
        self._shown: str | None = ""
        self._check_target: Answer | None = None
        # A block closed at the length cap: its own closer line is dropped when it comes.
        self._cut_off: FenceMarker | None = None
        # A fence opened with no label: the block when its first line is one of its records.
        self._unnamed: tuple[FenceMarker, str] | None = None
        # Any other block, open: its closer is no opener.
        self._in_code: FenceMarker | None = None
        self.blocks = 0
        self.malformed = False
        # A block of givens alone, nothing worked and nothing answered: the model stopped.
        self.unworked = False
        # The app language a block's ``language`` record named (``worked_language``).
        self.language: str | None = None
        # Every block as laid out, in order: what lies outside them is the model's own
        # (``worked_again``).
        self.laid_out: list[str] = []

    @property
    def text(self) -> str:
        if self._fence is not None:
            if self._shown is None:
                self._shown = self._render(streaming=True)
            return self._done + self._shown
        held = self._unnamed is not None or _may_open(self._line)
        return self._done if held else self._done + self._line

    def feed(self, chunk: str) -> None:
        self._line += chunk
        while "\n" in self._line:
            line, self._line = self._line.split("\n", 1)
            self._take(line)
        if self._fence is not None and self._raw_chars > MAX_BLOCK_CHARS:
            # Its own closer, when it comes, would open a code block that swallows the rest.
            self._cut_off = self._fence
            self._close()

    def close(self) -> None:
        """The stream ended: a line left open is read, and an open block closes."""
        if self._line:
            line, self._line = self._line, ""
            if self._fence is not None or self._unnamed is not None or not _may_open(line):
                self._take(line, last=True)
            else:
                self._done += line
        if self._unnamed is not None:
            self._done += self._unnamed[1]
            self._unnamed = None
        if self._fence is not None:
            self._close()

    def _take(self, line: str, *, last: bool = False) -> None:
        end = "" if last else "\n"
        marker = read_fence_marker(line)
        if self._fence is None and self._cut_off is not None and marker is not None:
            if marker.closes(self._cut_off):
                self._cut_off = None
                return
        if self._unnamed is not None:
            # "```" then "language: en", "given: d_1 | 100 | m | …": the block without its
            # label, shown to the student as raw records (prompt round, 2026-12-28).
            opener, written = self._unnamed
            self._unnamed = None
            if read_language(line) is None and read_record(line) is None:
                self._done += written + line + end
                self._in_code = None if marker is not None and marker.closes(opener) else opener
                return
            self._open(opener)
        elif self._fence is None:
            if marker is not None and marker.info.strip().lower() == _LANG:
                self._in_code = None
                self._open(marker)
                return
            if self._in_code is not None:
                if marker is not None and marker.closes(self._in_code):
                    self._in_code = None
            elif marker is not None and not marker.info.strip():
                self._unnamed = (marker, line + end)
                return
            elif marker is not None:
                self._in_code = marker
            self._done += line + end
            return
        if self._fence is not None and marker is not None and marker.closes(self._fence):
            self._close()
            return
        language = read_language(line)
        if language is not None:
            # Never drawn, nor shown with the model's lines when the block has no records.
            self.language = language
            return
        self._raw.append(line)
        self._raw_chars += len(line) + 1
        record = read_record(line)
        if record is not None:
            self._records.append(record)
            self._check_target = record if isinstance(record, Answer) else None
            self._shown = None
        elif self._check_target is not None and line.strip():
            # An unreadable intervening record (including a malformed
            # answer) ends the association with the last valid answer.
            self._check_target = with_check(self._check_target, line)
            if self._check_target is not None:
                self._records[-1] = self._check_target
                self._shown = None

    def _open(self, fence: FenceMarker) -> None:
        self._fence = fence
        if self._done.strip() and not self._done.endswith("\n\n"):
            self._done += "\n" if self._done.endswith("\n") else "\n\n"

    def _render(self, *, streaming: bool) -> str:
        if not self._records:
            # Nothing read yet: while it streams, nothing to show; at its end, the model's
            # own lines (it wrote no records).
            return "" if streaming else "\n".join(self._raw).strip()
        try:
            records = units_in_working(self._records)
            if streaming:
                solution = worked_givens(assemble(plain_notes(records)))
                return render_worked(solution, self._layout, streaming=True)
            # Whole, its parts are fitted to the question's own (``worked_asks``).
            solution = fitted(records, self._layout.question_parts)
            return render_worked(solution, self._layout)
        except Exception:
            logger.exception("worked block failed to render; showing its lines")
            return "" if streaming else "\n".join(self._raw).strip()

    def _close(self) -> None:
        rendered = self._render(streaming=False)
        # A blank line after it: prose that follows is a paragraph of its own.
        self._done += f"{rendered}\n\n" if rendered else ""
        if self._records:
            self.blocks += 1
            self.unworked = not any(isinstance(r, Formula | Step | Answer) for r in self._records)
            self.laid_out.append(rendered)
            logger.info("worked block laid out records=%d", len(self._records))
        else:
            self.malformed = True
            logger.info("worked block had no records; shown as written")
        self._fence = None
        self._records = []
        self._raw = []
        self._raw_chars = 0
        self._shown = ""
        self._check_target = None


class ReplyFilter:
    """The scaffold filter, a ```draw block kept aside (``draw_stream``), then the worked
    block's layout when the turn asks for one.

    ``feed`` and ``flush`` return what to send next. Everything this filter returns is
    appended to ``accum.shown`` from ``start`` on, so when the reply's text stops
    extending what was sent, ``accum.shown`` from there is set to the text itself.
    """

    def __init__(
        self,
        accum: StreamAccum,
        layout: WorkedLayout | None,
        *,
        spare_name: NameSpare | None = None,
    ) -> None:
        self._scaffold = ScaffoldFilter()
        self._draw = DrawFilter(accum)
        # The user's name kept out of the opening as it streams (``name_use``).
        self._name = OpeningNameHold(spare_name) if spare_name else None
        self._worked = WorkedFilter(layout) if layout is not None else None
        self._accum = accum
        self._start = len(accum.shown)
        self._sent = ""

    def feed(self, token: str) -> str:
        visible = self._draw.feed(self._scaffold.feed(token))
        if self._name is not None:
            visible = self._name.feed(visible)
        if self._worked is None:
            return visible
        self._worked.feed(visible)
        self._accum.worked_language = self._worked.language
        self._accum.worked_layouts = tuple(self._worked.laid_out)
        return self._delta(self._worked.text)

    @property
    def malformed_worked_block(self) -> bool:
        """No block of the reply can be shown as a solution: none was read, or the only one
        stops at its givens with nothing after it (a riddle's reply ended on "q_7 = 5";
        homework round, 2026-12-28) and no value said before it."""
        worked = self._worked
        if worked is None:
            return False
        if worked.blocks == 1 and worked.unworked:
            before, _, after = worked.text.partition(worked.laid_out[0].strip())
            return not after.strip() and not any(char.isdigit() for char in before)
        return worked.malformed and not worked.blocks

    def flush(self) -> str:
        scaffold = self._scaffold.flush()
        tail = self._draw.feed(scaffold) + self._draw.flush()
        if self._name is not None:
            tail = self._name.feed(tail) + self._name.flush()
        if self._worked is None:
            return tail
        self._worked.feed(tail)
        self._worked.close()
        self._accum.worked_language = self._worked.language
        self._accum.worked_layouts = tuple(self._worked.laid_out)
        return self._delta(self._worked.text)

    def _delta(self, text: str) -> str:
        if text.startswith(self._sent):
            delta, self._sent = text[len(self._sent) :], text
            return delta
        # What was sent is no longer the reply's start: the reply is the text, and done
        # carries it to the phone. The list keeps its length, so a round's index into it
        # (a retract) still points where it did.
        replaced = len(self._accum.shown) - self._start
        self._accum.shown[self._start :] = [text, *([""] * max(0, replaced - 1))]
        self._accum.rewritten = True
        self._sent = text
        return ""
