"""A question's labelled parts, for every subject: "(i) protons, (ii) neutrons, (iii) electrons".

A verified result answers one thing. A question in labelled parts asks several, so an
instant reply built from that one result drops the rest: "determine the number of
(i) protons, (ii) neutrons, (iii) electrons" was answered "N = 12" alone (2026-10-30).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.law_binding.ask import ASK_VERBS

# A part's letter, a to h: "(a)", "b)", and the Answer heading's "**Answer (c)**". One owner
# for every subject's labels; a reader with a narrower set says so where it reads.
PART_LETTER = "[a-h]"
# A part's name in its label: a letter, or a roman numeral i to viii ("(ii)", "vi)").
PART_NAMES = rf"{PART_LETTER}|i{{1,3}}|iv|vi{{0,3}}"
# "(a)", "b)", "(ii)": a labelled part. Two or more distinct labels are parts.
_BRACKETED = re.compile(rf"(?:^|[\s,;:.?!])\(?({PART_NAMES})\)(?=\s)", re.IGNORECASE)
# "a. Find the speed", "ii. the distance": a lowercase name and a full stop, where a line or a
# sentence starts. Anywhere else a letter and a stop end a sentence ("Solve for a. Then find
# b."), name a plan ("Plan B."), or abbreviate ("i.e."), and none of those is a part.
_DOTTED = re.compile(rf"(?:^|(?<=\n)|(?<=[.?!:;]\s))[ \t]*(?-i:({PART_NAMES}))\.(?=\s)")
# Any label after a space, "a." inline too ("Find her weight a. on the earth b. on the moon"):
# for a reader that takes only a whole a, b, c run, each part of which must solve on its own.
_INLINE = re.compile(rf"(?:^|(?<=[\s,;:.?!]))\(?({PART_NAMES})[).](?=\s)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class PartLabel:
    """One part label of a question: its name ("b", "ii"), lowercase, where the label starts
    (its bracket, or its letter) and where the part's own words start."""

    name: str
    start: int
    end: int


def part_labels(text: str, *, inline: bool = False) -> list[PartLabel]:
    """Every part label of ``text``, in order: "(a)", "b)", "(ii)" anywhere, and "a." where a
    line or a sentence starts, unless the run is the question's answer options ("a. 2 m/s²"
    lines, or "P(3 heads)? A) 1/3 B) 1/6" in brackets). The one label set every subject reads
    (structure audit S1-3: physics read "a." and the other readers did not). ``inline``: "a."
    after any space too, options and all, for a reader that takes only a whole a, b, c run of
    parts it then solves one by one (physics')."""
    if inline:
        return [_label(text, match) for match in _INLINE.finditer(text)]
    found: dict[int, PartLabel] = {}
    for pattern in (_BRACKETED, _DOTTED):
        labels = [_label(text, match) for match in pattern.finditer(text)]
        if _options(text, labels, closed=pattern is _BRACKETED):
            continue
        for label in labels:
            found.setdefault(label.start, label)
    return [found[start] for start in sorted(found)]


def _label(text: str, match: re.Match[str]) -> PartLabel:
    at = match.start(1)
    start = at - 1 if at and text[at - 1] == "(" else at
    return PartLabel(match.group(1).lower(), start, match.end())


def _options(text: str, labels: list[PartLabel], *, closed: bool = False) -> bool:
    """A question's answer options, not its parts: "What is its acceleration?\na. 2 m/s²\nb.
    4 m/s²", "Find its acceleration.\na. 2 m/s²", "P(3 heads)? A) 1/3 B) 1/6 C) 1/8". The words
    before them ask, and every one is a bare answer: a value with its unit, or a word or two
    (review of #2744). "a. after 1 s", "a. On the earth, where g = 10 m/s²" and "a. 2x + 3x"
    are parts.

    ``closed``: bracketed labels, which also run inside a sentence ("Find the distance fallen
    after (a) 1 s (b) 2 s": parts, each a bare value). They are options only after a whole
    question, its "?" right before the first, not asked of each item, lettered from a ("A) … B)
    …", never "(i) protons, (ii) neutrons"), and each one a bare answer under a capital, a value
    or a fraction under a small letter ("What is the molar mass of each? (a) NaCl (b) KBr" asks
    two parts). Read as four parts, a multiple-choice derivative got four workings, one per
    option (STEM round, 2026-12-06)."""
    stem = text[: labels[0].start] if labels else ""
    if not labels or not _ASKS.search(stem):
        return False
    ends = [label.start for label in labels[1:]] + [len(text)]
    answers = [text[label.end : end].strip() for label, end in zip(labels, ends, strict=True)]
    if not closed:
        return all(_BARE_ANSWER.fullmatch(answer) for answer in answers)
    names = [label.name for label in labels]
    if not stem.rstrip().endswith("?") or names != list("abcdefgh"[: len(names)]):
        return False
    # "What is the simplest form of each? (a) 6/8 (b) 10/15" asks of every item: parts.
    if _EACH.search(re.split(r"[.!\n]", stem)[-1]):
        return False
    capitals = all(text[label.start : label.end].lstrip("(")[:1].isupper() for label in labels)
    option = _BARE_OPTION if capitals else _VALUE_OPTION
    return all(option.fullmatch(answer) for answer in answers)


