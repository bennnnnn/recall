"""A worked solution states its result once, after the working, never above it.

Told to answer first, a model opened worked replies with a number it had not worked yet:
"The ratio of fuel used … is **5 : 7**" over working and a card that found 4 : 5, and
"The car covers **290 m**" over a sum of 310 m (a Class 9 book, 2026-10-30); the prompt
saying a calculation opens with its working did not hold. Right, it said the answer twice:
"**x = 3**" over Given, Required, Solution and a card showing x = 3 (2026-11-07), where a
textbook, and the reply's own layout, give the result once, at the end. In a reply with a
worked section (Given, Working, Solution, Required, Formula, Substitution or Steps) and an
answer card below it, a short lead above the section stating a number the working never
reaches (a guess) or what a card says (the answer, early: "x = 3", or "25 m" with its
unit) goes. So does one stating, in any words, a number a card shows that neither the
question nor the working's Given holds ("The area of the circle is **28.27 square units**."
over a card of ≈ 28.27 units², a list of the roots, a note: owner, 2026-11-30, "dont put
answer before working"); a working may also start at a "Step 1" heading. A digit the
question holds is not enough: "Let's solve 5x - 3 = 12 for x." over a card of x = 3 states
no result, and nor do a power, a power of ten's 10 or a formula's ½. A heading, a photo, or
a lead with no such number stays ("the car does not reach 100 m in 5 s" over a card of
25 m), and so does a long lead, which may be an answer of its own, and a lead on a turn
with no numbers to read (a photo's: "The image shows 2x + 3 = 7").

Below the cards it is not said again either (``drop_restated_tail``): asked to write
nothing outside its ```worked block, a model still closed with "The car's speed is
**20 m/s**, and the train's speed is **30 m/s**." under two cards showing just that
(2026-11-02). A short paragraph after the last card that states only the cards' numbers,
in words the reply or the question already holds, goes; a picture, or a sentence with a
number or a word of its own (a caveat, a direction the card lacks), stays.

The working's own last line stays, worked to its value ("$v = 15\\,\\mathrm{km/h}$" above a
card of 15 km/h), as a textbook closes its working before the boxed answer. From 2026-11-09
a pass dropped that line as the card's restatement, so the working stopped one step short
("v = 45 km / 3 h", then the card) in every subject; the owner's phone test of 2026-11-11
read that as working left unfinished, and the pass is gone.
"""

from __future__ import annotations

import re

from app.modules.chat.prompt_photos import sends_a_photo
from app.modules.chat.worked.card_walk import answer_cards, cards_text
from app.modules.chat.worked.question_values import worked_results
from app.modules.chat.worked.worked_language import WORKED_WORDS
from app.modules.chat.written_numbers import any_numbers
from app.modules.turn_reading.question_kinds import asks_reasoning
from app.services.law_binding.units import dimension_of
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER, answer_fence_value
from app.services.stem.closing_summary import is_one_line_summary
from app.services.stem.student_claim import STATED
from app.services.stem.workout import REQUIRED_PATTERN
from app.services.text.md_fence_scan import iter_fences, line_fences

