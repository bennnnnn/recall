"""Capitals that carry meaning, put back when a casual reply wrote them lowercase.

The casual tone ("like texting a smart friend") read to the free model as lowercase writing
(2026-10-24): "2h₂ + o₂ → 2h₂o", "0 k", "10°c". In chemistry and units a capital is
meaning, not style: h₂o is not a formula. Only that is changed: a formula with subscripts
(rebuilt from element symbols, so fe₂o₃ is Fe₂O₃ and co₂ is CO₂), a degree sign's C or F,
and a kelvin K after a number in a reply about kelvin. Code, maths, quotes, links, paths
and a reply that is bare JSON are left as written.

A subscript is not always chemistry: p₁v₁ = p₂v₂, n₁ sin θ₁ = n₂ sin θ₂, (h₂, k₂) and
"height h₂" are variables. A formula never writes ₁ or ₀, and a letter written with ₁
anywhere in the reply is a variable in its ₂ form too. A lone element (h₂, n₂) or a
product of single letters with one subscript (p₂v₂, h₂o₂) is read as chemistry only
beside a compound that can be nothing else (h₂o, co₂, c₆h₁₂o₆).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import lru_cache

from app.services.text.glyphs import SUBSCRIPT_DIGIT_GLYPHS
from app.services.text.md_fence_scan import iter_fences

_SINGLE = frozenset("hbcnofpskvyiwu")
_DOUBLE = frozenset(
    "he li be ne na mg al si cl ar ca sc ti cr mn fe co ni cu zn ga ge as se br kr rb sr zr nb "
    "mo tc ru rh pd ag cd in sn sb te xe cs ba la ce pr nd pm sm eu gd tb dy ho er tm yb lu hf "
    "ta re os ir pt au hg tl pb bi po at rn fr ra ac th pa np pu am cm bk cf es fm md no lr".split()
)
# Two-letter symbols that beat the one-letter split: SiO₂ not SIO₂, CuSO₄ not CUSO₄. CO₂,
# NO₂, HF and PO₄ split.
_PREFERRED = frozenset({"si", "cu", "pb", "sn", "ni", "sb"})
_MOLECULES = frozenset({"h₂", "o₂", "n₂", "cl₂", "f₂", "br₂", "i₂", "o₃", "p₄", "s₈"})
_SUBS = re.compile(f"[{SUBSCRIPT_DIGIT_GLYPHS}]+")
_TOKEN = re.compile(f"([a-z]+)([{SUBSCRIPT_DIGIT_GLYPHS}]*)")
_PART = re.compile(f"([{SUBSCRIPT_DIGIT_GLYPHS}()]+)")
# A letter indexed ₁ or ₀ anywhere ("p₁", "n₁") is a variable wherever it appears.
_INDEXED = re.compile(f"(?<![A-Za-z])([A-Za-z]+)[₀₁](?![{SUBSCRIPT_DIGIT_GLYPHS}])")
# A lowercase word that may be a formula: letters, subscript digits and brackets, read by
# ``_read``. One flat class, so a long word cannot backtrack.
_FORMULA = re.compile(rf"(?<![\w$\\])(\d*)([a-z(][a-z(){SUBSCRIPT_DIGIT_GLYPHS}]*)")
# No element run in a formula is longer than this ("mgcl", "nahco"); a longer word is prose.
_MAX_RUN = 8
_DEGREE = re.compile(r"°([cf])\b")
# "0 k", "273 k": a unit after a spaced number, not "2k + 1" or "2 k + 1".
_KELVIN = re.compile(r"(\d)(\s)k\b(?![\w'])(?!\s*[-+*/=^])")
# Left exactly as written: code, maths, quotes, links, paths, emails. A span that opens on
# $$, \(, \[ or a curly quote is matched by its opener alone (a named group) and closed by
# ``_Closers``: with a lazy ``.*?`` after each opener the pattern read on to the reply's end
# from every \( no \) followed (to its line's end from every “ no ” closed), so a reply of
# unclosed openers took the square of its length (104,000 characters: about 3 s).
_KEPT = re.compile(
    r"`[^`\n]*`|(?P<dollars>\$\$)|\$[^$\n]*\$|(?P<paren>\\\()|(?P<bracket>\\\[)"
    r"|\"[^\"\n]*\"|(?P<double>\u201c)|(?P<single>\u2018)|(?<!\w)'[^'\n]{1,80}'(?!\w)"
    r"|(?<!\S)[^\s/@\\]*[/@\\]\S*|\bwww\.\S+"
)
# What the alternatives after an opener match where its span does not close: an unclosed $$
# is kept as a $ span of nothing, and an opener after a blank may start a path ("\(a/b").
_AFTER_OPENER = re.compile(
    r"\$[^$\n]*\$|\"[^\"\n]*\"|(?<!\w)'[^'\n]{1,80}'(?!\w)"
    r"|(?<!\S)[^\s/@\\]*[/@\\]\S*|\bwww\.\S+"
)
# Each opener's closer: anywhere after it, or (the quotes) before its line ends.
_CLOSER = {"dollars": "$$", "paren": "\\)", "bracket": "\\]"}
_LINE_CLOSER = {"double": "\u201d", "single": "\u2019"}


class _Closers:
    """The next of each closer from a point, each read once: an opener with no closer after
    it has none after any later opener either, and the scan asks from points that only move
    forward, so a closer found answers every opener before it."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._found: dict[str, tuple[int, int]] = {}

    def next(self, mark: str, start: int) -> int:
        asked, found = self._found.get(mark, (-1, -1))
        if not (asked != -1 and asked <= start and (found == -1 or found >= start)):
            found = self._text.find(mark, start)
            self._found[mark] = (start, found)
        return found


