"""No pattern the event loop runs on a reply grows faster than its text, beyond a pinned few.

A scan of every regex in the API (2026-12-14) timed each on a long run of one character
(spaces, digits, letters, brackets) with a character no pattern accepts after it: 162 grew
with the square of the run, up to 80 s on a 32,000-character text, and the finalize passes,
the worked layout and the claim strip ran dozens of them on the event loop, where one held
every request on the machine. Those on a loop path read their runs once now (``(?<!\\s)\\s+``:
a run is read from where it opens; a function in place of a pattern that split a run every
way), and ``core/loop_budget`` stops any pass that still runs long.

This screens every pattern those modules keep at their top, in the way their module calls it
(``match`` and ``fullmatch`` anchored, anything else as a search), on runs of 400 characters
against one plain pass over the same text, and times each suspect, best of three, at 200 and
800 characters and again at 400 and 1,600: four times the text takes about four times as
long when it grows linearly, sixteen when it grows with its square. Every verdict is a ratio
on the machine that runs it, never a time. A pattern that grows is held in
``regex_growth_known.json`` with why it may: the list only shrinks, and an entry that no longer grows is taken off it.
"""

from __future__ import annotations

import ast
import functools
import importlib
import json
import pkgutil
import re
import time
from pathlib import Path

import pytest

# They assert on the wall clock, so CI runs them alone (``test_wall_clock_marks``).
pytestmark = pytest.mark.wall_clock

_KNOWN = Path(__file__).with_name("regex_growth_known.json")
# Every module under these packages, and these modules: the reply's passes, its worked
# layout and claim strip, and every reader the scan's rewrite touched.
_PACKAGES = ("app.modules.chat.finalize", "app.modules.chat.worked")
_MODULES = (
    "app.modules.chat.chart_turn",
    "app.modules.chat.evaluated_end",
    "app.modules.chat.figure_values",
    "app.modules.chat.formula_inputs",
    "app.modules.chat.lesson.lesson_calls",
    "app.modules.chat.quiz_values",
    "app.modules.chat.recurring_pay",
    "app.modules.chat.related.latex",
    "app.modules.chat.summary_sections",
    "app.modules.chat.turn_prep.clauses",
    "app.modules.chat.verification_claims",
    "app.modules.todos.read_asks",
    "app.modules.todos.reply_offers",
    "app.modules.turn_reading.school_question",
    "app.modules.turn_reading.writing_kind",
    "app.modules.web_search.source_credits",
    "app.services.part.part_cards",
    "app.services.stem.answer_check",
    "app.services.stem.remark_after_answer",
    # A chat's title, cleaned on the loop from a model's answer, a rename and each history
    # page's rows (CodeQL py/polynomial-redos, review of #3201).
    "app.core.validation",
    "app.modules.chat.title_quality",
    "app.modules.chat.titles",
    # The safety net a failed pass falls back on, which runs unbounded.
    "app.modules.chat.control_tokens",
    "app.modules.chat.prompt.prompt_leaks",
    "app.modules.chat.proper_case",
    "app.modules.chat.reply_links",
    "app.modules.chat.untrusted_media",
    # The pool's readers this rewrite touched.
    "app.modules.charts.grounding",
    "app.modules.chemistry.extractors.reaction_ask",
    "app.modules.math.tools.direct_calculus",
    "app.modules.math.tools.extract",
    "app.modules.math.tools.extractors.calculus_applications",
    "app.modules.math.tools.extractors.teaching",
    "app.modules.math.tools.graph_followup",
    "app.modules.math.tools.school.worded_units",
    "app.modules.money.change_line",
    "app.modules.money.correction",
    "app.modules.money.purchase",
    "app.modules.money.read",
    "app.modules.physics.ask",
    "app.modules.physics.extractors.two_stage",
    "app.modules.physics.scene_drawing.setup",
    "app.modules.physics.unit_runs",
    "app.services.stem.final_value",
    "app.services.stem.sketches",
    "app.services.stem.stated_pi",
)
# The scan's runs: blanks, letters, digits and the marks maths is written with.
_ATOMS = (" ", "\t", "\n", "a", "1", ".", "(", "_", "é", "ሀ", "$$", "1 ", "a ", "\\ ", " |")
_ENDS = ("", "\x00")
_LEADS = ("", "x = ")
# Blanks after a mark a pattern opens on: a check mark, a bracket, emphasis, a heading.
_BLANK_LEADS = ("✅", "(", "**", "#", "a")
_BLANKS = (" ", "\t", "\n")
_SCREEN = 400
# The screen is relative to the machine: a pattern is a suspect when it takes this many times
# as long as one plain pass over the same text. A linear pattern takes a few passes, a
# quadratic one hundreds (a run read again from each of its characters). An absolute time
# depended on the machine: a fast one took 0.06 ms on 200 characters, under the screen, where
# CI's slower one took more, and the two disagreed (the first run of #3066).
_SUSPECT_PASSES = 40
# Then growth, each the best of three timings: 4x the text is ~4x the time when linear, ~16x
# when quadratic. A suspect must grow at two sizes to count; a known one must stay linear at
# both to be taken off.
_SIZES = ((200, 800), (400, 1_600))
_GROWS, _LINEAR = 9.0, 6.0
_ONE_PASS = re.compile(r"[^\x00]*+")


