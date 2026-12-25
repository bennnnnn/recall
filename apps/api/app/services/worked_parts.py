r"""One layout for a worked answer in parts, whoever worked it.

A question in parts reads as a single worked answer does, once:

- **Given**: one section for the whole question, never one under a part, each value once.
  A given is data, not a part: it carries no part's letter, except where one symbol has a
  value in each of several parts, a car's and a train's ``$d$``, which their letters tell
  apart as Required's lines are lettered (``(a) $d = 100\,\mathrm{m}$``). One ``where`` line
  names every symbol once.
- **Required**: one line per part, ``(a) $v$ (speed after 1 s)``
- **Solution**, then each part: its label (``**(a) Speed after 1 s**``), its formula
  under its name's heading, its substitution or steps, and **Answer (a)** with that part's
  card; a hairline between parts

Physics' own parts (``modules/physics/direct.py``), the separate questions of one message
solved one by one (``services/subjects/dispatch.py``) and the model-written ```worked
block in parts (``modules/chat/worked/worked_render.py``) all render here. Before November 2026
the separate questions came back as whole replies one after another: the givens repeated
under each part, the part above its givens, and no card under any answer (the finalize
pass for one verified part dropped the others'). Until 2026-11-02 a given one part used
was listed under a second **Given** inside that part, and until 2026-11-13 every value only
some parts used carried their letters: a pie chart's angles read as parts.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from app.services.part.answer_cards import ANSWER_BOLD
from app.services.stem.workout import (
    ANSWER,
    GIVEN,
    REQUIRED,
    REQUIRED_HEADINGS,
    SOLUTION,
    asked_line,
)
from app.services.text.md_fence_scan import iter_fences

_HARD_BREAK = "  \n"
# "$v_0$ = initial speed" or "$m_1$, $m_2$ = masses": one name in a where-line.
_WHERE_PIECE = re.compile(r"[,;] (?=\$[^$]+\$(?:, \$[^$]+\$)* = )")


@dataclass(frozen=True)
class WorkedPart:
    """One part. ``working``: its rendered sections, from the formula to the last line
    before its answer. ``answer``: its card's body, or None when the value follows the
    heading as a line (``after``) for finalize to card. ``after``: what follows the card
    (a picture)."""

    title: str
    working: str
    answer: str | None = None
    after: str = ""
    required: tuple[str, ...] = ()
    given: tuple[str, ...] = ()


def part_letter(index: int) -> str:
    """``a``, ``b``, … for a part; past ``z`` its number, so no part is ever dropped."""
    return chr(ord("a") + index) if index < 26 else str(index + 1)


def _section(heading: str, lines: Sequence[str]) -> str:
    return f"**{heading}**{_HARD_BREAK}" + _HARD_BREAK.join(lines)


def _where_pieces(line: str) -> list[str]:
    """``$a$ = x, $b$, $c$ = ys`` → ``["$a$ = x", "$b$, $c$ = ys"]``: a comma between two
    symbols of one meaning is no cut."""
    text = line.removeprefix("where ")
    pieces: list[str] = []
    start = 0
    for cut in _WHERE_PIECE.finditer(text):
        if " = " in text[start : cut.start()]:
            pieces.append(text[start : cut.start()].strip())
            start = cut.end()
    pieces.append(text[start:].strip())
    return [piece for piece in pieces if piece]


_PIECE_SYMBOLS = re.compile(r"\$([^$]+)\$")


def _named_symbols(piece: str) -> frozenset[str]:
    return frozenset(symbol.strip() for symbol in _PIECE_SYMBOLS.findall(piece.split(" = ", 1)[0]))


def merged_given(lines: Sequence[str]) -> list[str]:
    """Each given once, in order, then one ``where`` line naming every symbol once (a
    symbol two parts name alike or apart is named by the first)."""
    values: list[str] = []
    names: list[str] = []
    named: set[str] = set()
    for line in lines:
        text = line.strip()
        if text.startswith("where "):
            for piece in _where_pieces(text):
                symbols = _named_symbols(piece)
                if piece in names or (symbols and symbols <= named):
                    continue
                names.append(piece)
                named |= symbols
        elif text and text not in values:
            values.append(text)
    if names:
        grouped = any(re.search(r"\$, \$", piece) for piece in names)
        values.append(f"where {('; ' if grouped else ', ').join(names)}")
    return values


def _values_and_names(lines: Sequence[str]) -> tuple[list[str], list[str]]:
    values = [line.strip() for line in lines if line.strip() and not line.startswith("where ")]
    names = [piece for line in lines if line.startswith("where ") for piece in _where_pieces(line)]
    return values, names


def lettered_line(letters: Sequence[str], line: str) -> str:
    r"""``(a) $d = 100\,\mathrm{m}$``: one value of a symbol several parts give apart."""
    return f"({', '.join(letters)}) {line}"


_VALUE_SYMBOL = re.compile(r"^\$([^$=]+?)\s*=")


def _symbol(value: str) -> str:
    """The symbol a value line sets (``$d = 100$`` → ``d``); the line itself when none."""
    found = _VALUE_SYMBOL.match(value)
    return found.group(1).strip() if found else value


def one_given(given: Sequence[str], parts: Sequence[WorkedPart]) -> list[str]:
    """The question's one Given: ``given`` (the whole question's), then what every part
    gives alike, then each value only some parts give, in their order, lettered by those
    parts only where its symbol has another value too; one ``where`` line names every symbol
    once."""
    read = [_values_and_names(part.given) for part in parts]
    by_part = [values for values, _names in read]
    first = by_part[0] if by_part else []
    shared = [value for value in first if all(value in values for values in by_part[1:])]
    letters: dict[str, list[str]] = {}
    for index, values in enumerate(by_part):
        for value in values:
            if len(parts) > 1 and value not in shared:
                letters.setdefault(value, []).append(part_letter(index))
    top, top_names = _values_and_names(given)
    names = [*top_names, *(piece for _values, part_names in read for piece in part_names)]
    if len(parts) < 2:
        shared = [value for values in by_part for value in values]
    symbols = Counter(_symbol(value) for value in dict.fromkeys([*top, *shared, *letters]))
    return merged_given(
        [
            *top,
            *shared,
            *(
                lettered_line(at, value) if symbols[_symbol(value)] > 1 else value
                for value, at in letters.items()
            ),
            *(f"where {piece}" for piece in names),
        ]
    )


def _required_line(letter: str, line: str) -> str:
    """``(a) $v$ (speed)``: the part's letter before what it finds, as its solver named it."""
    return f"({letter}) {line}"


