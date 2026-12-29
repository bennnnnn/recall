"""Which turns get follow-up questions, and which of the model's candidates are kept.

``related_prompts`` asks the model and caches the result; this module holds the
rules on either side of that call, with no model and no Redis: whether a turn
continues a subject problem (``follow_up_thread``) or is a real general question
(``follow_up_topic``), and which candidate questions are short, on topic and new
(``accepted_questions``).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any, NamedTuple

from app.modules.chat.clarify_card import CLARIFY_FENCE
from app.modules.chat.follow_up_thread import Followed, subject_for_related, thread_problem
from app.modules.chat.follow_up_words import LATIN, STOP_WORDS, TOPIC_WORD, topic_words
from app.modules.chat.picture_fences import APP_PICTURES
from app.modules.chat.related.latex import MATH_SPAN, chip_text
from app.modules.chat.related.repeats import (
    changes_a_kept_symbol,
    changes_a_kept_unit,
    repeats_earlier,
)
from app.modules.turn_reading.lesson_flow import has_lesson_title
from app.modules.turn_reading.personal import is_personal_disclosure_turn
from app.modules.turn_reading.routing import is_lightweight_chat_turn
from app.modules.turn_reading.writing_kind import writing_request_kind
from app.services.latex_groups import group_end
from app.services.text.md_fence_scan import iter_fences, read_fence_marker
from app.services.text.text_normalize import collapse_ws, straighten_apostrophes

# Questions shown under a reply: three, or none.
MAX_QUESTIONS = 3
_ANSWER_CHARS = 800
# A reply as the chip model reads it: a long lesson whole, a picture's data and sources not.
_REPLY_SAID_CHARS = 2400
_UNSAID_FENCES = APP_PICTURES | {"sources", "photo"}
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# "What if it was 5?" does not say what is 5: the 3, the right side, or x.
_VAGUE_WHAT_IF = re.compile(
    r"^what\s+if\s+(?:it|that|this|they)\s+(?:was|were|is|are)\s+[-+]?\d[\d.,]*\s*\??$",
    re.IGNORECASE,
)
# A word in any script: "Какой", "ዶሮ" and "pâte" count as words, not only ASCII.
# The marks written on a letter are part of its word, though a pattern takes none for a letter:
# without them "क्या" and "উত্তর" were cut into pieces too short to count.
_MARKS = "".join(c for c in map(chr, range(0x300, 0x10000)) if unicodedata.category(c)[0] == "M")
_WORD = re.compile(rf"[^\W\d_](?:[^\W\d_]|[{_MARKS}])+")
# A digit glued to a radical (`^5\sqrt{x}`) or to a variable (`x5`).
_GLUED_RADICAL = re.compile(r"\^\s*\d+\s*\\sqrt")
_GLUED_VARIABLE = re.compile(r"(?<![A-Za-z\\^_{])[A-Za-z]\d+")
_MIN_QUESTION_WORDS = 4
# One line on a phone, two at most: a follow-up is a tap, not a problem set.
_MAX_QUESTION_CHARS = 64
_MAX_QUESTION_WORDS = 12
# A general answer this short is a quick reply or a question back to the user.
_GENERAL_MIN_ANSWER_CHARS = 280
_GENERAL_MIN_QUESTION_WORDS = 3
_CONTENT_WORD = re.compile(rf"[{LATIN}]{{5,}}")
_UNIT_TOKEN = re.compile(r"[a-z]+/[a-z]+")


def _digit_skeleton(text: str) -> str:
    return _NUMBER.sub("#", collapse_ws(text).casefold())


def _folded_question(text: str) -> str:
    return collapse_ws(text).casefold().rstrip("?").strip()


def _prev_significant(text: str) -> str:
    stripped = text.rstrip()
    return stripped[-1] if stripped else ""


def _space_math_span(span: str) -> str:
    """Put a space on each side of = and of a binary + or -."""
    out: list[str] = []
    i = 0
    n = len(span)
    while i < n:
        ch = span[i]
        if ch == "\\":
            j = i + 1
            while j < n and span[j].isalpha():
                j += 1
            out.append(span[i:j])
            i = j
            continue
        if ch in "^_":
            if i + 1 < n and span[i + 1] == "{":
                j = group_end(span, i + 1)
                out.append(span[i:j])
                i = j
                continue
            out.append(ch)
            i += 1
            continue
        prev = _prev_significant("".join(out))
        binary = ch == "=" or (ch in "+-" and prev not in {"", "=", "+", "-", "*", "/", "(", "^"})
        if binary:
            if out and not "".join(out).endswith(" "):
                out.append(" ")
            out.append(f"{ch} ")
            i += 1
            while i < n and span[i] == " ":
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out).strip()


_QUESTION_OPENER = re.compile(
    r"^(?:how|what|why|when|where|which|who|whose|can|could|should|would|is|are|do|does|"
    r"did|will)\b",
    re.IGNORECASE,
)


def _symbols_stay_apart(text: str) -> bool:
    for span in MATH_SPAN.findall(text):
        if _GLUED_RADICAL.search(span) or _GLUED_VARIABLE.search(span):
            return False
    return True


def _one_short_line(text: str) -> bool:
    """One question that fits a line or two, not a restated problem (its maths plain)."""
    visible = collapse_ws(text)
    if len(visible) > _MAX_QUESTION_CHARS or len(visible.split()) > _MAX_QUESTION_WORDS:
        return False
    # "A car travels 120 km in 2 h. What is its speed?" is a problem set,
    # not a tap. A decimal point (2.5) is not a sentence end.
    return re.search(r"[.!?:;]\s+\S", visible.rstrip("?")) is None


# A symbol with a subscript written bare: "v_f", "v_0", "x_{1}", read as maths so the chip
# shows it lowered ("v_f" showed as typed, live 2026-11-02). Not a name in code ("x_train").
_BARE_SUBSCRIPT = re.compile(r"(?<![\w$\\])[A-Za-z]_(?:\{[^{}\n]+\}|[A-Za-z0-9]{1,3}(?!\w))")


def _symbol(match: re.Match[str]) -> str:
    """A bare subscripted symbol in maths, its subscript braced: in TeX "v_min" lowers the
    m alone ("vₘin" on a chip, phys30 2026-11-16), so it is ``$v_{min}$``."""
    letter, _, script = match.group().partition("_")
    if script.startswith("{") or len(script) == 1:
        return f"${match.group()}$"
    return f"${letter}_{{{script}}}$"


def _typeset_symbols(text: str) -> str:
    """Each bare subscripted symbol outside a maths span, in $...$: maths the chip lowers."""
    pieces: list[str] = []
    last = 0
    for span in MATH_SPAN.finditer(text):
        pieces.append(_BARE_SUBSCRIPT.sub(_symbol, text[last : span.start()]))
        pieces.append(span.group())
        last = span.end()
    pieces.append(_BARE_SUBSCRIPT.sub(_symbol, text[last:]))
    return "".join(pieces)


# Chips came back lowercase: "how do i solve these?" (2026-11-02). A question opens with
# a capital; a symbol that opens it keeps its case, which is its meaning. A lone "i" is
# left as written: it is the speaker or the imaginary unit ("1 + i", "what does i squared
# equal?", "(i)"), and four review rounds each found a chip the speaker rule misread.
_FIRST_WORD = re.compile(r"[^\W\d_]+(?![\w'’-])|[^\W\d_]['’]")  # noqa: RUF001


def sentence_case(question: str) -> str:
    """``how do you find mass from moles?`` → ``How do you find mass from moles?``."""
    first = _FIRST_WORD.match(question)
    apostrophes = "'\u2019"  # straight and typed
    if first is not None and first.group(0).rstrip(apostrophes).islower() and _a_word(first):
        return question[0].upper() + question[1:]
    return question


def _a_word(first: re.Match[str]) -> bool:
    """The chip opens on a word, not a symbol: ``x + 2 = 5``, ``f(x) = 3x`` and
    ``sin(x) = 0`` keep their case, which is their meaning."""
    after = first.string[first.end() :].lstrip()[:1]
    return len(first.group(0)) > 1 and after not in set("(=+-*/^_<>≤≥")


class _Prepared(NamedTuple):
    """A candidate as the rules compare it (its maths in $...$) and as the chip shows it."""

    compared: str
    shown: str


def _prepare_question(candidate: str) -> _Prepared | None:
    """A short full question with a variable and a number kept apart, or none."""
    cleaned = sentence_case(_typeset_symbols(collapse_ws(candidate).strip("\"'“”")))
    if not cleaned.endswith("?") and _QUESTION_OPENER.match(cleaned):
        # The model left off the mark ("why does everest grow taller"): the question is whole.
        cleaned = cleaned.rstrip(".") + "?"
    if not _symbols_stay_apart(cleaned):
        return None
    compared = MATH_SPAN.sub(lambda span: f"${_space_math_span(span.group(1))}$", cleaned)
    # Shown as plain text, its maths in characters (``related.latex``): a chip showed the
    # model's "45^\textdegree" and "20\ \text{m/s}"; one with no plain form is left out.
    shown = chip_text(compared)
    if shown is None:
        return None
    letter_words = _WORD.findall(shown)
    # A sum such as "What is 3 + 5?" is short, and it still names the problem.
    # "How" does not.
    short_with_number = _NUMBER.search(shown) is not None and len(letter_words) >= 2
    long_enough = len(letter_words) >= _MIN_QUESTION_WORDS or short_with_number
    if not shown.endswith("?") or not long_enough or not _one_short_line(shown):
        return None
    return _Prepared(compared, shown)


# "What if it took 10 s?" and "Why does that work?" point back at the
# problem instead of naming it; a short follow-up is allowed to.
_BACK_REFERENCE = re.compile(
    r"^(?:what|and) if\b|\b(?:it|its|it's|this|that|these|those|they|same|instead)\b",
    re.IGNORECASE,
)


def _keep_question(
    question: str,
    candidate: str,
    problem: str | None,
    anchors: set[str],
) -> bool:
    cleaned = collapse_ws(candidate)
    if _VAGUE_WHAT_IF.match(cleaned):
        return False
    if not cleaned:
        return False
    folded = cleaned.casefold()
    if _folded_question(cleaned) == _folded_question(question):
        return False
    if "suggestion" in folded:
        return False
    if _digit_skeleton(cleaned) == _digit_skeleton(question):
        return False
    if (
        problem is not None
        and problem != question
        and _folded_question(cleaned) == _folded_question(problem)
    ):
        return False
    # "3 + 4" has no long word. A follow-up that mentions neither 3 nor 4,
    # nor points back at the problem, left it.
    if anchors and not (_mentions_anchor(cleaned, anchors) or _BACK_REFERENCE.search(cleaned)):
        return False
    return True


def _problem_anchors(question: str) -> set[str]:
    folded = collapse_ws(question).casefold()
    numbers = set(_NUMBER.findall(folded))
    if not numbers:
        return set()
    # "Why convert km/h to m/s first?" names the problem by its unit.
    return numbers | set(_CONTENT_WORD.findall(folded)) | set(_UNIT_TOKEN.findall(folded))


def topic_anchors(question: str, reply: str) -> set[str]:
    """Words that keep a general follow-up on the user's topic.

    The question's words, and the topic words of the whole reply's prose: "Can I use
    whole wheat flour?" stays with a sourdough answer that mentions flour. The reply's
    first 800 characters and its five-letter words were too few: under a flat-tire answer
    "How do I jack up the car?" and "Do I need to torque the nuts?" were dropped
    (2026-10-29). Fillers ("good", "sure"), links and code are no topic. A question in a
    script without Latin letters has none, and the check stays off.
    """
    asked = {
        word
        for word in TOPIC_WORD.findall(collapse_ws(question).casefold())
        if word not in STOP_WORDS
    }
    if not asked:
        return set()
    return asked | topic_words(straighten_apostrophes(_reply_prose(reply)))


_LINK = re.compile(r"https?://\S+")


def _reply_prose(reply: str) -> str:
    """The reply without its fenced blocks and links."""
    kept, last = [], 0
    for fence in iter_fences(reply):
        kept.append(reply[last : fence.start])
        last = fence.end
    kept.append(reply[last:])
    return _LINK.sub(" ", "".join(kept))


def _mentions_anchor(follow_up: str, anchors: set[str]) -> bool:
    folded = collapse_ws(follow_up).casefold()
    # A reply's topic words are singular: "nut" anchors "the nuts".
    return any(re.search(rf"\b{re.escape(anchor)}s?\b", folded) for anchor in anchors)


def accepted_questions(
    question: str,
    raw: list[str],
    problem: str | None = None,
    anchors: set[str] | None = None,
    earlier: Sequence[str] = (),
) -> list[str]:
    """The candidates to show: short, on topic, and new to the chat. ``earlier`` is what
    it already asked: the user's earlier lines and the questions shown before."""
    if anchors is None:
        anchors = _problem_anchors(question)
        if problem is not None and problem != question:
            anchors |= _problem_anchors(problem)
    kept: list[_Prepared] = []
    for item in raw:
        prepared = _prepare_question(item)
        # Held to the user's words as written: their x^2, never the chip's x².
        if prepared is None or not _keep_question(question, prepared.compared, problem, anchors):
            continue
        if _repeats(prepared, earlier, kept) or _changes_a_kept_quantity(prepared, kept):
            continue
        kept.append(prepared)
        if len(kept) == MAX_QUESTIONS:
            break
    return [line.shown for line in kept]