def _modules() -> list[str]:
    names = list(_MODULES)
    for package_name in _PACKAGES:
        package = importlib.import_module(package_name)
        names += [info.name for info in pkgutil.walk_packages(package.__path__, f"{package_name}.")]
    return names


def _resolved(label: str) -> tuple[re.Pattern[str], str] | None:
    """A known pattern outside the screened modules, by ``module.NAME[i]`` or ``module:line``."""
    if ":" in label:
        name = label.split(":")[0]
        module = importlib.import_module(name)
        return _written(name, Path(module.__file__ or "").read_text()).get(label)
    path, _, attr = label.partition("[")[0].rpartition(".")
    module = importlib.import_module(path)
    source = Path(module.__file__ or "").read_text()
    value = getattr(module, attr, None)
    if "[" in label and isinstance(value, tuple | list):
        value = value[int(label.split("[")[1].rstrip("]"))]
    if not isinstance(value, re.Pattern):
        return None
    calls = set(re.findall(rf"\b{re.escape(attr)}\.(\w+)\(", source))
    return value, calls.pop() if calls in ({"match"}, {"fullmatch"}) else "search"


def _patterns() -> dict[str, tuple[re.Pattern[str], str]]:
    """Each module's top-level patterns (in tuples too), by ``module.NAME``, and how its own
    file calls the name: ``match``, ``fullmatch`` or ``search``; and each pattern written in
    a call (``re.sub(r"…", …)``), by ``module:line``."""
    found: dict[str, tuple[re.Pattern[str], str]] = {}
    for name in _modules():
        module = importlib.import_module(name)
        source = Path(module.__file__ or "").read_text()
        found.update(_written(name, source))
        for attr, value in vars(module).items():
            many = isinstance(value, tuple | list)
            calls = set(re.findall(rf"\b{re.escape(attr)}\.(\w+)\(", source))
            mode = calls.pop() if calls in ({"match"}, {"fullmatch"}) else "search"
            for index, pattern in enumerate(value if many else (value,)):
                if isinstance(pattern, re.Pattern) and isinstance(pattern.pattern, str):
                    found[f"{name}.{attr}" + (f"[{index}]" if many else "")] = (pattern, mode)
    return found