def _close(found: re.Match[str], closers: _Closers) -> int | None:
    """Where the span an opener starts ends; None when nothing closes it."""
    kind, start = found.lastgroup or "", found.start()
    if kind in _LINE_CLOSER:
        close = closers.next(_LINE_CLOSER[kind], start + 1)
        line_end = closers.next("\n", start + 1)
        return None if close == -1 or -1 < line_end < close else close + 1
    close = closers.next(_CLOSER[kind], start + 2)
    return None if close == -1 else close + 2


def _kept_spans(text: str) -> Iterator[tuple[int, int]]:
    """What ``_KEPT`` held when its openers searched on: each span, left to right."""
    closers = _Closers(text)
    at = 0
    while (found := _KEPT.search(text, at)) is not None:
        start, end = found.start(), found.end() if found.lastgroup is None else None
        if end is None and (end := _close(found, closers)) is None:
            after = _AFTER_OPENER.match(text, start)
            end = after.end() if after is not None else None
        if end is None:
            at = start + 1
            continue
        yield start, end
        at = end


# Bounded: every lowercase word in every reply reaches here, so an unbounded cache grew
# with the vocabulary of every reply the process ever finalized.
@lru_cache(maxsize=4096)
def _elements(letters: str) -> tuple[str, ...] | None:
    """``letters`` as element symbols, single letters first ("co" is C O); None if not."""
    if not letters:
        return ()
    if letters[:2] in _PREFERRED and (rest := _elements(letters[2:])) is not None:
        return (letters[:2].capitalize(), *rest)
    if letters[0] in _SINGLE and (rest := _elements(letters[1:])) is not None:
        return (letters[0].upper(), *rest)
    if letters[:2] in _DOUBLE and (rest := _elements(letters[2:])) is not None:
        return (letters[:2].capitalize(), *rest)
    return None


def _read(body: str, indexed: frozenset[str]) -> tuple[str, bool] | None:
    """``body`` capitalized, and whether it can only be chemistry; None if no formula."""
    runs = _SUBS.findall(body)
    if not runs or any(run in ("₀", "₁") for run in runs):
        return None
    tokens = _TOKEN.findall(body)
    if any(sub and letters in indexed for letters, sub in tokens):
        return None
    out: list[str] = []
    symbols: list[str] = []
    for part in _PART.split(body):
        if not part or not part.isalpha():
            out.append(part)
            continue
        found = _elements(part) if len(part) <= _MAX_RUN else None
        if found is None:
            return None
        symbols.extend(found)
        out.append("".join(found))
    if len(symbols) == 1 and body.strip("()") not in _MOLECULES:
        return None
    # "p₂v₂", "h₂", "n₂": as much a variable as a molecule.
    uniform = all(len(letters) == 1 and sub for letters, sub in tokens) and len(set(runs)) == 1
    return "".join(out), len(symbols) > 1 and not uniform


def _formulas(text: str, indexed: frozenset[str], chemistry: bool) -> str:
    def replace(match: re.Match[str]) -> str:
        read = _read(match.group(2), indexed)
        if read is None or not (read[1] or chemistry):
            return match.group(0)
        return match.group(1) + read[0]

    return _FORMULA.sub(replace, text)


def _has_compound(text: str, indexed: frozenset[str]) -> bool:
    """Whether ``text`` holds a formula that can be nothing but chemistry."""
    for match in _FORMULA.finditer(text):
        read = _read(match.group(2), indexed)
        if read is not None and read[1]:
            return True
    return False


def _prose(text: str, kelvin: bool, indexed: frozenset[str], chemistry: bool) -> str:
    text = _formulas(text, indexed, chemistry)
    text = _DEGREE.sub(lambda m: "°" + m.group(1).upper(), text)
    if kelvin:
        text = _KELVIN.sub(lambda m: f"{m.group(1)}{m.group(2)}K", text)
    return text


def _outside_kept(text: str, kelvin: bool, indexed: frozenset[str], chemistry: bool) -> str:
    pieces, at = [], 0
    for start, end in _kept_spans(text):
        pieces.append(_prose(text[at:start], kelvin, indexed, chemistry))
        pieces.append(text[start:end])
        at = end
    pieces.append(_prose(text[at:], kelvin, indexed, chemistry))
    return "".join(pieces)


def _without_kept(text: str) -> str:
    """``text`` with each kept span a blank."""
    pieces: list[str] = []
    at = 0
    for start, end in _kept_spans(text):
        pieces += (text[at:start], " ")
        at = end
    pieces.append(text[at:])
    return "".join(pieces)


def restore_proper_case(text: str) -> str:
    """The reply with formulas and units capitalized; fences, code and quotes kept."""
    if text.lstrip().startswith(("{", "[")):
        return text  # a bare JSON reply is data the user asked for
    kelvin = "kelvin" in text.casefold()
    indexed = frozenset(letters.casefold() for letters in _INDEXED.findall(text))
    chemistry = _has_compound(_without_kept(text), indexed)
    pieces, at = [], 0
    for fence in iter_fences(text):
        pieces.append(_outside_kept(text[at : fence.start], kelvin, indexed, chemistry))
        body = text[fence.start : fence.end]
        # A plain fence the model put a formula in is prose: "2h₂ + o₂ → 2h₂o".
        pieces.append(_formulas(body, indexed, chemistry) if not fence.lang else body)
        at = fence.end
    pieces.append(_outside_kept(text[at:], kelvin, indexed, chemistry))
    return "".join(pieces)