def _changes_a_kept_quantity(prepared: _Prepared, kept: Sequence[_Prepared]) -> bool:
    """A second what-if in one set on a symbol, or in a unit, one before it changes."""
    for form in ("compared", "shown"):  # $v_0$ as the model wrote it, v₀ as it shows
        if changes_a_kept_symbol(getattr(prepared, form), [getattr(line, form) for line in kept]):
            return True
    return changes_a_kept_unit(prepared.shown, [line.shown for line in kept])


def _repeats(prepared: _Prepared, earlier: Sequence[str], kept: Sequence[_Prepared]) -> bool:
    """Whether the chat asked it already: the user's lines are typed and the chips shown
    before are plain text, so it is compared both ways."""
    if repeats_earlier(prepared.compared, [*earlier, *(line.compared for line in kept)]):
        return True
    return repeats_earlier(prepared.shown, [*earlier, *(line.shown for line in kept)])


def answer_excerpt(answer: str, chars: int = _ANSWER_CHARS) -> str:
    # The fence lines go; a code block's body reads as text.
    lines = [line for line in answer.split("\n") if read_fence_marker(line, lenient=True) is None]
    return collapse_ws(" ".join(lines).replace("```", " "))[:chars]


def reply_said(reply: str, chars: int = _REPLY_SAID_CHARS) -> str:
    """What a reply told the user, for the chip model to ask none of it again: its words
    and code, without a picture's data or the search results (``APP_PICTURES``). Its first
    800 characters left out the formulas a projectile lesson listed further down, and the
    chips asked for them (round 2, 2026-12-06)."""
    kept, last = [], 0
    for fence in iter_fences(reply):
        if fence.lang in _UNSAID_FENCES:
            kept.append(reply[last : fence.start])
            last = fence.end
    kept.append(reply[last:])
    return answer_excerpt("".join(kept), chars)