# The first label of the working, as a heading or a bare line: **Given**, **Working**,
# ## Solution, "Given". Replies label it several ways; the guess sits above any of them.
_GIVEN = re.compile(
    rf"^[^\S\n]*(?:#{{1,4}}[^\S\n]+)?(?:\*\*)?(?:(?P<label>Given|Working|Solution|{REQUIRED_PATTERN}"
    r"|Formula|Substitution|Steps)(?:\*\*)?:?(?:\*\*)?[^\S\n]*"
    # A first step as a heading of its own: "### Step 1: Factor", "**Step 1 - Factor**".
    r"|(?P<step>Step[^\S\n]+1\b)[^\n*#]{0,60}(?:\*\*)?:?[^\S\n]*)$",
    re.I | re.M,
)
# The data the working starts from, under Given or what is asked; anything after is worked.
_DATA_LABELS = frozenset({"given", *(label.lower() for label in REQUIRED_PATTERN.split("|"))})
# A heading: "## Stage 1", "**Atomic structure of Mg**"; a bold sentence ("**The ratio is
# 1 : 5.**") is a statement, and so is a bold value ("**x = 3**", "**25 m**": ``_a_heading``).
_HEADING = re.compile(r"^\s*(?:#{1,6}\s|\*\*[^*]*[^*.!?\s]\*\*\s*$)")
_VALUE_SIGN = re.compile(r"[=≈]|\\approx\b")
# A line ending on a number and a word ("25 m", "Chapter 4 Kinematics"): a value only when
# the word is a unit. "Q7", "Ex 4" and "Step 1 of 3" end on no word at all.
_ENDS_ON_A_WORD = re.compile(r"\d\s*([^\W\d_][\w/²³·^°-]*)\s*$")
# Not a stated result: a photo, an image, a list, a table, display maths, a part's label,
# a note or a warning.
_KEEP = re.compile(
    r"^\s*(?:\[Image:|!\[|[-*+]\s|\d+[.)]\s|\||\$\$|\\\[|\(?[a-h]\)|\(?[ivx]+\)|\*\*\s*(?:part|\(?[a-h]\))"
    r"|(?:\*\*)?(?:note|warning|tip|remember|caution|assume|assumption)s?\b)",
    re.I,
)
# "4 : 5", "4/5", "\frac{4}{5}": a ratio is its pair, not two numbers any working holds.
# From a number's first digit: a search from each later one read the rest of a long run again
# (quadratic, the regex scan of 2026-12-14).
_RATIO = re.compile(r"(?<!\d)(\d+)\s*[:/]\s*(\d+)|\\[dt]?frac\{(\d+)\}\{(\d+)\}")
# "(15 milliseconds)": the same value in another unit, which the working need not reach.
_ASIDE = re.compile(r"\([^()]*\)")
_MOST_WORDS = 60


def _paragraphs(lead: str) -> list[tuple[int, int]]:
    """Each paragraph's (start, end) in ``lead``."""
    spans: list[tuple[int, int]] = []
    start = 0
    for gap in re.finditer(r"\n[^\S\n]*\n", lead):
        spans.append((start, gap.start()))
        start = gap.end()
    spans.append((start, len(lead)))
    return [(begin, end) for begin, end in spans if lead[begin:end].strip()]


def _numbers(text: str, comma: bool = False) -> set[str]:
    """The numbers ``text`` states, each ratio as one ("4:5")."""
    ratios = {
        f"{match.group(1) or match.group(3)}:{match.group(2) or match.group(4)}"
        for match in _RATIO.finditer(text)
    }
    return ratios | any_numbers(_RATIO.sub(" ", text), decimal_comma=comma)


# A card's value as a lead would write it, flattened: no LaTeX wrappers, spacing commands
# or markup; no gap around "=" or between a number and its unit; words stay apart.
_LATEX_WRAPPER = re.compile(r"\\(?:text|mathrm|operatorname)\{([^{}]*)\}")
_LATEX_SPACING = re.compile(r"\\[,;:! ]")
_MARKUP = re.compile(r"[$*`{}]")
# Blanks from where their run opens (quadratic from each blank of a long run, the regex scan of
# 2026-12-14).
_AROUND_EQUALS = re.compile(r"(?:(?<!\s)\s*|(?<=\s)(?!\s))=\s*")
_NUMBER_UNIT_GAP = re.compile(r"(\d)\s+(?=[^\W\d_])")
_MINUS_SIGN = "\u2212"
# A card's protocol line ("part: a"), not what it says.
_CARD_META = re.compile(r"^[a-z]+:\s", re.I)
_UNIT_LETTER = re.compile(r"[^\W\d_]")