def _written(name: str, source: str) -> dict[str, tuple[re.Pattern[str], str]]:
    """The patterns a module writes in its calls to ``re``, with the call's mode."""
    found: dict[str, tuple[re.Pattern[str], str]] = {}
    for node in ast.walk(ast.parse(source)):
        call = node if isinstance(node, ast.Call) else None
        func = call.func if call is not None else None
        if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)):
            continue
        if func.value.id != "re" or func.attr == "compile" or not call or not call.args:
            continue
        first = call.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            flags = next((k.value for k in call.keywords if k.arg == "flags"), None)
            value = ast.literal_eval(flags) if isinstance(flags, ast.Constant) else 0
            if isinstance(flags, ast.Attribute):
                value = getattr(re, flags.attr)
            mode = func.attr if func.attr in ("match", "fullmatch") else "search"
            found[f"{name}:{call.lineno}"] = (re.compile(first.value, value), mode)
    return found


def _time(pattern: re.Pattern[str], mode: str, text: str, tries: int = 2) -> float:
    best = float("inf")
    for _ in range(tries):
        start = time.perf_counter()
        if mode == "search":
            for _found in pattern.finditer(text):
                pass
        else:
            getattr(pattern, mode)(text)
        best = min(best, time.perf_counter() - start)
    return best


@functools.cache
def _one_pass(text: str) -> float:
    """One plain pass over ``text``, the best of five: the screen's unit of time."""
    return _time(_ONE_PASS, "match", text, tries=5)