# A line that asks for something to know: a question, or "explain", "tips for", "pros
# and cons of", "make me a plan". A draft is a writing request and gets none.
_ASKS_TO_KNOW = re.compile(
    r"^(?:how|what|what's|whats|why|when|where|which|who|whose|can|could|would|should|"
    r"is|are|was|were|do|does|did|will|explain|tell me|teach me|show me|give me|list|"
    r"compare|describe|summari[sz]e|recommend|suggest|help me|go over|ideas?|tips?|best|"
    r"pros and cons|make me|plan (?:a|an|my|our|the|me)|create)\b",
    re.IGNORECASE,
)
# Where a texted question may start after an opener: "ok cool. random but whats a cheap
# dinner…", "visiting asu campus saturday, wheres a cheap good taco spot near there". Read
# only at the line's start, 30 of one student's 90 everyday turns got no follow-ups (leo,
# live test, 2026-12-03). A light gate: the chip model decides the rest (``asks``).
_CLAUSE_START = re.compile(r"(?:[.!;:,]\s+|\s(?:but|and|so|anyway|also|ok|okay|then)\s+)")
# What opens a question after an opener: a question word or a plain ask, never a word news
# opens with too ("…, did a double shift", "…, best night ever", "no, was 400").
_CLAUSE_ASK = re.compile(
    r"(?:how|hows|what|what's|whats|why|whys|when|where|wheres|which|who|whos|whose|"
    r"isnt|arent|doesnt|(?:can|could|would|should|will) (?:u|you|i|we)|"
    r"tell me|teach me|show me|give me|explain|go over|recommend|suggest|help me|make me)\b",
    re.IGNORECASE,
)


