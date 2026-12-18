"""No control character but a newline or a tab in a model's reply.

A lens reply came back with ``\\x0crac{1}{f}`` and ``\\x0crac{10 <tab>imes 15}`` (STEM live
QA, 2026-12-17): the LaTeX ``\\frac`` and ``\\times`` read as the escapes ``\\f`` (form feed)
and ``\\t`` (tab) somewhere upstream of the app, so the phone drew "rac" and a gap. The
characters are in the provider's text as it reaches us, so the stream is cleaned where it
enters (``litellm_gateway``), and a reply is cleaned again before it is saved
(``finalize_passes``).

One rule: a control character that an escape writes (``\\a \\b \\f \\r \\t \\v``) right before
the rest of a LaTeX command that starts with its letter ("rac", "imes", "heta", "eta",
"ho", "ec") is that command's backslash and letter again, at a line's start too ("$$" over
"\\x0crac{a}{b}"); a tab opening a line is a code line's indent, never a command. Any other
control character but a newline and a tab goes (a carriage return before a newline too); a
tab stays, as a Makefile's recipe needs it (review of #3116).
"""

from __future__ import annotations

import re

# The letter each control character's escape writes.
_ESCAPED = {"\x07": "a", "\x08": "b", "\x0b": "v", "\x0c": "f", "\r": "r", "\t": "t"}
# The LaTeX commands a reply writes that start with one of those letters, as the rest after
# that letter. Two letters at least: a tab before "o" or "t" in code is no \to or \tt.
_REST = {
    "a": "alpha|approx|angle|arccos|arcsin|arctan|ast|aleph|arg",
    "b": "beta|bar|bf|binom|boldsymbol|bigl|bigr|bigg|big|bmod|bot|boxed|bullet|backslash"
    "|bigcup|bigcap|bm|begin|bra|braket",
    "f": "frac|forall|flat|frown|fbox",
    "r": "rho|rightarrow|rightleftharpoons|right|rm|rangle|rceil|rfloor|rvert|root",
    "t": "times|theta|tau|tanh|tan|textbf|textit|textrm|text|tfrac|tilde|top|triangle"
    "|therefore|tbinom",
    "v": "vec|varepsilon|varphi|vartheta|varpi|varrho|varsigma|vee|vert|vdots|vphantom",
}
_COMMAND = re.compile(
    "|".join(
        # A tab opening a line is code's own indent ("\ttimes = 3"); the other escapes are
        # never typed, so they are a command wherever they stand.
        ("(?<=[^\n\t])" if char == "\t" else "")
        + f"{re.escape(char)}(?P<{letter}>{'|'.join(name[1:] for name in _REST[letter].split('|'))})"
        for char, letter in _ESCAPED.items()
    )
    + r"(?![A-Za-z])"
)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
# What may still become a command: a control character and the letters after it, at the
# very end of a piece (``\Z``: "$" also ends before a last newline, which a held tail lost).
_OPEN_TAIL = re.compile(r"[\x07\x08\x0b\x0c\r\t][A-Za-z]{0,16}\Z")


def _restored(match: re.Match[str]) -> str:
    letter = next(name for name, rest in match.groupdict().items() if rest is not None)
    return f"\\{letter}{match.group(letter)}"


def without_control_chars(text: str, before: str = "") -> str:
    """``text`` with no control character but a newline or a tab (the module docstring); ``before``:
    the character the text follows, which decides whether a tab opens a line."""
    if _CONTROL.search(text) is None and "\t" not in text:
        return text
    lead = before[-1:] if before[-1:] not in ("", "\t") else "\n"
    text = _COMMAND.sub(_restored, lead + text)[1:].replace("\r\n", "\n")
    return _CONTROL.sub("", text)


class ControlChars:
    """The stream's pieces with no control character but a newline or a tab: a control character
    and the letters after it at a piece's end wait for the next piece, which may finish
    the command they begin."""

    def __init__(self) -> None:
        self._held = ""
        self._last = ""  # the last character let through

    def feed(self, piece: str) -> str:
        text = self._held + piece
        tail = _OPEN_TAIL.search(text)
        self._held = tail.group(0) if tail is not None else ""
        return self._out(text[: tail.start()] if tail is not None else text)

    def flush(self) -> str:
        held, self._held = self._held, ""
        return self._out(held)

    def _out(self, text: str) -> str:
        shown = without_control_chars(text, self._last)
        self._last = text[-1:] or self._last
        return shown
