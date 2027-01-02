"""Which turns get similar questions, and which of the model's candidates are kept.

``related_prompts`` asks the model and caches the result; this module holds the
rules on either side of that call, with no model and no Redis: whether a turn
continues a subject problem (``follow_up_thread``) or is a real general question
(``follow_up_topic``), and which candidates stand alone, are short enough to tap and are new
(``accepted_questions``). A similar question is a nearby problem or topic, so it need not
share a word with the question ("how to become smart": "Effective ways of reading").
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any, NamedTuple

from app.modules.chat.clarify_card import CLARIFY_FENCE
from app.modules.chat.follow_up_thread import Followed, subject_for_related, thread_problem
from app.modules.chat.follow_up_units import SYMBOLS
from app.modules.chat.related.latex import MATH_SPAN, chip_text
from app.modules.chat.related.repeats import WHAT_IF, repeats_earlier
from app.modules.turn_reading.lesson_flow import has_lesson_title
from app.modules.turn_reading.personal import is_personal_disclosure_turn
from app.modules.turn_reading.routing import is_lightweight_chat_turn
from app.modules.turn_reading.writing_kind import writing_request_kind
from app.services.latex_groups import group_end
from app.services.text.md_fence_scan import iter_fences, read_fence_marker
from app.services.text.text_normalize import collapse_ws, straighten_apostrophes

# Questions shown under a reply: up to three.
MAX_QUESTIONS = 3
_ANSWER_CHARS = 800
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# A word in any script: "Какой", "ዶሮ" and "pâte" count as words, not only ASCII.
# The marks written on a letter are part of its word, though a pattern takes none for a letter:
# without them "क्या" and "উত্তর" were cut into pieces too short to count.
_MARKS = "".join(c for c in map(chr, range(0x300, 0x10000)) if unicodedata.category(c)[0] == "M")
_WORD = re.compile(rf"[^\W\d_](?:[^\W\d_]|[{_MARKS}])+")
# A digit glued to a radical (`^5\sqrt{x}`) or to a variable (`x5`).
_GLUED_RADICAL = re.compile(r"\^\s*\d+\s*\\sqrt")
_GLUED_VARIABLE = re.compile(r"(?<![A-Za-z\\^_{])[A-Za-z]\d+")
_MIN_QUESTION_WORDS = 4
# A problem with its setup, or a topic in a natural line: the phone shows one line of it.
_MAX_QUESTION_CHARS = 160
_MAX_QUESTION_WORDS = 28
# A digit or a maths sign: "Solve x² = x + 1" is a whole question in one word.
# The phone's own signs (``promptMath.ts``): a line it would drop must not fill a row's place.
_MATHS_SIGN = re.compile(r"[²³⁴-⁹=+÷√∫^\u00d7\u2212]")
# "x²" is a symbol with its power, no word.
_POWERS = re.compile(r"[²³¹⁰-₟]")
# A general answer this short is a quick reply or a question back to the user.
_GENERAL_MIN_ANSWER_CHARS = 280
_GENERAL_MIN_QUESTION_WORDS = 3


def _folded_question(text: str) -> str:
    return collapse_ws(text).casefold().rstrip("?. ")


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


_LEAD_IN = re.compile(r"^[^.!?:;]{3,40}:\s+")


def _fits_question(visible: str) -> bool:
    """One line to tap: an exercise may hold a setup sentence before what it asks."""
    if len(visible) > _MAX_QUESTION_CHARS or len(visible.split()) > _MAX_QUESTION_WORDS:
        return False
    # "Solve for x: x² = 9" leads in with one colon, and the "!" of "6! / 4!" is a factorial.
    body = _LEAD_IN.sub("", visible.rstrip("?"), count=1)
    return (
        not re.search(r"(?<!\d)!\s+\S|[?:;]\s+\S", body) and len(re.findall(r"\.\s+\S", body)) <= 1
    )


def _says_enough(visible: str) -> bool:
    """Four words of two letters or more, two beside a digit ("Is 91 prime?"), one beside a
    maths sign ("Solve x² = 9"): the phone's rule (``suggestionToSend``), held by one fixture."""
    words = len(_WORD.findall(_POWERS.sub(" ", visible)))
    if _MATHS_SIGN.search(visible):
        return words >= 1
    return words >= (2 if re.search(r"\d", visible) else _MIN_QUESTION_WORDS)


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
    """A whole question or topic, with a variable and a number kept apart, or none. It need
    not end in "?": "Find the derivative of sin x" and "Effective ways of reading" do not."""
    cleaned = sentence_case(_typeset_symbols(collapse_ws(candidate).strip("\"'“”")))
    if not cleaned.endswith("?") and _QUESTION_OPENER.match(cleaned):
        # The model left off the mark ("why does everest grow taller"): the question is whole.
        cleaned = cleaned.rstrip(".") + "?"
    if ". " not in cleaned:
        cleaned = cleaned.rstrip(".")
    if not _symbols_stay_apart(cleaned):
        return None
    compared = MATH_SPAN.sub(lambda span: f"${_space_math_span(span.group(1))}$", cleaned)
    # Shown as plain text, its maths in characters (``related.latex``): a chip showed the
    # model's "45^\textdegree" and "20\ \text{m/s}"; one with no plain form is left out.
    shown = chip_text(compared)
    if shown is None:
        return None
    if not _says_enough(shown) or not _fits_question(shown):
        return None
    return _Prepared(compared, shown)