# A question mark as Latin, Spanish, CJK (full-width) and Arabic text write it.
_QUESTION_MARKS = ("?", "\u00bf", "\uff1f", "\u061f")


# An opener of a word or two that names nothing, then a plain ask: "actually can u go over the
# stages of cell respiration", "hey could you explain osmosis". Its follow-ups were missing for
# that word alone (live chat, 2026-12-08). Only an opener's own words, and only a plain ask
# after them: a question word or an ask verb after any word is as often news ("thats why i
# quit", "they tell me i look like my dad"; review of #2950).
_OPENER = re.compile(
    r"^(?:(?:actually|hey|hi|wait|yo|pls|please|hmm+|um+|uh+|ok|okay|so|oh|btw|also|and|but|"
    r"lol|quick question|real quick)[,.!]?\s+){1,2}",
    re.IGNORECASE,
)
_OPENER_ASK = re.compile(
    r"(?:(?:can|could|would|will) (?:u|you)|tell me|teach me|show me|give me|explain|"
    r"go over|recommend|suggest|help me|make me)\b",
    re.IGNORECASE,
)


def _may_ask(text: str) -> bool:
    """A light gate before the chip model: a "?", a line that opens like a question or an
    ask, a clause that opens with a question word or a plain ask, or a plain ask after an
    opener's own words."""
    if any(mark in text for mark in _QUESTION_MARKS) or _ASKS_TO_KNOW.match(text):
        return True
    opener = _OPENER.match(text)
    if opener is not None and _OPENER_ASK.match(text, opener.end()):
        return True
    starts = [0, *(match.end() for match in _CLAUSE_START.finditer(text))]
    return any(_CLAUSE_ASK.match(text, start) for start in starts)