# A question asked of every item it lists, not a choice of one (review of #2899).
_EACH = re.compile(r"\b(?:each|both|every)\b", re.IGNORECASE)
# Words that ask: a question mark, or a verb that asks ("find", "how much").
_ASKS = re.compile(rf"\?|{ASK_VERBS.pattern}", re.IGNORECASE)
# A value: a number with a short unit ("2 m/s²", "11", "-3.5 kJ").
_VALUE = r"[-+\u2212]?\d[\d.,]*(?:[ \t]*[^\s\d.,;]{1,8})?"
# A fraction, as a lettered option gives one ("1/2", "-3/4").
_FRACTION = r"[-+\u2212]?\d+[ \t]*/[ \t]*\d+"
# A word or two ("Paris", "noble gas").
_WORDS = r"[^\W\d_]+(?:[ \t][^\W\d_]+)?"
# A bare answer, with a stop or a comma after it.
_BARE_ANSWER = re.compile(rf"(?:{_VALUE}|{_WORDS})[.,;]?")
# A bracketed option: under a capital any bare answer or a fraction, under a small letter
# only a value or a fraction.
_BARE_OPTION = re.compile(rf"(?:{_FRACTION}|{_VALUE}|{_WORDS})[.,;]?")
_VALUE_OPTION = re.compile(rf"(?:{_FRACTION}|{_VALUE})[.,;]?")


# Said to the model beside a verified result that answers one of those parts.
ONE_PART_NOTE = (
    "The question has more labelled parts than this verified result answers. "
    "Answer every part, in the question's order and under its own label, and use this "
    "result for its part."
)


# The verified result answers only part of the question, in any subject: "how far does it
# land and what's the max height" was answered with the height, then "Want me to work out the
# horizontal range too?" (2026-11-04), since the policy says to copy the verified numbers; "how
# high up the wall does it reach and what angle does it make with the ground" with the height
# alone (QA chat, 2026-12-09).
PARTIAL_RESULT_NOTE = (
    "This verified result answers only part of the question. Answer every other part "
    "the question asks yourself, in this reply: work it out from the givens and the "
    "verified values, and check it before you write it. Give every part, in the order "
    "asked, its own heading **Answer (a)**, **Answer (b)**, … with its value and units. "
    "Never offer to work a part out later, and never leave one out."
)


def asks_more_parts(text: str, answers: str) -> bool:
    """``text`` has more labelled parts than ``answers`` has lines."""
    lines = [line for line in answers.splitlines() if line.strip()]
    return labelled_parts(text) > max(len(lines), 1)


def labelled_parts(text: str) -> int:
    """How many distinct part labels ``text`` has; 0 when fewer than two."""
    labels = {label.name for label in part_labels(text)}
    return len(labels) if len(labels) >= 2 else 0


def labelled_part_texts(text: str) -> tuple[str, tuple[str, ...]]:
    """The statement before the first label, and each labelled part's own words in order;
    no parts unless ``text`` has two distinct labels or more, each used once."""
    found = part_labels(text)
    labels = [label.name for label in found]
    if len(labels) < 2 or len(set(labels)) != len(labels):
        return text.strip(), ()
    parts = tuple(
        text[label.end : end].strip(" \t\n,;")
        for label, end in zip(
            found, [*(label.start for label in found[1:]), len(text)], strict=True
        )
    )
    return text[: found[0].start].strip(), parts


def labelled_parts_by_label(text: str) -> dict[str, str]:
    """Each labelled part's own words by its label ("a": "Sketch y = x^2 ..."); empty unless
    ``text`` has two distinct labels or more, each used once."""
    _stem, parts = labelled_part_texts(text)
    if not parts:
        return {}
    labels = [label.name for label in part_labels(text)]
    return dict(zip(labels, parts, strict=True))


_SOLVE_INTRO = re.compile(r"(?:solve(?:\s+the\s+following(?:\s+equations)?)?[: ]*)?", re.I)
_JOINING_AND = re.compile(r"\band\s*$", re.I)
_EQUATION_WITHOUT_PROSE = re.compile(r"[0-9A-Za-z\s.^*/+\-\u2212²³()=]+")
_WORD = re.compile(r"[A-Za-z]{2,}")


