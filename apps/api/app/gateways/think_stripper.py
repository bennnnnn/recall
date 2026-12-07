"""Strip inline think fences from a streamed reply."""

from __future__ import annotations

# DeepSeek-R1 (and similar) emit inline think fences in `content`, plus a
# separate `reasoning_content` delta. Hex-encode the tags so a source rewrite
# cannot turn this filter into a no-op. Strip the fences from tokens; do not
# forward `reasoning_content` to the client (the chat UI must not show CoT).
THINK_OPEN = "\x3cthink\x3e"
THINK_CLOSE = "\x3c/think\x3e"
# Hold an unclosed think block this long while streaming. R1 CoT on even a
# short ask is often >4k chars; giving up early leaked the rest into the bubble.
THINK_MAX_OPEN_BUFFER = 65_536
# Held back at the end of the buffer so a tag split across chunks cannot leak.
_TAG_TAIL = len(THINK_CLOSE) - 1


class ThinkStripper:
    """Stateful filter that removes inline think fences from a token stream.

    Handles open/close tags split across chunks. Emits text outside think blocks
    unchanged; discards text inside. An unclosed think block is dropped on flush.
    A closing tag with no opening one is never shown; before any visible text
    has gone out, the text ahead of it is reasoning and is dropped too.
    """

    def __init__(self) -> None:
        self._buf = ""
        self._in_think = False
        self._released = False

    def _emit(self, out: list[str], text: str) -> None:
        if text:
            out.append(text)
            if text.strip():
                self._released = True

    @property
    def holding_thought(self) -> bool:
        """Text is held as reasoning: inside a think block."""
        return self._in_think

    def feed(self, chunk: str) -> str:
        # Inside a think block the held text was already searched for its close: only one
        # that ends in this chunk can be new. Searching all of it again on every chunk
        # was quadratic in the block (a 60k-character one cost 180 ms of event loop).
        searched = max(0, len(self._buf) - _TAG_TAIL)
        self._buf += chunk
        out: list[str] = []
        while True:
            if self._in_think:
                idx = self._buf.find(THINK_CLOSE, searched)
                if idx == -1:
                    if len(self._buf) > THINK_MAX_OPEN_BUFFER:
                        # Model forgot to close — give up on this block.
                        self._buf = ""
                        self._in_think = False
                    break
                self._buf = self._buf[idx + len(THINK_CLOSE) :]
                self._in_think = False
                searched = 0
                continue
            open_idx = self._buf.find(THINK_OPEN)
            close_idx = self._buf.find(THINK_CLOSE)
            if close_idx != -1 and (open_idx == -1 or close_idx < open_idx):
                if self._released:
                    self._emit(out, self._buf[:close_idx])
                self._buf = self._buf[close_idx + len(THINK_CLOSE) :]
                continue
            if open_idx == -1:
                safe = len(self._buf) - _TAG_TAIL
                if safe > 0:
                    self._emit(out, self._buf[:safe])
                    self._buf = self._buf[safe:]
                break
            self._emit(out, self._buf[:open_idx])
            self._buf = self._buf[open_idx + len(THINK_OPEN) :]
            self._in_think = True
            searched = 0
        return "".join(out)

    def flush(self) -> str:
        if self._in_think:
            self._buf = ""
            self._in_think = False
            return ""
        out = self._buf
        self._buf = ""
        return out