def _growth(pattern: re.Pattern[str], mode: str) -> tuple[float, str]:
    """The first run that grows (its least growth over the sizes, the run), else the
    fastest-growing one."""
    worst = (0.0, "")
    runs = [(lead, atom) for lead in _LEADS for atom in _ATOMS]
    runs += [(lead, atom) for lead in _BLANK_LEADS for atom in _BLANKS]
    for lead, atom in runs:
        for end in _ENDS:

            def text(n: int, lead: str = lead, atom: str = atom, end: str = end) -> str:
                return lead + atom * (n // len(atom)) + end

            screen = text(_SCREEN)
            if _time(pattern, mode, screen, tries=1) < _SUSPECT_PASSES * _one_pass(screen):
                continue
            growth = min(
                _time(pattern, mode, text(large), tries=3)
                / max(_time(pattern, mode, text(small), tries=3), 1e-9)
                for small, large in _SIZES
            )
            if growth > worst[0]:
                worst = (growth, f"{lead!r} + {atom!r} x n + {end!r}")
            if growth > _GROWS:
                return worst
    return worst
    return worst


def test_no_new_pattern_grows_with_the_square_of_its_text() -> None:
    known = json.loads(_KNOWN.read_text())
    patterns = _patterns()
    assert len(patterns) > 300, "the screen should see the worked layout's tables"
    for label in set(known) - set(patterns):
        found = _resolved(label)
        assert found is not None, f"{label} is gone; take it off regex_growth_known.json"
        patterns[label] = found
    grows, stale = [], []
    for label, (pattern, mode) in sorted(patterns.items()):
        growth, run = _growth(pattern, mode)
        slow = growth > _GROWS
        fast = growth < _LINEAR
        if slow and label not in known:
            grows.append(f"{label}.{mode} on {run}: {growth:.0f}x the time for 4x the text")
        elif fast and label in known:
            stale.append(label)
    assert not grows, (
        "patterns whose time grows with the square of the text (read each run once, or add "
        "the pattern to regex_growth_known.json with why it may):\n" + "\n".join(grows)
    )
    assert not stale, "no longer grows; take it off regex_growth_known.json:\n" + "\n".join(stale)


# Each pattern or reader the scan's rewrite touched, on the run that grew with its square, at
# 20,000 characters: each took 1.3 s to over a minute before (five times the budget at least).
_N = 20_000
_SECONDS = 0.25
_RUN = " " * _N
_DIGITS = "1" * _N
# Twice as long, for the patterns that grew more slowly (still over a second before).
_TWICE = 2 * _N
_LONG_RUN = " " * _TWICE
# Three times, for the slowest-growing (each still over two seconds before).
_THRICE = 3 * _N
_LONGEST_RUN = " " * _THRICE
_FOURFOLD = 4 * _N
# (what it is, "module:attribute", how it is called, the text).
_REWRITTEN: tuple[tuple[str, str, str, str], ...] = (
    ("claim after a value", "chat.verification_claims:_VALUE_CLAIM", "sub", "x" + _RUN + "!"),
    ("claim tagged on", "chat.verification_claims:_TAGGED_CLAIM", "sub", "x" + _RUN + "\x00"),
    ("claim's check mark", "chat.verification_claims:_MARK_CLAIM", "sub", "x" + "\t" * _N + "\n"),
    ("value after a claim", "chat.verification_claims:_VALUE_START", "match", _RUN),
    ("a restated value", "~services.part.part_cards:restated_value", "call", _RUN),
    ("empty closing Answer", "services.part.part_cards:_EMPTY_CLOSING_ANSWER", "sub", "\n" * _N),
    ("unit after a decimal", "~chat.worked.working_approximations:_unit_after", "at1", "x" + _RUN),
    ("a value's unit", "chat.worked.working_systems:_TRAILING_UNIT", "search", _RUN + "1"),
    ("times ten to a power", "chat.worked.tex_arithmetic:_SCIENTIFIC", "sub", _DIGITS),
    ("a formula's power of ten", "chat.formula_inputs:_SCIENTIFIC", "sub", _DIGITS),
    ("a card's power of ten", "chat.worked.working_reach:_POWER", "sub", _DIGITS),
    ("one number", "chat.worked.working_reach:_ONE_NUMBER", "fullmatch", _DIGITS + "\n"),
    ("a part's heading", "chat.worked.formal_cards:_PART_HEADING", "sub", "\n" * _N + "\x00"),
    ("a value's other form", "~chat.worked.bracket_form:other_form", "call", "1 " + "\t" * _N),
    ("a vector component", "chat.worked.working_cards:_COMPONENT", "sub", _DIGITS + "1"),
    ("a turning sense", "chat.worked.working_cards:_SENSE", "sub", _RUN),
    ("a sense group", "chat.worked.working_cards:_SENSE_GROUP", "sub", "\t" * _N + "!"),
    ("what a card ends on", "chat.worked.working_cards:_LEFT_OVER", "sub", "\t" * _N + "!"),
    ("pay a week", "chat.recurring_pay:_AMOUNT_ARTICLE_INTERVAL", "search", _DIGITS + "\n"),
    ("a to-do read's tail", "todos.read_asks:_READ_TAIL", "fullmatch", " at 5" + _RUN + "x"),
    ("a reminder offer", "todos.reply_offers:_CAN_SET", "sub", "ሀ" * _N),
    ("a question", "todos.reply_offers:_QUESTION", "sub", "1" * _TWICE + "!"),
    ("a choice's or", "todos.reply_offers:_OR", "split", _LONG_RUN + "!"),
    ("a word problem's quantity", "turn_reading.school_question:_QUANTITY", "sub", _DIGITS),
    ("a clause's maths", "chat.turn_prep.clauses:_MATH", "sub", "a " + "(" * _N + "1"),
    ("pasted after a colon", "~turn_reading.writing_kind:holds_pasted_text", "call", ":" * _N),
    ("pasted lines", "~turn_reading.writing_kind:holds_pasted_text", "call", "\n" * _TWICE),
    ("a quiz value's name", "~chat.quiz_values:_named", "call", "_" * _N + "a"),
    ("several quiz values", "chat.quiz_values:_SEVERAL", "split", _RUN + "\x00"),
    ("a unit's negative power", "chat.quiz_values:_NEGATIVE_POWER", "sub", _LONG_RUN),
    ("an operator after", "chat.quiz_values:_OPERATOR_AFTER", "match", _RUN),
    ("a card's name", "~chat.evaluated_end:_name_head", "call", _RUN + "!"),
    ("a card's unit tail", "chat.evaluated_end:_UNIT_TAIL", "fullmatch", _LONG_RUN + "!"),
    ("a card's symbol", "chat.worked.card_lists:_CARD_SYMBOL", "search", "é" * _N + "!"),
    ("a ratio", "chat.worked.worked_lead:_RATIO", "sub", _DIGITS + " "),
    ("a value's separators", "services.stem.answer_check:VALUE_SEPARATORS", "split", _RUN),
    ("a list's joins", "services.stem.answer_check:_LIST_JOIN", "split", _LONG_RUN),
    ("the next value", "services.stem.answer_check:_NEXT_VALUE", "split", _LONG_RUN),
    ("a scripted name", "chat.worked.worked_render:_SCRIPTED_NAME", "sub", "a" * _N),
    ("a working's clause", "chat.worked.worked_lines:_CLAUSE", "split", _RUN + "1"),
    ("a quiz option's breaks", "chat.lesson.lesson_calls:_LINE_BREAKS", "sub", "1 " + _RUN + "!"),
    ("an interval's or", "chat.worked.card_intervals:_OR", "split", _RUN + "\n"),
    ("a summary's section", "chat.summary_sections:_SECTION", "match", "#" + "\t" * _N + "\n"),
    ("a part's label", "chat.worked.worked_again:_PART_LABEL", "match", _RUN + "!"),
    ("blanks before a script", "chat.related.latex:_BLANK_BEFORE_SCRIPT", "sub", "\t" * _N + "\n"),
    ("a caption's sentences", "chat.chart_turn:_SENTENCES", "sub", "a " + "." * _N + "\x00"),
    ("a caption's blanks", "chat.chart_turn:_SENTENCES", "sub", _LONG_RUN),
    ("a source's separators", "web_search.source_credits:_SEPARATOR", "split", _RUN),
    ("a source's bracket", "web_search.source_credits:_BRACKET", "sub", _LONG_RUN),
    ("a title's separator", "web_search.source_credits:_TITLE_SEPARATOR", "split", _LONG_RUN),
    ("a remark's last join", "services.stem.remark_after_answer:_TRAILING_JOIN", "sub", _RUN),
    ("a unit's group at the end", "chat.worked.working_check:_UNIT_TAIL", "sub", "1 " + _RUN + "a"),
    ("a plain power of ten", "chat.worked.working_check:_SCIENTIFIC_PLAIN", "sub", _DIGITS + " "),
    ("only a unit", "chat.worked.working_chain:_ONLY_UNIT", "match", _RUN + "!"),
    ("a vector's components", "services.stem.final_value:_COMPONENTS", "sub", _DIGITS),
    ("a table's rule", "services.stem.sketches:_TABLE_RULE", "match", _RUN),
    ("π named", "services.stem.stated_pi:_NAMED", "sub", _RUN),
    ("π's value first", "services.stem.stated_pi:_VALUE_FIRST", "sub", _DIGITS),
    ("a loan's sum", "money.purchase:_LOAN_LINE", "search", _DIGITS),
    ("a down payment's sum", "money.read:_SUM_DOWN_BEFORE", "search", _DIGITS),
    ("a list of words", "charts.grounding:_WORD_LIST", "sub", "a" * _N),
    ("a bare question", "physics.ask:_BARE_QUESTION", "search", "\n" * _N),
    ("a stop, then blanks", "physics.ask:_LAST_SENTENCE", "search", "a." + _RUN + "b.c"),
    ("two stages", "physics.extractors.two_stage:_SECOND_STAGE_RE", "sub", _RUN),
    ("a picture asked for", "physics.scene_drawing.setup:_PICTURE_REQUEST", "sub", _RUN),
    ("a unit's divisions", "physics.unit_runs:_DIVIDES", "split", _RUN),
    ("a point", "math.tools.extractors.teaching:_POINT", "sub", _DIGITS + "\n"),
    ("a worded unit's term", "math.tools.school.worded_units:_TERM_PARTS", "sub", _DIGITS),
    ("an equation's run", "math.tools.extract:_EQUATION_RUN", "sub", "a" * _N),
    ("a graph's clauses", "math.tools.graph_followup:_CLAUSE_SPLIT", "split", _RUN),
    (
        "a trailing connector",
        "math.tools.extractors.calculus_applications:_TRAILING_CONNECTOR",
        "sub",
        _RUN,
    ),
    ("a series' order", "math.tools.direct_calculus:_MACLAURIN", "search", _RUN),
    ("a reaction's list", "chemistry.extractors.reaction_ask:_LIST_SPLIT", "split", _RUN),
    ("a reaction's words", "chemistry.extractors.reaction_ask:_LIST_WORDS", "sub", _RUN),
    # Round 1 of #3066's review: two-character runs, and the readers the screen now covers.
    (
        "a unit group after TeX spaces",
        "chat.worked.working_check:_UNIT_TAIL",
        "sub",
        "5" + "\\ " * _N + "\\",
    ),
    (
        "a value's unit after TeX spaces",
        "chat.worked.working_systems:_TRAILING_UNIT",
        "search",
        "5" + "\\ " * (_N // 2) + ")",
    ),
    (
        "bars after bars",
        "chat.worked.worked_fields:_TRAILING_BARS",
        "sub",
        "x = " + " |" * _N + ".",
    ),
    ("TeX spaces left over", "chat.worked.working_cards:_LEFT_OVER", "sub", "\\ " * _N + "x"),
    ("a sense after TeX spaces", "chat.worked.working_cards:_SENSE_GROUP", "sub", "\\ " * _N + "x"),
    ("a value's note", "services.stem.final_value:_VALUE_NOTE", "sub", " " * _FOURFOLD + "x"),
    ("a y axis", "services.stem.sketches:_Y_AXIS", "match", _LONG_RUN + "x"),
    ("a row of numbers", "services.stem.sketches:_NUMBER_ROW", "match", "1" * _TWICE + "\x00"),
    ("a list's gap", "charts.grounding:_LIST_GAP", "match", _LONG_RUN + "\x00"),
    (
        "an edge's break",
        "math.tools.extractors.calculus_applications:_EDGE_BREAK",
        "split",
        _LONG_RUN,
    ),
    ("π told", "services.stem.stated_pi:_TOLD", "sub", _LONG_RUN),
    ("a Taylor series' order", "math.tools.direct_calculus:_TAYLOR", "search", _LONG_RUN),
    (
        "words around an equation",
        "math.tools.extract:_PLAIN_WORDS",
        "fullmatch",
        _LONG_RUN + "\x00",
    ),
    ("a sum of worded units", "math.tools.school.worded_units:_SUM_ASKS[0]", "search", _DIGITS),
    ("a semicolon's blanks", "chat.quiz_values:_SEMICOLONS", "split", "✅" + "\t" * _TWICE),
    (
        "a bracketed note",
        "chat.worked.worked_lines:_BRACKETED_WORDS",
        "search",
        "✅" + "\t" * _TWICE,
    ),
    ("a times sign's blanks", "chat.worked.working_units:_TIMES_SIGN", "sub", "✅" + _LONG_RUN),
    ("a decimal", "chat.quiz_values:_DECIMAL", "search", "1" * _THRICE),
    ("a read's clauses", "todos.read_asks:_CLAUSE", "split", _LONGEST_RUN),
    ("an or on a card", "chat.worked.card_decimals:_OR", "split", _LONGEST_RUN),
    ("a card's note", "chat.worked.formal_cards:_NOTE", "sub", _LONGEST_RUN),
    ("blanks around an equals", "chat.worked.worked_lead:_AROUND_EQUALS", "sub", _LONGEST_RUN),
    (
        "blanks after a check mark",
        "~chat.verification_claims:strip_verification_claims",
        "call",
        "x = 6 ✅" + "\t" * _N + "\n",
    ),
    (
        "an operator before",
        "chat.quiz_values:_OPERATOR_BEFORE",
        "search",
        "*" + "\n" * _TWICE + "\x00",
    ),
    ("a factor", "chat.worked.question_values:_FACTOR", "sub", "**" + _LONG_RUN),
    ("a product sign", "chat.worked.worked_units:_PRODUCT_SIGN", "sub", "✅" + _LONG_RUN),
    ("a trailing note", "services.stem.answer_check:_TRAILING_NOTE", "sub", "✅" + "\t" * _TWICE),
    ("a line's values", "services.stem.answer_check:_VALUE_PARTS", "split", "✅" + _LONG_RUN),
    (
        "a row's trailing bars",
        "chat.worked.worked_fields:_TRAILING_BARS",
        "sub",
        "✅" + "\t" * _TWICE,
    ),
)


def _target(spec: str) -> object:
    path, _, attr = spec.lstrip("~").partition(":")
    root = "app." if path.startswith("services.") else "app.modules."
    name, _, index = attr.partition("[")
    found = getattr(importlib.import_module(root + path), name)
    return found[int(index.rstrip("]"))] if index else found


@pytest.mark.parametrize(
    ("name", "spec", "how", "text"), _REWRITTEN, ids=[c[0] for c in _REWRITTEN]
)
def test_a_rewritten_reader_reads_a_long_run_in_linear_time(
    name: str, spec: str, how: str, text: str
) -> None:
    target = _target(spec)
    start = time.perf_counter()
    if how == "call":
        target(text)  # type: ignore[operator]
    elif how == "at1":
        target(text, 1)  # type: ignore[operator]
    elif how == "sub":
        target.sub("", text)  # type: ignore[attr-defined]
    else:
        getattr(target, how)(text)
    seconds = time.perf_counter() - start
    assert seconds < _SECONDS, f"{name}: {seconds:.2f}s on {len(text)} characters"


def _read(spec: str, how: str, text: str) -> object:
    target = _target(spec)
    if how == "findall":
        return target.findall(text)  # type: ignore[attr-defined]
    return target.split(text)  # type: ignore[attr-defined]


# What a rewrite reads where a match ends next to a run the next one opens in: each was
# found once read the other way.
_READS_AS_BEFORE: tuple[tuple[str, str, str, object], ...] = (
    # A unit's digit, then a comma and a number (review of #3066).
    (
        "turn_reading.school_question:_QUANTITY",
        "findall",
        "g = 9.8 m/s2,5 kg mass. Weight?",
        ["9.8 m/s2", "5 kg"],
    ),
    ("turn_reading.school_question:_QUANTITY", "findall", "1000 kg/m3,5 m", ["1000 kg/m3", "5 m"]),
    (
        "turn_reading.school_question:_QUANTITY",
        "findall",
        "12,500 kg and 3,4 m",
        ["12,500 kg", "3,4 m"],
    ),
    # "and" right after a dash's own blank.
    ("todos.read_asks:_CLAUSE", "split", "today —   also tomorrow", ["today", "", "tomorrow"]),
    # A power of ten right after another one's digits.
    (
        "chat.worked.working_reach:_POWER",
        "findall",
        "0.0 \\cdot 10^48.2.0 × 10^3",
        [("0.0", "48"), ("2.0", "3")],
    ),
)


@pytest.mark.parametrize(("spec", "how", "text", "expected"), _READS_AS_BEFORE)
def test_a_rewritten_pattern_reads_what_it_read(
    spec: str, how: str, text: str, expected: object
) -> None:
    assert _read(spec, how, text) == expected
