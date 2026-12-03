# ruff: noqa: RUF001, RUF002, RUF003 -- Greek letters and maths signs are read as written.
r"""The model's words and symbols in a ```worked block, as the layout shows them.

A block's maths fields hold LaTeX; its other fields hold words: a formula's heading, a
move, what a given or an unknown is, a part's title, a note after the answer. A model
writes maths into the words too ("Substitution x = \tan t", DeepSeek, 2026-11-11), and
words reach the phone as text, so those showed as LaTeX source. Every word field goes
through ``worked_prose.prose_maths``, which marks its maths as inline maths; the phone
draws ``$…$`` as maths in a heading, a note and a line alike (``rules/workout.tsx``).

A maths field is written one way (``tidy_tex``): a Greek letter as its command, as the
model's own formulas write it, so the unknown under Required (``ρ``) and in the working
(``\rho``) is one symbol, never two spellings drawn in two fonts (2026-11-11). So is a word
symbol: ``\text{white\_pigment}`` in the working is the ``white_{pigment}`` its Required
line writes, never the escaped underscore shown as source (2026-11-12). A unit the given
and answer records before a line name is set upright after a number in it, as their own
lines set it (``units_in_working``).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from app.modules.chat.worked.tex_form import well_formed
from app.modules.chat.worked.worked_lines import typed_signs
from app.modules.chat.worked.worked_prose import prose_maths
from app.modules.chat.worked.worked_solution import Answer, Formula, Given, RecordModel, Step
from app.modules.chat.worked.worked_units import (
    WORD_GROUP,
    currency_first,
    declared_units,
    units_upright,
)
from app.services.latex_groups import group_end, map_groups
from app.services.stem.workout import formula_heading
from app.services.times_sign import with_times

_BOLD = re.compile(r"\*\*(.+?)\*\*")
# An escaped underscore (``\_``) is a character, never a script: ``\_pigment`` stays whole.
# A subscript of letters or of digits alone; ``H_2O`` is H, subscript 2, then O, as TeX reads it.
_LONG_SUBSCRIPT = re.compile(r"(?<!\\)_(?![{\\])([A-Za-z][A-Za-z0-9]+|\d{2,}(?![A-Za-z]))")
_NUMBERED = re.compile(r"^([A-Za-z])(\d+)$")
# LaTeX syntax or a relation: a field holding any of them is maths.
_MATH_SYNTAX = re.compile(r"[\\{}^_=<>≤≥≈≠]")
_WORDS = re.compile(r"[^\W\d_]{2,}")

# The Greek capitals LaTeX has a command for; the others are written as Latin letters.
_CAPITALS = frozenset(
    {"Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega"}
)
_GREEK_LETTER = re.compile(r"GREEK (SMALL|CAPITAL) LETTER ([A-Z]+)")


def _greek_command(char: str) -> str | None:
    named = _GREEK_LETTER.fullmatch(unicodedata.name(char, ""))
    if named is None:
        return None
    # Unicode spells lambda "LAMDA"; omicron has no command.
    word = named.group(2).lower().replace("lamda", "lambda")
    if named.group(1) == "CAPITAL":
        return word.capitalize() if word.capitalize() in _CAPITALS else None
    return None if word == "omicron" else word


_GREEK = {
    char: command
    for char in map(chr, range(0x391, 0x3CA))
    if (command := _greek_command(char)) is not None
}
# The micro sign a keyboard types for μ.
_GREEK["\u00b5"] = "mu"
# A group whose letters are set upright, a unit's ``\mathrm{μC}``: its letters are text.
_UPRIGHT_OPEN = re.compile(r"\\(?:mathrm|textrm|text|operatorname|mbox)\s*\{")


# A Greek letter's name a model typed without its backslash ("theta = 60^\circ",
# "omega_0 = \frac{2\pi}{T}"), and a command run into the letter after it ("\DeltaP_h"):
# TeX draws the first as five italic letters and refuses the second (textbook round,
# 2026-11-26). Names of three letters or more: "mu" is also m times u (p = mu), and pi is
# ``typed_signs``'. No command starts with one of these names, so a name run on is two.
_GREEK_NAMES = (
    "alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa|lambda|rho|sigma|tau|upsilon"
    "|phi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Sigma|Upsilon|Phi|Psi|Omega"
)
# psi after a number and a space is pounds per square inch ("32.1 psi"), the one name that is
# also a unit; every other name there is still its letter ("0.5 rho v^2", "2 theta"). Reviews
# of #2602.
_UNIT_PSI = r"(?<!\d )(?<!\d\\,)(?<!\d~)psi"
_TYPED_GREEK = re.compile(
    rf"(?<![A-Za-z\\])({_UNIT_PSI}|{_GREEK_NAMES.replace('|psi|', '|')})(\d*)(?![A-Za-z])"
)
_RUN_ON_GREEK = re.compile(rf"\\({_GREEK_NAMES})(?=[A-Za-z])")


def _greek_command_of(typed: re.Match[str]) -> str:
    """``theta`` → ``\\theta``; ``theta1``, numbered, → ``\\theta_1``."""
    return rf"\{typed[1]}_{{{typed[2]}}}" if typed[2] else rf"\{typed[1]}"


def greek_names(tex: str) -> str:
    """``theta_1`` → ``\\theta_1``, ``theta2`` → ``\\theta_{2}`` and ``\\DeltaP`` → ``\\Delta P``
    in maths; words in a word group (``\\text{theta}``) left as written."""
    if _TYPED_GREEK.search(tex) is None and _RUN_ON_GREEK.search(tex) is None:
        return tex
    return map_groups(
        tex,
        WORD_GROUP,
        lambda maths: _RUN_ON_GREEK.sub(r"\\\1 ", _TYPED_GREEK.sub(_greek_command_of, maths)),
        lambda opened, text: f"{opened.group(0)}{text}}}",
    )


def greek_as_commands(tex: str) -> str:
    """``ρ = \\frac{m}{V}`` → ``\\rho = \\frac{m}{V}``: each Greek letter in maths as its
    command, a unit's letters (``\\mathrm{μC}``) left as written."""
    if not any(char in _GREEK for char in tex):
        return tex
    out: list[str] = []
    at = 0
    while at < len(tex):
        upright = _UPRIGHT_OPEN.match(tex, at)
        if upright is not None:
            end = group_end(tex, upright.end() - 1)
            out.append(tex[at:end])
            at = end
            continue
        command = _GREEK.get(tex[at])
        if command is None:
            out.append(tex[at])
        else:
            # "ρV" is ρ times V: the command ends before a letter.
            out.append(f"\\{command}{' ' if tex[at + 1 : at + 2].isalpha() else ''}")
        at += 1
    return "".join(out)


