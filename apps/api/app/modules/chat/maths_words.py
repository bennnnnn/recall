"""Words a reply set as maths letters, set upright as words: ``$discount_{rate}$``.

A model names a quantity in words and writes it as a symbol: ``discount_{rate}``,
``final_{price} = discounted \\times 1.08`` (Free, a shirt on sale, 2026-12-01). Drawn as
maths, each letter is an italic variable, "d·i·s·c·o·u·n·t" read as a product, under an
italic subscript. A word in maths is set as text, ``\\text{discount}_{\\text{rate}}``, as a
textbook sets one. What is a word is told by its shape, never a list of words: a run of five
letters or more ("price", "final"; ``vmax`` and ``emf`` stay symbols), a name of three or
more with a subscript of letters after it (``tax_{rate}``), and in a formula holding such a
word, a run of four ("rate", "time"). A symbol's subscript is its label and stays as the
textbook writes it (``v_{impact}``, ``P_{total}``). A command's name, the words of a word group
(``\\text{…}``, ``\\mathrm{…}``), an environment's name, a Greek letter typed as its name and
a function's name (``sinx``, ``max``) are never words here. An all-capitals run is an
acronym or a unit (``KE``, ``USD``) and stays as written.
"""

from __future__ import annotations

import re

from app.modules.chat.inline_code import read_inline_code_span
from app.modules.chat.markdown_regions import leave_prose_line, rewrite_fenced
from app.modules.chat.math_padding import maths_pair_end
from app.services.answer_fence import ANSWER_FENCE_LANGS, ANSWER_HEADER_LINES
from app.services.stem.latex_groups import group_end
from app.services.text.md_fence_scan import read_fence_marker

# Commands whose brace groups hold no maths: words, units, names and settings.
_NOT_MATHS = frozenset(
    {
        "text",
        "textrm",
        "textbf",
        "textit",
        "textsf",
        "texttt",
        "textnormal",
        "mathrm",
        "mathbf",
        "mathit",
        "mathsf",
        "mathtt",
        "mathcal",
        "mathbb",
        "mathfrak",
        "operatorname",
        "mbox",
        "ce",
        "pu",
        "begin",
        "end",
        "color",
        "textcolor",
        "colorbox",
        "label",
        "tag",
        "hspace",
        "vspace",
        "href",
        "url",
        "unit",
        "si",
        "SI",
    }
)
_GREEK = frozenset(
    (
        "alpha beta gamma delta epsilon varepsilon zeta theta vartheta iota kappa lambda "
        "sigma upsilon varphi omega Gamma Delta Theta Lambda Sigma Upsilon Omega"
    ).split()
)
# A function's name a model typed without its backslash, alone or run into its argument.
_FUNCTION = re.compile(
    r"(?:(?:arc)?(?:sin|cos|tan|sec|csc|cot)h?|log|ln|exp|lim|max|min|det|sup|inf|gcd|lcm|mod)"
    r"[a-z]?"
)
_RUN = re.compile(r"[A-Za-z]+")
_COMMAND = re.compile(r"\\([A-Za-z]+)")
# A subscript of letters after a word: "_{rate}" or "_rate".
_WORD_SCRIPT = re.compile(r"_(?:\{([A-Za-z]{2,})\}|([A-Za-z]{2,}))")
# A card line that is maths, not words alone.
_MATHS_MARK = re.compile(r"[_^=\\]")
_WORD_LETTERS = 5
_NAME_LETTERS = 3
_BESIDE_A_WORD = 4


def _a_word(run: str, least: int, *, named: bool = False) -> bool:
    """A run of letters that reads as a word: lower case, or capitalised ("Area"). A name
    with a subscript of words is one whatever it starts with ("cost_{total}")."""
    if len(run) < least or not (run.islower() or (run[0].isupper() and run[1:].islower())):
        return False
    function = _FUNCTION.fullmatch(run.lower()) is not None
    return run not in _GREEK and not (function and not (named and len(run) > _NAME_LETTERS))


def _words_in(tex: str) -> bool:
    """A formula that writes a word as a symbol, which makes its shorter runs words too."""
    return any(
        _a_word(run.group(0), _WORD_LETTERS)
        or (
            _a_word(run.group(0), _NAME_LETTERS, named=True)
            and _WORD_SCRIPT.match(tex, run.end()) is not None
        )
        for run in _maths_runs(tex)
    )