# Only for a whole ordered run of equations. A closing mark may touch the
# instruction, but not a coefficient ("(2)x" is a product) or decimal digits.
_EQUATION_LABEL = re.compile(
    rf"(?:^|(?<=[\s,:;?!]))\(?({PART_NAMES}|[1-8])[.)](?=\s|[a-z]{{2,}}[\s:])", re.I
)
_LABEL_RUNS = (tuple("abcdefgh"), tuple("12345678"), tuple("i ii iii iv v vi vii viii".split()))


def ordered_equations(text: str) -> tuple[tuple[str, str], ...]:
    """Label and body for each equation in a flat worksheet, in the user's order."""
    # In "1. Solve 2x = 6. 2. Solve ...", 6 ends the equation. A label
    # cannot immediately follow an operator, even with spaces in between.
    labels = [
        _label(text, match)
        for match in _EQUATION_LABEL.finditer(text)
        if not text[: match.start()].rstrip().endswith(tuple("=+-*/^\u2212("))
    ]
    names = tuple(label.name for label in labels)
    if len(names) < 2 or not any(names == run[: len(names)] for run in _LABEL_RUNS):
        return ()
    parts = _equation_bodies(text, labels)
    return tuple(zip(names, parts, strict=True)) if parts else ()


def labelled_equations(text: str, *, plain_only: bool = False) -> tuple[str, ...]:
    """An ordered list of equations under a shared solve instruction.

    Splitting a turn requires an expression alone in each part. A trailing qualifier
    can govern every part, so leave it on the original request.
    """
    labels = part_labels(text)
    if len(labels) < 2 or [label.name for label in labels] != list("abcdefgh"[: len(labels)]):
        return ()
    parts = _equation_bodies(text, labels)
    if plain_only and any(
        _EQUATION_WITHOUT_PROSE.fullmatch(part) is None or _WORD.search(part) for part in parts
    ):
        return ()
    return parts


def _equation_bodies(text: str, labels: list[PartLabel]) -> tuple[str, ...]:
    if _SOLVE_INTRO.fullmatch(text[: labels[0].start].strip()) is None:
        return ()
    ends = [label.start for label in labels[1:]] + [len(text)]
    parts = tuple(
        _JOINING_AND.sub("", text[label.end : end]).lstrip().rstrip(" \t\n,;.")
        for label, end in zip(labels, ends, strict=True)
    )
    return parts if all("=" in part for part in parts) else ()


def part_named(text: str, label: str) -> str | None:
    """The words of ``text``'s part labelled ``label`` ("b", "(ii)"), or None when it has no
    such part (or no labelled parts)."""
    _stem, parts = labelled_part_texts(text)
    if not parts:
        return None
    labels = [label.name for label in part_labels(text)]
    return dict(zip(labels, parts, strict=True)).get(label.strip("()").lower())


# "1. Draw a free-body diagram", "2) Calculate the weight": a numbered part at a line's start,
# after any list or emphasis marks ("**1.**", "> 2.").
_NUMBERED_PART = re.compile(r"^[ \t>*#]*\(?(\d{1,2})[.)](?!\d)", re.MULTILINE)


def statement_before_parts(text: str) -> str | None:
    """The statement a question in parts sets out before its first part: what the question
    is about, without the asks of its parts. Parts are numbered lines starting at 1 ("1.
    Draw ...", "2. Calculate ...") or labelled ones ("(a)", "b)"). None for a question not in
    parts, or one whose first part comes first."""
    numbered = list(_NUMBERED_PART.finditer(text))
    if len(numbered) >= 2 and [int(m.group(1)) for m in numbered[:2]] == [1, 2]:
        return text[: numbered[0].start()].strip() or None
    stem, parts = labelled_part_texts(text)
    return (stem or None) if parts else None


# A part's label as a line or a read names it: "b", "(b)", "part b", "(ii)".
_NAMED_LABEL = re.compile(rf"^(?:part\s+)?\(?({PART_NAMES})\)?$", re.IGNORECASE)


def named_label(said: str) -> str | None:
    """The part label ``said`` names ("part b" is "b"), or None when it names no label."""
    found = _NAMED_LABEL.match(said.strip(" .:?"))
    return found.group(1).lower() if found else None


def with_only_part(text: str, label: str) -> str | None:
    """``text`` as one labelled part asks it: the statement before the labels and that part's
    own words; None when ``text`` has no part ``label``."""
    words = part_named(text, label)
    if words is None:
        return None
    stem, _parts = labelled_part_texts(text)
    return f"{stem} {words}".strip()