# An underscore a model escaped for text mode, between a name and its subscript: in a word
# group (``\text{white\_pigment}``) or bare (``white\_pigment``).
_ESCAPED_SCRIPT = re.compile(r"(?<=[A-Za-z0-9])\\_(?=[{A-Za-z0-9])")
_BARE_ESCAPED_SCRIPT = re.compile(r"(?<=[A-Za-z0-9}])\\_(?=[{A-Za-z0-9])")
# What an escaped underscore's subscript is: a brace group, a count (``H\_2O``: the 2
# alone, as TeX reads it), or words joined by more escaped underscores (``of\_salt``).
_SCRIPT_TEXT = re.compile(
    r"\{(?P<braced>[^{}]*)\}|(?P<count>\d+)"
    r"|(?P<words>[A-Za-z][A-Za-z0-9]*(?:\\_[A-Za-z][A-Za-z0-9]*)*)"
)
# A word symbol alone in a ``\text`` group: a name and a subscript of words.
_NAMED = re.compile(
    r"(?P<base>[A-Za-z][A-Za-z0-9]*)\\_"
    r"(?:\{(?P<braced>[A-Za-z][A-Za-z0-9]*)\}|(?P<bare>[A-Za-z][A-Za-z0-9]*))"
)


def _script_after(after: str) -> tuple[str, str]:
    """The subscript at the start of ``after`` (past an escaped underscore) and what follows
    it. A second escaped subscript straight after it is more of it (``rate\\_{in}\\_{out}``,
    subscript "in out"): one base takes one subscript."""
    words: list[str] = []
    rest = after
    while (found := _SCRIPT_TEXT.match(rest)) is not None:
        words.append(
            (found["braced"] or found["count"] or found["words"] or "").replace("\\_", " ")
        )
        rest = rest[found.end() :]
        if not (rest.startswith("\\_") and _SCRIPT_TEXT.match(rest, 2)):
            break
        rest = rest[2:]
    return " ".join(word.strip() for word in words if word.strip()), rest


def _scripted_group(command: str, content: str) -> str:
    """A word group's content with each escaped underscore as the subscript it stands for.
    A word symbol alone in a ``\\text`` group (``white\\_pigment``, ``white\\_{pigment}``) is
    the symbol the symbol fields write, ``white_{pigment}``: one symbol, one spelling in
    every line. Anything else keeps the group's upright letters on both sides: words
    (``cost\\_per item`` → ``\\text{cost}`` with the subscript ``\\text{per}``, then
    ``\\text{ item}``), several joined words as the subscript's words (``mass\\_of\\_salt``),
    and a formula's count (``\\mathrm{H\\_2O}`` → ``\\mathrm{H}_{2}\\mathrm{O}``)."""
    named = _NAMED.fullmatch(content.strip()) if command == "text" else None
    if named is not None:
        return f"{named['base']}_{{{named['braced'] or named['bare']}}}"
    found = _ESCAPED_SCRIPT.search(content)
    if found is None:
        return rf"\{command}{{{content}}}"
    script, rest = _script_after(content[found.end() :])
    if not script:
        return rf"\{command}{{{content}}}"  # an empty subscript: as written
    sub = script if script.isdigit() else rf"\{command}{{{script}}}"
    tail = _scripted_group(command, rest) if rest else ""
    return rf"\{command}{{{content[: found.start()]}}}_{{{sub}}}{tail}"