def render_parts(
    parts: Sequence[WorkedPart],
    given: Sequence[str] = (),
    *,
    required: Sequence[str] = (),
    hoist: bool = True,
) -> str:
    """The question in parts in the one layout: Given and Required once, then Solution and
    each part closed by its own Answer and card. ``required``: lines no part owns.
    ``hoist`` False keeps each part's givens at the part, for a reply still streaming: a
    given moved up to the one Given would rewrite what the phone has drawn. The finished
    reply always has one Given (``one_given``)."""
    own: list[list[str]]
    if hoist:
        givens, own = one_given(given, parts), [[] for _part in parts]
    else:
        givens, own = merged_given(given), [merged_given(part.given) for part in parts]
    asked = [
        asked_line(line)
        for line in (
            *required,
            *(
                _required_line(part_letter(index), line)
                for index, part in enumerate(parts)
                for line in part.required
            ),
        )
    ]
    opening = [
        _section(heading, lines) for heading, lines in ((GIVEN, givens), (REQUIRED, asked)) if lines
    ]
    sections: list[str] = []
    for index, part in enumerate(parts):
        letter = part_letter(index)
        label = f"**({letter}) {_sentence_case(part.title)}**" if part.title.strip() else ""
        # Only while a reply streams: a part's givens written after its label wait at the
        # part, before its formula, until the whole block moves them to the one Given.
        mine = _section(GIVEN, own[index]) if own[index] else ""
        pieces = [label, mine, part.working.strip()]
        # A part still streaming has no answer yet: its heading waits with it.
        if part.answer is not None or part.after.strip():
            pieces.append(f"**{ANSWER} ({letter})**")
        if part.answer is not None:
            pieces.append(f"```answer\n{part.answer.strip()}\n```")
        pieces.append(part.after.strip())
        sections.append("\n\n".join(piece for piece in pieces if piece))
    head = "\n\n".join([*opening, f"**{SOLUTION}**"]) if opening else ""
    body = "\n\n---\n\n".join(sections)
    return f"{head}\n\n{body}" if head else body


_HEADING = re.compile(r"^\*\*(?P<title>[^*\n]+)\*\*(?:  )?$")


@dataclass(frozen=True)
class _Read:
    given: tuple[str, ...]
    required: tuple[str, ...]
    working: str
    answer: str
    after: str


def read_worked_reply(reply: str) -> _Read | None:
    """A whole worked reply the server wrote, back in its sections; None for any other
    shape (a lead sentence, no Answer heading, no card), which is then shown as written."""
    head, found, tail = reply.strip().partition(f"\n\n**{ANSWER}**\n\n")
    card = next(iter_fences(tail), None) if found else None
    if card is None or card.start != 0 or card.lang != "answer" or not card.closed:
        return None
    answer = tail[card.body_start : card.body_end].strip("\n")
    after = tail[card.end :].strip()
    given: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    working: list[str] = []
    for block in head.split("\n\n"):
        first, _, rest = block.partition("\n")
        heading = _HEADING.match(first)
        title = heading.group("title") if heading else ""
        lines = tuple(
            line.strip() for line in rest.replace("  \n", "\n").split("\n") if line.strip()
        )
        if title == GIVEN and not working:
            given = lines
        elif title in REQUIRED_HEADINGS and not working:
            required = lines
        elif title == SOLUTION and not working:
            continue
        elif not given and not required:
            return None  # a lead before the givens: not the worked layout
        else:
            working.append(block)
    if not required or not working:
        return None
    return _Read(given, required, "\n\n".join(working), answer, after)


