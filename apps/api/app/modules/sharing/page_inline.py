"""One line of a shared chat as safe HTML: code, maths, links, bold, italic, struck text.

Every character the chat holds is escaped; the only tags are the ones written here. Code
spans and maths are lifted out first (their text is never read as markdown), each kept
behind a placeholder of private-use characters the input is cleaned of, then links and
emphasis are read on the escaped text. A link is http(s) or mailto, opens away from the
page and passes no referrer. Maths is its TeX, escaped, in an element the page's KaTeX
draws (``data-tex``); without scripts the TeX shows as written. Linear scans only.
"""

from __future__ import annotations

import html
import re

_OPEN = ""
_CLOSE = ""
_PLACEHOLDER = re.compile(f"{_OPEN}(\\d+){_CLOSE}")

# A markdown link to http(s) or mailto, or a bare http(s) address. Read on escaped text,
# where neither bracket nor parenthesis is changed, so the address is already escaped for
# its attribute. No other scheme makes a link. An address never holds a placeholder: put
# back inside ``href``, a code span's or maths' tag would close the attribute.
_LINK = re.compile(
    r"\[([^\[\]\n]{1,500})\]\(((?:https?://|mailto:)[^\s()<>"
    + _OPEN
    + _CLOSE
    + r"]{1,2000})\)"
    + r"|(https?://[^\s<>()"
    + _OPEN
    + _CLOSE
    + r"]{1,2000})"
)
_BARE_TAIL = ".,;:!?'\""
_BOLD = re.compile(r"\*\*([^*\n]{1,2000})\*\*")
_STRUCK = re.compile(r"~~([^~\n]{1,2000})~~")
_ITALIC = re.compile(r"(?<![\w*])\*([^*\s][^*\n]{0,2000})\*(?![\w*])")

_LINK_ATTRS = 'rel="nofollow noopener noreferrer" target="_blank"'


def math_html(tex: str, *, display: bool) -> str:
    """TeX for the page's KaTeX to draw: escaped, and its own text without scripts."""
    tag = "div" if display else "span"
    kind = "math-display" if display else "math-inline"
    flag = "1" if display else "0"
    return (
        f'<{tag} class="{kind}" data-tex data-display="{flag}">{html.escape(tex.strip())}</{tag}>'
    )


class _Held:
    """HTML kept behind placeholders until the line is done."""

    def __init__(self) -> None:
        self.pieces: list[str] = []

    def hold(self, piece: str) -> str:
        self.pieces.append(piece)
        return f"{_OPEN}{len(self.pieces) - 1}{_CLOSE}"

    def restore(self, text: str) -> str:
        # A link's words may hold maths: a few passes put every piece back.
        for _ in range(3):
            if _OPEN not in text:
                break
            text = _PLACEHOLDER.sub(lambda match: self.pieces[int(match.group(1))], text)
        return text


def _closing_dollar(text: str, start: int) -> int:
    """The ``$`` closing inline maths opened at ``start``, or -1 (a price, not maths).

    Pandoc's rule: no space just inside either sign, and no digit right after the closer,
    so "$5 and $10" stays text.
    """
    if start + 1 >= len(text) or text[start + 1].isspace():
        return -1
    end = text.find("$", start + 1)
    while end > 0 and text[end - 1] == "\\":
        end = text.find("$", end + 1)
    if end < 0 or text[end - 1].isspace():
        return -1
    if end + 1 < len(text) and text[end + 1].isdigit():
        return -1
    return end


def _code_span(text: str, start: int, held: _Held) -> tuple[str, int] | None:
    run = start
    while run < len(text) and text[run] == "`":
        run += 1
    ticks = text[start:run]
    end = text.find(ticks, run)
    while end >= 0 and text[end + len(ticks) : end + len(ticks) + 1] == "`":
        end = text.find(ticks, end + len(ticks) + 1)
    if end < 0:
        return None
    code = text[run:end]
    return held.hold(f"<code>{html.escape(code)}</code>"), end + len(ticks)


def _math_span(text: str, start: int, held: _Held) -> tuple[str, int] | None:
    """Maths opened at ``start`` (``$``, ``$$``, ``\\(`` or ``\\[``), or None."""
    pairs = (("$$", "$$", True), ("\\[", "\\]", True), ("\\(", "\\)", False))
    for opener, closer, display in pairs:
        if text.startswith(opener, start):
            end = text.find(closer, start + len(opener))
            if end < 0 or end == start + len(opener):
                return None
            tex = text[start + len(opener) : end]
            return held.hold(math_html(tex, display=display)), end + len(closer)
    if text[start] == "$":
        end = _closing_dollar(text, start)
        if end < 0:
            return None
        return held.hold(math_html(text[start + 1 : end], display=False)), end + 1
    return None


def _lift_spans(text: str, held: _Held) -> str:
    """Code spans and maths behind placeholders; ``\\$`` a plain dollar."""
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        found: tuple[str, int] | None = None
        if char == "`":
            found = _code_span(text, index, held)
        elif char == "\\" and text.startswith("\\$", index):
            found = ("$", index + 2)
        elif char in "$\\":
            found = _math_span(text, index, held)
        if found is None:
            out.append(char)
            index += 1
        else:
            out.append(found[0])
            index = found[1]
    return "".join(out)


def _link(match: re.Match[str], held: _Held) -> str:
    label, address, bare = match.group(1), match.group(2), match.group(3)
    if bare is not None:
        trimmed = bare.rstrip(_BARE_TAIL)
        if trimmed.endswith("&quot") or trimmed.endswith("&#x27"):
            trimmed = trimmed.rsplit("&", 1)[0]
        anchor = f'<a href="{trimmed}" {_LINK_ATTRS}>{trimmed}</a>'
        return held.hold(anchor) + bare[len(trimmed) :]
    return held.hold(f'<a href="{address}" {_LINK_ATTRS}>{_emphasis(label)}</a>')


def _emphasis(escaped: str) -> str:
    escaped = _BOLD.sub(r"<strong>\1</strong>", escaped)
    escaped = _STRUCK.sub(r"<del>\1</del>", escaped)
    return _ITALIC.sub(r"<em>\1</em>", escaped)


def inline_html(text: str) -> str:
    """One run of text as safe HTML."""
    held = _Held()
    clean = text.replace(_OPEN, "").replace(_CLOSE, "")
    escaped = html.escape(_lift_spans(clean, held), quote=True)
    linked = _LINK.sub(lambda match: _link(match, held), escaped)
    return held.restore(_emphasis(linked))