def _flat(text: str) -> str:
    text = _MARKUP.sub("", _LATEX_SPACING.sub(" ", _LATEX_WRAPPER.sub(r"\1", text)))
    text = _NUMBER_UNIT_GAP.sub(r"\1", _AROUND_EQUALS.sub("=", text.replace(_MINUS_SIGN, "-")))
    return " ".join(text.split()).lower()


def _card_statements(text: str) -> set[str]:
    """What the cards say, flattened: each "x=3" whole, and a value with its unit ("25m").
    A bare number is not a statement: the question may hold it too."""
    said: set[str] = set()
    for card in answer_cards(text):
        for line in answer_fence_value(card.body(text)).splitlines():
            flat = _flat(line)
            if not flat or _CARD_META.match(line.strip()):
                continue
            if "=" in flat:
                said.add(flat)
            value = flat.rsplit("=", 1)[-1]
            if any_numbers(value) and _UNIT_LETTER.search(value):
                said.add(value)
    return said


def _says_whole(text: str, statement: str) -> bool:
    """``statement`` stands whole in ``text``: "x=3" is not in "x=30", "25m" not in "125m"."""
    start = text.find(statement)
    while start >= 0:
        before = text[start - 1 : start]
        after = text[start + len(statement) : start + len(statement) + 2]
        joined_before = bool(before) and (before.isalnum() or before in "._")
        joined_after = bool(after) and (
            after[0].isalnum() or after[0] == "_" or (after[0] in ".," and after[1:2].isdigit())
        )
        if not joined_before and not joined_after:
            return True
        start = text.find(statement, start + 1)
    return False


def _a_heading(line: str) -> bool:
    """A heading names something ("## Q7", "**Stage 1**"); one that says a value ("**x = 3**",
    "**25 m**") is a statement."""
    words = line.strip().strip("#*").strip()
    return (
        bool(_HEADING.match(line)) and not _VALUE_SIGN.search(line) and not _ends_on_a_value(words)
    )


def _ends_on_a_value(words: str) -> bool:
    """ "**25 m**", "**9.8 m/s²**" say a value; "## Section 2 Forces" names a part."""
    match = _ENDS_ON_A_WORD.search(words)
    return match is not None and dimension_of(match.group(1)) is not None


def _states_a_result(
    lead: str,
    span: tuple[int, int],
    fenced: list[tuple[int, int]],
    worked: set[str],
    said: set[str],
    comma: bool,
) -> bool:
    """Prose stating a number the working never reaches ("**5 : 7**" over working that
    found 4 : 5) or what a card says ("**x = 3**" over a card of x = 3). A heading, a photo,
    a fence (a photo's query), a list, a part or a note stays, and so does a lead whose
    numbers are only the question's."""
    begin, end = span
    if any(begin < fence_end and fence_start < end for fence_start, fence_end in fenced):
        return False
    stripped = lead[begin:end].strip()
    if _a_heading(stripped) or _KEEP.match(stripped):
        return False
    if bool(_numbers(_ASIDE.sub(" ", stripped), comma) - worked):
        return True
    flat = _flat(stripped)
    return any(_says_whole(flat, statement) for statement in said)


def _states_a_card(
    paragraph: str, fenced: list[tuple[int, int]], span: tuple[int, int], rest: str, comma: bool
) -> bool:
    """A lead paragraph, a list of the parts' results included, whose numbers are all the
    reply's below it and one of them a card's: the results said before they are worked."""
    if any(span[0] < end and start < span[1] for start, end in fenced):
        return False
    numbers = _plain_numbers(paragraph, comma)
    return (
        bool(numbers)
        and numbers <= _plain_numbers(rest, comma)
        and bool(numbers & _plain_numbers(_cards_text(rest), comma))
    )


def _cards_text(text: str) -> str:
    return cards_text(text).replace(UNCHECKED_ANSWER_MARKER, "")