def _maths_runs(tex: str) -> list[re.Match[str]]:
    """Each run of letters in ``tex`` that maths draws as letters: not a command's name and
    not inside a group that holds no maths."""
    runs: list[re.Match[str]] = []
    at = 0
    while at < len(tex):
        command = _COMMAND.match(tex, at)
        if command is not None:
            at = _past_arguments(tex, command) if command.group(1) in _NOT_MATHS else command.end()
            continue
        if tex[at] == "\\":
            at += 2
            continue
        if tex[at] in "_^":
            # A symbol's script is its label, as a textbook writes it (v_{impact}, P_{total});
            # a word name's own subscript is set with it (``upright_words``).
            script = _RUN.match(tex, at + 1)
            at = group_end(tex, at + 1) if tex[at + 1 : at + 2] == "{" else at + 1
            at = script.end() if script is not None else at
            continue
        run = _RUN.match(tex, at)
        if run is not None:
            runs.append(run)
            at = run.end()
            continue
        at += 1
    return runs


def _past_arguments(tex: str, command: re.Match[str]) -> int:
    """Past a command's brace groups (and an option in brackets before them)."""
    at = command.end()
    while at < len(tex):
        while at < len(tex) and tex[at] == " ":
            at += 1
        if at < len(tex) and tex[at] == "[":
            close = tex.find("]", at)
            at = close + 1 if close > 0 else len(tex)
        elif at < len(tex) and tex[at] == "{":
            at = group_end(tex, at)
        else:
            break
    return at


def upright_words(tex: str) -> str:
    """``tex`` with each word it sets as maths letters in ``\\text{}``; a formula with none
    as written."""
    if not _words_in(tex):
        return tex
    out: list[str] = []
    done = 0
    for run in _maths_runs(tex):
        if run.start() < done:
            continue  # a word's subscript, set with it
        word = run.group(0)
        script = _WORD_SCRIPT.match(tex, run.end())
        named = script is not None and _a_word(word, _NAME_LETTERS, named=True)
        if not (named or _a_word(word, _BESIDE_A_WORD)):
            continue
        out.append(tex[done : run.start()])
        out.append(rf"\text{{{word}}}")
        done = run.end()
        if named and script is not None:
            out.append(rf"_{{\text{{{script.group(1) or script.group(2)}}}}}")
            done = script.end()
    return "".join([*out, tex[done:]]) if out else tex


def upright_words_in_reply(text: str) -> str:
    """The reply with the words in its inline maths and its answer cards set upright. Code,
    display maths and every other fence are left as written."""
    if "$" not in text and "```" not in text:
        return text
    return rewrite_fenced(text, _prose, _answer_card)


def _prose(prose: str) -> str:
    return "\n".join(
        line if leave_prose_line(line) or "$" not in line else upright_words_in_line(line)
        for line in prose.split("\n")
    )


def upright_words_in_line(line: str) -> str:
    """Each ``$…$`` the phone pairs in ``line`` with its words upright; code is no maths."""
    out: list[str] = []
    done = index = 0
    while index < len(line):
        code_end = read_inline_code_span(line, index) if line[index] == "`" else None
        if code_end is not None:
            index = code_end
            continue
        end = maths_pair_end(line, index) if line[index] == "$" else None
        if end is None:
            index += 1
            continue
        out.append(line[done : index + 1])
        out.append(upright_words(line[index + 1 : end - 1]))
        done = index = end - 1
        index += 1
    return "".join([*out, line[done:]])


def _answer_card(opener: str, body: str, closer: str) -> str | None:
    marker = read_fence_marker(opener)
    if marker is None or marker.lang.lower() not in ANSWER_FENCE_LANGS:
        return None
    lines = body.split("\n")
    if any(line.strip() == "notation: chemistry" for line in lines):
        return None  # a formula's letters are its elements
    shown = [
        line
        if line.strip() in ANSWER_HEADER_LINES
        # A card of words with its maths in dollars, or one formula (its "\\$" a sign).
        else upright_words_in_line(line)
        if "$" in line.replace("\\$", "")
        else upright_words(line)
        if _MATHS_MARK.search(line)
        else line  # a conclusion in words ("not prime") is no formula
        for line in lines
    ]
    return None if shown == lines else "\n".join([opener, *shown, closer])