# A reminder, a saved fact or a setting is done once it is done. "How do I
# remember vocabulary?" and "best to-do list app?" are questions, not commands.
_ADMIN_REQUEST = re.compile(
    r"\b(?:remind me|(?:set|make|create)(?: me)? (?:a |an )?(?:new )?(?:reminder|alarm|timer|to[- ]?do)|"
    r"remember (?:that|this|my|me)\b|"
    r"don'?t forget|(?:add|put)\b.{0,40}\bto my (?:to-?do|list|schedule|reminders)|"
    r"my settings|my preferences|turn (?:on|off)|switch (?:on|off)|call me)",
    re.IGNORECASE,
)
# Reading the To-do list back is admin too (2026-10-25: "ok last thing, what's on my to do
# list right now?" got what-ifs on a falling ball). Only by its own names: "what's in my
# list after this loop runs?", "what is my schedule c deduction?", "do i have due process
# rights?" and "What's the best to-do list app?" ask something else.
_TODO_LIST = (
    r"to[- ]?do(?:s| list)?|reminders?(?!\s+(?:app|settings))|"
    r"schedule (?:for )?(?:today|tonight|tomorrow|this week)"
)
_READS_OWN_LIST = re.compile(
    rf"\b(?:what|anything)(?:'?s|\s+(?:is|are|else|still|left|there))*\s+(?:on|in) my "
    rf"(?:{_TODO_LIST})\b|\b(?:show|list|read|check)(?: me)? my (?:{_TODO_LIST})\b|"
    rf"\bwhat(?:'?s| is| are) my (?:{_TODO_LIST})\b|"
    r"\bdo i have (?:any )?(?:to-?dos?|reminders?)\b|"
    r"\b(?:what|which|any) (?:reminders|to-?dos)\b(?!\s+(?:app|settings))",
    re.IGNORECASE,
)