def _data_numbers(rest: str, question: str, comma: bool) -> set[str]:
    """The numbers the working starts from: the question's, and its Given's (the lines under
    Given or what is asked, before the first worked label). With no worked label, every
    line above the first card: what it works may be anywhere there."""
    worked = next(
        (
            match.start()
            for match in _GIVEN.finditer(rest)
            if match.group("step") or (match.group("label") or "").lower() not in _DATA_LABELS
        ),
        None,
    )
    if worked is None:
        worked = next((card.fence.start for card in answer_cards(rest)), len(rest))
    # The question's own numbers whole, its exponents too ("x^2 + x - 6": a 2 it holds).
    return _plain_numbers(question, comma) | _values(rest[:worked], comma)


# What no lead states as a result: a power ("\mathrm{units}^{2}", "x^2", "m²"), a power of
# ten's 10 ("6.67 \times 10^{-11}"), and a formula's fraction ("\frac{1}{2}at^2").
_NOT_A_VALUE = re.compile(
    "(?:\\\\times|\u00d7|\\\\cdot)\\s*10\\s*\\^\\s*\\{?\\s*[-\u2212]?\\d+\\s*\\}?"
    "|\\^\\s*\\{?\\s*[-\u2212]?\\d+\\s*\\}?|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+"
    r"|\\[dt]?frac\s*\{\d+\}\s*\{\d+\}(?=\s*[A-Za-z\\(])"
)


def _values(text: str, comma: bool) -> set[str]:
    """The numbers ``text`` states as values, read alike in a lead, a card and the data."""
    return _plain_numbers(_NOT_A_VALUE.sub(" ", text), comma)


def _shown_values(rest: str, comma: bool) -> set[str]:
    """Every number the cards show."""
    return _values(_cards_text(rest), comma)


# Not the result said early, whatever its numbers: a picture.
_ASIDE_LINE = re.compile(r"^\s*(?:\[Image:|!\[)")


def _states_a_shown_value(
    paragraph: str,
    fenced: list[tuple[int, int]],
    span: tuple[int, int],
    shown: set[str],
    data: set[str],
    comma: bool,
) -> bool:
    """A lead paragraph stating a number a card shows that the question and its Given do not
    hold: the result, said before it is worked ("The area is **28.27 square units**." over the
    working and a card of 28.27; "x = 2 or x = 3" over a card of both, 2026-11-30). "Let's
    solve 5x - 3 = 12" over a card of x = 3 states only the question's numbers, and stays."""
    if any(span[0] < end and start < span[1] for start, end in fenced):
        return False
    stripped = paragraph.strip()
    if _a_heading(stripped) or _ASIDE_LINE.match(stripped):
        return False
    return bool((_values(_ASIDE.sub(" ", stripped), comma) & shown) - data)


def sent_a_picture(ctx: object) -> bool:
    """The turn's message carries a photo: its caption ("Solve question 4 in this photo") is
    no question to read the data from."""
    return sends_a_photo(getattr(ctx, "prompt_messages", None))