def word_scripts(tex: str) -> str:
    r"""A word symbol's subscript as a subscript. A model escapes the underscore that joins
    a name and its subscript, as text mode needs (``\text{white\_pigment}``), and read as
    written the phone drew the underscore and the brace the layout put after it
    ("white_{pigment}", 2026-11-12). The name is the symbol its Given, Required and Answer
    lines write from the symbol fields (``white_{pigment}``), in a word group or bare in
    maths (``_scripted_group``). An escaped underscore before anything but a word or a
    brace (a blank, ``\_\_``) is the character it is."""
    return map_groups(
        tex,
        WORD_GROUP,
        lambda maths: _BARE_ESCAPED_SCRIPT.sub("_", maths),
        lambda opened, text: _scripted_group(opened["command"], text),
    )


def tidy_tex(tex: str) -> str:
    """A subscript of several characters in braces: ``x_final`` → ``x_{final}``; a word
    symbol's escaped subscript as a subscript (``word_scripts``); a product written with
    a dot, with \\times as every reply writes it (``services/times_sign``), and what the
    model typed for maths (``pi``, ``*``, ``->``) as maths writes it. Markdown bold
    a model put in a maths field (``**1.2**``) is dropped: TeX has none. A currency sign
    after a number goes before it (``worked_units``), and a Greek letter is its command."""
    tex = word_scripts(_BOLD.sub(r"\1", typed_signs(tex)))
    tex = greek_as_commands(currency_first(with_times(_LONG_SUBSCRIPT.sub(r"_{\1}", tex))))
    tex = greek_names(tex)
    # Braced, "v_Ai_mag" is two subscripts on v: one base takes one (``tex_form``).
    return well_formed(tex)


def tidy_symbol(symbol: str) -> str:
    """``m1`` → ``m_1``: a letter numbered by the digits after it, as a subscript."""
    return tidy_tex(_NUMBERED.sub(r"\1_\2", symbol.strip()))


def is_prose(field: str) -> bool:
    """Words the model put in a maths field ("Let A be the origin"), told by structure:
    no LaTeX syntax and no relation, and a word of two letters or more. Anything with a
    backslash, brace, script or relation is maths, so no LaTeX source is ever shown."""
    return _MATH_SYNTAX.search(field) is None and _WORDS.search(field) is not None


def names_nothing(symbol: str) -> bool:
    """A "symbol" written in words ("length in cm", "a) in cm")."""
    return " " in symbol.strip() and is_prose(symbol)


# One word set as a symbol ("graph", "equilibrium", "precision"), or an option's numeral
# ("iii"): drawn in maths it read as italic letters, and "(a) $iii$" gave the answer away
# (textbook round, 2026-11-26). Five letters or more, so "vmax" and "emf" stay symbols, and
# only ii and iii of the numerals: "vi", "iv" and "ix" are also an initial velocity's
# symbols (review of #2602).
_WORD_SYMBOL = re.compile(r"[a-z]{5,}|iii?")


def is_word_symbol(symbol: str) -> bool:
    """A symbol that is one word, never a letter's name (``theta``)."""
    bare = symbol.strip()
    return _WORD_SYMBOL.fullmatch(bare) is not None and _TYPED_GREEK.fullmatch(bare) is None


# Where a heading's own words end and a remark on them starts: a bracket, a colon, a
# semicolon, a dash or a comma, outside maths.
_REMARK = re.compile(r"\s*(?:[(:;—–]|,\s| - )")


def formula_title(name: str) -> str:
    """The heading over the model's formula, by the one rule every subject heads a formula
    with (``services.stem.workout.formula_heading``: "Average speed" reads Average speed
    formula, "Ohm's law" stays), its maths drawn as maths ("Substitution $x = \\tan t$").
    A name too long to read as a heading keeps its words up to a remark ("Conservation of
    energy (the potential energy …)"). None is "": the formula follows **Solution** with
    no heading of its own, never under a bare **Formula** (2026-11-11)."""
    title = prose_maths(name)
    return formula_heading(title) or formula_heading(_before_remark(title))


def _before_remark(title: str) -> str:
    in_maths = False
    for at, char in enumerate(title):
        if char == "$":
            in_maths = not in_maths
        elif not in_maths and _REMARK.match(title, at) and at > 0:
            return title[:at]
    return title


def units_in_working(records: Sequence[RecordModel]) -> list[RecordModel]:
    """The records with each unit a given or answer record names set upright after a number
    in the working and formula lines (``worked_units.units_upright``), as those records'
    own lines set it: ``W = 12 gal`` reads as the card's ``12\\,\\mathrm{gal}``. A line takes
    only the units of the records written before it, so a record that arrives later (an
    answer in a unit no given has) never changes a line the phone has drawn: the streamed
    text stays a prefix of the reply. A line of words is left as words."""
    named: list[str] = []
    out: list[RecordModel] = []
    for record in records:
        if isinstance(record, Step | Formula) and named and not is_prose(record.tex):
            record = record.model_copy(
                update={"tex": units_upright(record.tex, declared_units(named))}
            )
        elif isinstance(record, Given | Answer) and record.unit:
            named.append(record.unit)
        out.append(record)
    return out