# A question about the answer just given is no similar one (owner, 2027-01-01). Only the
# opener says so: "Why is the sky blue?" is a topic of its own, so a why goes only under a
# problem, where it asks about the working.
_WHY = re.compile(r"^why\b", re.IGNORECASE)


def _keep_question(question: str, candidate: str, problem: str | None, practice: bool) -> bool:
    cleaned = collapse_ws(candidate)
    if WHAT_IF.match(cleaned) or (practice and _WHY.match(cleaned)):
        return False
    if "suggestion" in cleaned.casefold():
        return False
    return not any(
        _folded_question(cleaned) == _folded_question(asked) or _same_maths(cleaned, asked)
        for asked in (question, problem)
        if asked
    )


_WORDS = re.compile(r"[^\W\d_]{2,}|[\s$?.,]+")


def _same_maths(candidate: str, asked: str) -> bool:
    """The maths just asked under other words: "Solve x² = 4" after "x^2 = 4"."""
    one, other = (_WORDS.sub("", t.casefold().translate(SYMBOLS)) for t in (candidate, asked))
    if not re.search(r"[=+*/^√]", other):
        return False
    return one.endswith(other) and not re.search(r"[\d.]$", one[: -len(other)])


def accepted_questions(
    question: str,
    raw: list[str],
    problem: str | None = None,
    earlier: Sequence[str] = (),
    *,
    practice: bool = False,
) -> list[str]:
    """The candidates to show: whole, and new to the chat. ``earlier`` is what it already
    asked: the user's earlier lines and the questions shown before. ``practice``: the reply
    worked a problem, so they are problems too."""
    kept: list[_Prepared] = []
    for item in raw:
        prepared = _prepare_question(item)
        # Held to the user's words as written: their x^2, never the chip's x².
        if prepared is None or not _keep_question(question, prepared.compared, problem, practice):
            continue
        if _repeats(prepared, earlier, kept):
            continue
        kept.append(prepared)
        if len(kept) == MAX_QUESTIONS:
            break
    return [line.shown for line in kept]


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
# live test, 2026-12-03). A light gate: the answering model may omit the list.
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
    """Recognize a possible request by a "?", a line that opens like a question or an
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

    Keep questions embedded in conversational messages, and skip drafts, reminders,
    settings, small talk and brief replies even if the model appended questions.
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
    """("subject", problem) or ("general", None); None suppresses the questions.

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