def drop_guessed_lead(
    text: str,
    *,
    laid_out: bool = False,
    decimal_comma: bool = False,
    question: str = "",
    photo: bool = False,
) -> str:
    """``text`` without a short lead above its working that states a result: a number the
    working and its card never reach, or one a card shows that the question and the
    working's Given do not hold (``question``: the user's message). ``laid_out``: the turn
    asked for a ```worked block, whose contract allows no sentence before it, so a lead of
    any length goes where it states the results, parts' lettered lines too ("a) The height
    is **3 cm**." over the parts' cards, 2026-11-21). ``photo``: the question is in a photo,
    so its data is the reply's Given alone, never the caption's digits."""
    given = _GIVEN.search(text)
    if given is None:
        return text
    if not any(card.fence.start > given.start() for card in answer_cards(text)):
        return text
    # A Given inside a fence (an example in code) is not the reply's.
    if line_fences(text)[text.count("\n", 0, given.start())] is not None:
        return text
    lead = text[: given.start()]
    if (len(lead.split()) > _MOST_WORDS and not laid_out) or not lead.strip():
        return text
    fenced = [(fence.start, fence.end) for fence in iter_fences(lead)]
    spans = _paragraphs(lead)
    rest = text[given.start() :]
    comma = decimal_comma
    # A number the question holds is no guess, whether or not the working writes it again.
    worked = _numbers(rest, comma) | any_numbers(f"{rest}\n{question}", decimal_comma=comma)
    said = _card_statements(rest)
    shown, data = _shown_values(rest, comma), _data_numbers(rest, "" if photo else question, comma)
    # With no data to tell the question's numbers from the result's (a photo's turn: "Solve
    # the problem in this image", no Given), a lead restating the problem it read stays.
    known = bool(data)
    if given.group("step") and not known:
        return text
    dropped = [
        _states_a_result(lead, span, fenced, worked, said, comma)
        or (
            known
            and _states_a_shown_value(lead[span[0] : span[1]], fenced, span, shown, data, comma)
        )
        or (laid_out and _states_a_card(lead[span[0] : span[1]], fenced, span, rest, comma))
        for span in spans
    ]
    # A line that introduced what went ("… legs of 5 cm:") goes with it.
    dropped = [
        gone or (lead[span[0] : span[1]].rstrip().endswith(":") and nxt)
        for span, gone, nxt in zip(spans, dropped, [*dropped[1:], False], strict=True)
    ]
    kept = [span for span, gone in zip(spans, dropped, strict=True) if not gone]
    if len(kept) == len(spans):
        return text
    head = "\n\n".join(lead[begin:end].strip("\n") for begin, end in kept)
    return f"{head}\n\n{text[given.start() :]}" if head else text[given.start() :]


# A restatement is short: one sentence or a few.
_TAIL_MOST_WORDS = 50
_TAIL_MOST_SENTENCES = 3
_SENTENCE_END = re.compile(r"[.!?](?:\s|$)")
# Not a sentence: a heading, a list, a table, a quote or a picture (a fence is a piece of
# its own, ``recap_pieces``).
_NOT_PROSE = re.compile(r"^\s*(?:#|[-*+]\s|\d+[.)]\s|\||>|!\[|\[Image:)")
_LETTERS = re.compile(r"[^\W\d_]{2,}")
_TEX_COMMAND = re.compile(r"\\[A-Za-z]+")
# The words that join a restatement and say nothing of their own.
_GLUE = frozenset(
    "the a an is are was were be and or of for to in on at by with its it their this that "
    "so thus therefore hence which has have then both each while whereas respectively "
    "approximately about roughly equal equals due we get our final".split()
)


def _words(text: str) -> set[str]:
    return {word.lower() for word in _LETTERS.findall(_TEX_COMMAND.sub(" ", text))}


def _card_numbers(text: str, comma: bool) -> set[str]:
    """The numbers the answer cards show."""
    found: set[str] = set()
    for card in answer_cards(text):
        found |= _numbers(card.body(text).replace(UNCHECKED_ANSWER_MARKER, ""), comma)
    return found


def _restates(paragraph: str, shown: set[str], known: set[str], comma: bool) -> bool:
    """A short sentence or few stating only numbers the cards show (``shown``), in words
    the reply or the question already holds (``known``)."""
    text = paragraph.strip()
    if not text or _NOT_PROSE.match(text):
        return False
    if len(text.split()) > _TAIL_MOST_WORDS or len(_SENTENCE_END.findall(text)) > (
        _TAIL_MOST_SENTENCES
    ):
        return False
    numbers = _numbers(text, comma)
    return bool(numbers) and numbers <= shown and _words(text) - _GLUE <= known