def general_question(question: str, answer: str) -> bool:
    """A message with a full answer, outside the subjects, that may ask something.

    A draft the user asked for, a reminder, a read of the To-do list or a setting, small
    talk the readers know, a short reply and a line the light gate reads no ask in
    (``_may_ask``) make no call. The chip model then says whether the message asks anything
    (``RelatedQuestions.asks``) and writes none when it does not. Read only from a "?" or a
    question word at the start, texted questions ("hows the suns doing this season",
    "visiting asu campus saturday, wheres a cheap good taco spot near there") got none: 64
    of one student's 90 everyday turns (leo, live test, 2026-12-03). With the gate and the
    field, 2 of 60 news, update and correction turns got chips and 29 of 40 questions did
    (the real chip model, 2026-12-03).
    """
    cleaned = collapse_ws(question)
    if len(cleaned.split()) < _GENERAL_MIN_QUESTION_WORDS or not _may_ask(cleaned):
        return False
    if is_lightweight_chat_turn(cleaned) or is_personal_disclosure_turn(cleaned):
        return False
    if writing_request_kind(cleaned) is not None or _ADMIN_REQUEST.search(cleaned):
        return False
    if _reads_own_list(cleaned):
        return False
    return len(answer_excerpt(answer)) >= _GENERAL_MIN_ANSWER_CHARS


def _reads_own_list(text: str) -> bool:
    """A read of the To-do list, typed with the phone's curly apostrophe too."""
    return _READS_OWN_LIST.search(straighten_apostrophes(collapse_ws(text))) is not None


# A card the user answers with a tap is the reply's next step: a clarify card's
# picks, or the button that opens To-do. Follow-up questions under it would compete.
_AWAITS_A_TAP = frozenset({CLARIFY_FENCE, "todo_link"})
# A quiz question handed over ("quiz me", a practice problem) waits for their answer too: a
# chip under one gave the answer away ("Is Cl2 really limiting here?", QA chat, 2026-12-09).
# A lesson, under its title in any language, ends on its practice card after a whole lesson
# and keeps its follow-up questions (review of #2985).
_QUIZ = "quiz"


def _awaits_an_answer(answer: str) -> bool:
    """The reply waits for a tap or an answer: a clarify card, the To-do button, or a quiz
    question outside a lesson."""
    langs = {fence.lang for fence in iter_fences(answer)}
    if langs & _AWAITS_A_TAP:
        return True
    return _QUIZ in langs and not has_lesson_title(answer)


def follow_up_topic(
    question: str,
    answer: str,
    prior: Sequence[Any] | None,
    *,
    allow_general: bool,
    shown: Sequence[str] | None = (),
    followed: Followed | None = None,
) -> tuple[str, str | None] | None:
    """("subject", problem) or ("general", None); None makes no call.

    ``shown`` is what the chat offered under its last replies (None while not known): a
    line on a topic of its own continues a problem only when its reply still works it,
    and a tapped follow-up always does (``thread_problem``). A reply that ends on a card waiting for a tap has its follow-up already: a clarify
    card's questions, the button that opens To-do, a quiz question handed over (not a
    lesson's practice card). Suggestions under it only repeated them ("What is your
    budget?"), or gave a quiz's answer away. A line that reads the To-do list back gets none.
    """
    if _awaits_an_answer(answer):
        return None
    if _reads_own_list(question):
        # Nothing to dig into, and no follow-up of the problem before it.
        return None
    problem = thread_problem(question, prior, answer, shown, followed)
    if problem is not None and (_has_quantity(problem) or not _asks(problem)):
        return "subject", problem
    if problem is not None and problem == question:
        # A subject question with nothing to change ("Who was Charles?", "Why kelvin?")
        # gets the topic's next questions, not "What if the temperature doubles?"; a line
        # after it ("do you have a picture of him?") is judged as any question is.
        return "general", None
    if allow_general and general_question(question, answer):
        return "general", None
    return None


def _has_quantity(problem: str) -> bool:
    """A number to change, or maths to vary: what a what-if is made of."""
    return _NUMBER.search(problem) is not None or subject_for_related(problem) == "math"


def _asks(question: str) -> bool:
    cleaned = collapse_ws(question)
    if not (cleaned.endswith("?") or _ASKS_TO_KNOW.match(cleaned)):
        return False
    return not (is_lightweight_chat_turn(cleaned) or is_personal_disclosure_turn(cleaned))