def parts_in_one_layout(questions: Sequence[str], replies: Sequence[str]) -> str | None:
    """Separate questions' worked replies as one question in parts; None when a reply is
    not the worked layout."""
    parts: list[WorkedPart] = []
    for question, reply in zip(questions, replies, strict=True):
        read = read_worked_reply(reply)
        if read is None:
            return None
        parts.append(
            WorkedPart(
                # The part's question as the student wrote it, never reworded.
                title=question.strip(),
                working=read.working,
                answer=read.answer,
                after=read.after,
                required=read.required,
                given=read.given,
            )
        )
    return render_parts(parts)


def _sentence_case(title: str) -> str:
    """A part's title as a heading reads: "work output" → "Work output". A title that
    opens with a symbol ("pH of …", "x-component") is left as written."""
    text = title.strip()
    return text[:1].upper() + text[1:] if re.match(r"[a-z]{2,}\b", text) else text


# A reply's answer heading, lettered when the question is in parts: "**Answer (a)**".
_ANSWER_LABEL = re.compile(rf"^{ANSWER_BOLD}:?\*\*", re.MULTILINE)


def answers_in_parts(parts: Sequence[str], replies: Sequence[str]) -> str:
    """Separate questions answered one by one, as the question in parts: in the one layout
    (``parts_in_one_layout``) the givens and what is asked once, then each part's working
    closed by its own answer card. A reply in another shape keeps the old one: each part's
    own question, then its reply."""
    shared = _shared_setup(parts)
    laid_out = parts_in_one_layout([part[len(shared) :] for part in parts], replies)
    if laid_out is not None:
        return laid_out
    sections = []
    for index, (part, reply) in enumerate(zip(parts, replies, strict=True)):
        label = chr(ord("a") + index) if index < 26 else str(index + 1)
        # A question in parts letters each answer: "**Answer (a)**".
        answer = _ANSWER_LABEL.sub(f"**Answer ({label})**", reply.strip(), count=1)
        sections.append(f"**({label}) {part[len(shared) :].strip()}**\n\n{answer}")
    return "\n\n---\n\n".join(sections)


# The longest question a section's heading holds.
_HEADING_CHARS = 60
# Where a sentence ends; "4.5 m/s" ends none.
_SENTENCE_BREAK = re.compile(r"(?<=[.?!])\s+(?=[A-Z\u0400-\u042f(])")
_MARKS = re.compile(r"\s*[(\[]\d+ (?:marks?|points?|pts)[)\]]\s*$", re.IGNORECASE)


# The fewest words facts are said in: "A box is 3 m by 4 m."
_FACTS_WORDS = 4


def answers_in_sections(
    labels: Sequence[str], questions: Sequence[str], replies: Sequence[str]
) -> str:
    """A worksheet's answers, each question under its own label with its own givens. One
    problem's questions are headed by what each asks, never by the facts they share."""
    shared = len(_shared_setup(questions)) if len(set(questions)) > 1 else 0
    if len(questions[0][:shared].split()) < _FACTS_WORDS:
        shared = 0  # "Mr. " opens two questions and states nothing
    return "\n\n---\n\n".join(
        f"### {label} {_asked(question[shared:] or question)}\n\n{reply.strip()}"
        for label, question, reply in zip(labels, questions, replies, strict=True)
    )


def _asked(question: str) -> str:
    """What the question asks, short enough for a heading: all of it, or its last sentence."""
    whole = _MARKS.sub("", " ".join(question.split()))
    asked = whole if len(whole) <= _HEADING_CHARS else _SENTENCE_BREAK.split(whole)[-1]
    if len(asked) <= _HEADING_CHARS:
        return asked
    cut = asked[:_HEADING_CHARS].rsplit(" ", 1)[0]
    return f"{_whole_maths(cut)} …"


def _whole_maths(cut: str) -> str:
    """``cut`` up to a formula it ends inside."""
    for opening, closing in (("\\(", "\\)"), ("\\[", "\\]")):
        if cut.rfind(opening) > cut.rfind(closing):
            cut = cut[: cut.rindex(opening)]
    if cut.count("$$") % 2:
        cut = cut[: cut.rindex("$$")]
    elif cut.replace("$$", "").count("$") % 2:
        cut = cut[: cut.rindex("$")]
    return cut.rstrip()


def _shared_setup(parts: Sequence[str]) -> str:
    """The setup every part opens with, up to the end of its last sentence."""
    first = parts[0]
    size = min(len(part) for part in parts)
    same = next((i for i in range(size) if any(part[i] != first[i] for part in parts)), size)
    prefix = first[:same]
    end = max(prefix.rfind(". "), prefix.rfind("? "), prefix.rfind("! "))
    return prefix[: end + 2] if end >= 0 else ""