# The worked contract puts the substitution under its own heading after
# the card. Its numbers normally all occur in the question or the answer. The model may
# write the heading in the reply's language before the server does (``worked_language``).
_CHECK_WORDS = "|".join(re.escape(words["check"]) for words in WORKED_WORDS.values())
_CHECK_SECTION = re.compile(
    rf"^(?:\*\*|#{{1,6}}[ \t]+)(?:{_CHECK_WORDS})(?: \([a-h]\))?:?(?:\*\*:?|[ \t]*$)", re.I
)


def _tail_paragraphs(pieces: list[tuple[str, bool]], prose: str, pending: int | None) -> int | None:
    """Add ``prose`` to ``pieces``, keeping a headed check and its maths together, even across
    a blank line. ``pending``: where the open check section's unkept pieces start, or None
    outside one; returned for what follows a fence."""
    for begin, end in _paragraphs(prose):
        paragraph = prose[begin:end].strip("\n")
        first = paragraph.strip().splitlines()[0]
        if _CHECK_SECTION.match(first):
            pending = len(pieces)
        elif _a_heading(first):
            pending = None
        pieces.append((paragraph, True))
        pending = _kept_through(pieces, pending, paragraph)
    return pending


def _kept_through(pieces: list[tuple[str, bool]], pending: int | None, last: str) -> int | None:
    """The heading already gives this equality its role. The stream can carry it as plain
    text, inline maths, display maths or a fence. A section can explain the previous equality
    before checking the next root: everything through its last substitution is kept, leaving
    trailing prose and empty headings to the recap filters."""
    if pending is None or not _VALUE_SIGN.search(last):
        return pending
    for at in range(pending, len(pieces)):
        pieces[at] = (pieces[at][0], False)
    return len(pieces)


def recap_pieces(tail: str) -> list[tuple[str, bool]]:
    """Each piece and whether it can be recap prose. Fences and checks stay intact."""
    pieces: list[tuple[str, bool]] = []
    pending: int | None = None
    cursor = 0
    for fence in [*iter_fences(tail), None]:
        stop = len(tail) if fence is None else fence.start
        pending = _tail_paragraphs(pieces, tail[cursor:stop], pending)
        if fence is not None:
            pieces.append((tail[fence.start : fence.end].strip("\n"), False))
            pending = _kept_through(pieces, pending, tail[fence.body_start : fence.body_end])
            cursor = fence.end
    return pieces


def drop_restated_tail(text: str, question: str = "", *, decimal_comma: bool = False) -> str:
    """``text`` without a short paragraph after its last answer card that only says again
    what the cards show (module docstring). ``question``: the user's message, whose words
    (the car, due East) a restatement may use."""
    cards = list(answer_cards(text))
    if not cards:
        return text
    head, tail = text[: cards[-1].fence.end].rstrip(), text[cards[-1].fence.end :]
    shown = _card_numbers(head, decimal_comma)
    known = _words(head) | _words(question)
    pieces = recap_pieces(tail)
    # A one-line summary closing the reply stays, whatever it repeats (owner, 2026-11-22).
    last_prose = next((at for at in range(len(pieces) - 1, -1, -1) if pieces[at][1]), None)
    keep = [
        not (prose and _restates(piece, shown, known, decimal_comma))
        or (at == last_prose and is_one_line_summary(piece))
        for at, (piece, prose) in enumerate(pieces)
    ]
    if all(keep):
        return text
    return "\n\n".join([head, *_kept(pieces, keep)]) + ("\n" if text.endswith("\n") else "")


# A heading on its own line: "**Answer**", "**Summary:**", "### Final answer".
_BARE_HEADING = re.compile(r"#{1,4}[ \t]\S[^\n]*|\*\*[^*\n]+\*\*:?")


def _kept(pieces: list[tuple[str, bool]], keep: list[bool]) -> list[str]:
    """The pieces kept, without a heading every piece after it went from: the lines it
    headed went, and "**Answer**" stood alone at the reply's end (a reply in parts,
    2026-11-22). A bold line that is itself kept ("**Roots: 1 and 3**") is no such heading
    (review, #2527)."""
    out: list[str] = []
    for at, (piece, _prose) in enumerate(pieces):
        if not keep[at]:
            continue
        after = keep[at + 1 :]
        if after and not any(after) and _BARE_HEADING.fullmatch(piece.strip()):
            continue
        out.append(piece)
    return out


def _plain_numbers(text: str, comma: bool = False) -> set[str]:
    """Every number ``text`` writes, each on its own (a fraction's two as two)."""
    return any_numbers(text, decimal_comma=comma)


# A claim's sentence: from its lead-in to its end, a decimal point no end.
_CLAIM_SENTENCE = re.compile(r"(?:[^.?!\n]|\.(?=\d))*")


def _their_numbers(question: str, comma: bool) -> set[str]:
    """The numbers the question states as the student's own results: each its own working
    line reaches, and each a claim's sentence writes that the question writes nowhere else
    ("I got a_20 = 83, is that right?" after "Find the 20th term": 83, not 20)."""
    found = _plain_numbers(" ".join(worked_results(question)), comma)
    for claim in STATED.finditer(question):
        sentence = _CLAIM_SENTENCE.match(question, claim.end())
        end = sentence.end() if sentence else claim.end()
        rest = question[: claim.start()] + " " + question[end:]
        found |= _plain_numbers(question[claim.end() : end], comma) - _plain_numbers(rest, comma)
    return found


def drop_recap_tail(text: str, question: str = "", *, decimal_comma: bool = False) -> str:
    """``text`` without the working said again after its last card: asked to write nothing
    after its ```worked block, a model still worked every part again below the cards ("**a)
    BD and DC** … $$BD = 6.5$$ …", the parts' values as labelled lines, the derivation of n
    and its sum once more; hard geometry round, 2026-11-21). Prose after the last card that
    states no number the reply above it or the question lacks is that recap, and goes,
    save a closing sentence that sums it up in one line, which the owner wants
    (2026-11-12); a picture stays. A question asking for a proof or an explanation keeps
    what follows (``asks_reasoning``): it may be what was asked.

    A paragraph naming a result of the student's own is the verdict on it, and stays ("Your
    83 is close but not quite: 3 + 19 x 4 = 79" under the cards of a question sent with "I
    got 83"): the pass took it from every such reply that ran past a line (lena#48, ravi#55,
    #95; STEM round, 2026-12-06). Their result is a number their own working line reaches
    ("area = 10 x 6 = 60", ``question_values.worked_results``) or one a claim names ("I got
    83", ``student_claim.STATED``); a question with neither keeps no paragraph so."""
    cards = list(answer_cards(text))
    if not cards or asks_reasoning(question):
        return text
    head, tail = text[: cards[-1].fence.end].rstrip(), text[cards[-1].fence.end :]
    pieces = recap_pieces(tail)
    prose = [piece for piece, is_prose in pieces if is_prose]
    if not prose or (len(prose) == 1 and is_one_line_summary(prose[0])):
        return text
    comma = decimal_comma
    worked = _plain_numbers(head, comma)
    said = set().union(*(_plain_numbers(piece, comma) for piece in prose))
    if said - (worked | _plain_numbers(question, comma)):
        return text
    # A result of theirs the cards show is right, and a recap saying it again still goes.
    theirs = _their_numbers(question, comma) - _card_numbers(head, comma)
    summary = prose[-1] if is_one_line_summary(prose[-1]) else None
    keep = [
        not is_prose or piece is summary or bool(_plain_numbers(piece, comma) & theirs)
        for piece, is_prose in pieces
    ]
    if all(keep):
        return text
    return "\n\n".join([head, *_kept(pieces, keep)]) + ("\n" if text.endswith("\n") else "")
