"""A message of labelled questions: are they separate, or one problem's parts?

``question_outline`` reads the labels; this reads what stands under them. Facts stated once,
before the first label, that the questions work on ("A 2 kg ball is dropped from 20 m. 1. Find
the time to land. 2. Find its speed.") make one problem in parts. Questions that each state
their own facts, or that need none, are separate requests; lettered ones only when each stands
on its own, since letters mostly name parts. One about the facts of the question before it
("2. What is its momentum?") carries them.

Labelled text that asks nothing stays whole: answer choices, a list to use, code, text to
translate. Every doubt keeps the message whole, as ``clauses`` does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.chat.turn_prep.clauses import (
    Cut,
    hands_over_text,
    is_request,
    leans_on_before,
    points_back,
    request_body,
)
from app.modules.turn_reading.coding import has_code_syntax
from app.modules.turn_reading.question_outline import (
    MAX_QUESTIONS,
    OutlineItem,
    QuestionOutline,
    question_outline,
)
from app.services.law_binding.ask import ASK_VERBS
from app.services.stem.question_parts import part_labels
from app.services.subjects.dispatch import detect_subject
from app.services.text.text_normalize import collapse_ws

# The most parts of one problem a worked answer letters, (a) to (h).
MAX_PARTS = 8

_SENTENCES = re.compile(r"(?<=[.?!])\s+|\n+")
_DIGIT = re.compile(r"\d")
_LETTER_LABEL = re.compile(r"[a-h]")
# "9th grade" states no quantity.
_ORDINAL = re.compile(r"\b[0-9]{1,3}(?:st|nd|rd|th)\b", re.IGNORECASE)
_MEASURED = re.compile(r"[0-9] ?(?:[^\W\d_]{1,3}\b|[°%\u03a9\u2126])")
# An order's items and how to answer them: "Solve | the following equations | over the
# reals:", "Calculate | these | in degrees:", "Solve | for x:".
_ORDER = re.compile(
    r"(?P<order>.*?)(?:\s*\b(?:(?:each|all|every one)(?: of)? )?(?:the following|these|each|all)\b"
    r"(?: (?!(?:over|in|on|for|to|as|at|from|within|giving|using|by|with|without|where|when|if"
    r"|assuming|correct|and)\b)[\w-]+){0,3})?"
    r"(?P<how> (?:over|in|on|for|to|as|at|from|within|giving|using|by|with|without|where|when|if"
    r"|assuming|correct|and)\b.*)?",
    re.IGNORECASE,
)
# Items that are one problem together: "Solve these simultaneous equations:".
_TOGETHER = re.compile(r"\b(?:simultaneous\w*|systems?|pairs?|together)\b", re.IGNORECASE)
_ANSWER_THEM = re.compile(
    r"(?:please )?(answer|solve|do|complete|work (?:out|through))\b", re.IGNORECASE
)
# "I have 2 questions", "Unit 4": a count or a name of the list, not a quantity.
_LIST_NUMBER = re.compile(
    r"\b[0-9]+ (?:\w+ )?(?:questions?|problems?|exercises?|things?|parts?)\b", re.IGNORECASE
)
# Said below the list and safe to leave out of its questions: "Thanks!", "Show your working
# please". Anything else there may be one more request, or change what the answers are.
_ASIDE = re.compile(
    r"(?:(?:please |and |kindly )*(?:show|explain) (?:(?:your|the|all|each|every|me) )*"
    r"(?:work\w*|steps?)|thanks?|thank you|thx|please|cheers)(?: (?:so much|a lot|for (?:the |your )?"
    r"help|in advance|please|thanks?|thank you))*[\s.!]*",
    re.IGNORECASE,
)
# A condition on every answer said before the questions: "Take g = 10 m/s².", "Work over the
# reals.", "Give answers in degrees.".
_CONDITION = re.compile(
    r"(?:please )?(?:use|take|work|assume|let|give|round|leave|express|write|ignore|neglect|treat|"
    r"suppose|answer|state)\b",
    re.IGNORECASE,
)
_EQUATION = re.compile(r"[=<>\u2264\u2265]")
# "using your answer from 1", "the result of part (a)": it needs that answer, not its facts.
_USES_AN_ANSWER = re.compile(
    r"\b(?:answers?|results?|values?)\b[^.?!\n]{0,20}\b(?:from|of|to|in)\b[^.?!\n]{0,12}"
    r"(?:\d|\([a-z]{1,4}\)|above|previous)|\b(?:part|question)s? \(?(?:\d|[a-h]\b)",
    re.IGNORECASE,
)
# An order to make something of the list, or to judge it: "Build me a page that does this:",
# "make me a study plan", "check my answers". "Problem set 3" and "review questions" are titles.
_MAKES = re.compile(
    r"(?:^|[,.;:!?]\s|\b(?:and|please|you|to|then|now)\s)(?:write|draft|compose|create|generate|"
    r"design|plan|translate|rewrite|summari[sz]e|suggest|recommend|build|implement|debug|"
    r"proofread|brainstorm|quiz|check|grade|correct|rank|compare|add|make)\b",
    re.IGNORECASE,
)
# "Can you help me with these?", "how do I solve these?": the question asks for the answers.
_ASKS_FOR_ANSWERS = re.compile(r"\b(?:help|answer|solve|do|work)\b[^?]*\?\s*$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Worksheet:
    # The facts every question works on, when they are one problem's parts; else "".
    setup: str
    # Each question's own words, its parts' included; none when the list cannot be answered
    # question by question ("Solve these simultaneous equations:"): the message stays whole.
    questions: tuple[str, ...]
    labels: tuple[str, ...]
    # What was said before separate questions, when it is no order to answer them.
    context: str = ""


_WHOLE = Worksheet("", (), ())


def read_worksheet(text: str) -> Worksheet | None:
    """``text``'s labelled questions, or None when it holds no worksheet (the module docstring)."""
    if "```" in text or has_code_syntax(text):
        return None
    outline = question_outline(text)
    if outline is None or len(outline.items) > MAX_QUESTIONS:
        return None
    if _uses_the_list(outline.context) or _answer_choices(text, outline):
        return None
    aside = not outline.after or _ASIDE.fullmatch(outline.after)
    if not aside or _TOGETHER.search(outline.context) or _is_about_the_items(outline):
        return _WHOLE
    alone = all(_has_own_facts(item) for item in outline.items)
    if not alone and _states_facts(outline.context):
        return _one_problem(outline)
    # Letters name one question's parts unless each stands on its own.
    if not alone and _lettered(outline) and not _each_stands_alone(outline):
        return None
    return _separate(outline)


def _lettered(outline: QuestionOutline) -> bool:
    return all(_LETTER_LABEL.fullmatch(item.label) for item in outline.items)


def _each_stands_alone(outline: QuestionOutline) -> bool:
    """Nothing is said before the first label but an order to answer, and no question points
    to anything outside itself ("(b) How many moles are in 34 g of it?")."""
    if outline.context and not _instruction(outline.context)[0]:
        return False
    return not any(points_back(item.text) for item in outline.items if not _has_own_facts(item))


def _one_problem(outline: QuestionOutline) -> Worksheet | None:
    """One problem's parts. Lettered ones are left whole: each subject already splits them.
    More than a worked answer letters are answered as questions of their own, each with the
    facts, or the last of them shared one letter (ten parts, 2026-12-25)."""
    questions = tuple(collapse_ws(item.text) for item in outline.items)
    labels = tuple(item.label for item in outline.items)
    if not _all_ask(questions):
        return None
    setup = collapse_ws(outline.context)
    if len(questions) > MAX_PARTS:
        return Worksheet("", tuple(f"{setup} {question}" for question in questions), labels)
    return None if _lettered(outline) else Worksheet(setup, questions, labels)


def _separate(outline: QuestionOutline) -> Worksheet | None:
    instruction, how = _instruction(outline.context)
    conditions = "" if instruction else _conditions(outline.context)
    questions: list[str] = []
    labels: list[str] = []
    facts = ""
    for item in outline.items:
        words = item.text
        if instruction and not _asks(words):
            words = f"{instruction} {words} {how}".strip()
        if not _leans(item):
            facts = _facts(item)
        elif facts and not _USES_AN_ANSWER.search(words):
            words = f"{facts} {words}"
        questions.append(f"{conditions} {words}".strip())
        labels.append(item.label)
    if len(questions) < 2 or not _all_ask(questions):
        return None
    context = "" if instruction and not how else collapse_ws(outline.context)
    return Worksheet("", tuple(questions), tuple(labels), context)


def _uses_the_list(context: str) -> bool:
    """What is said before the first label asks for something else of the list than its
    answers: text to translate, something to build of it, a question about it."""
    if hands_over_text(context) or _MAKES.search(context):
        return True
    return "?" in context and not (_states_facts(context) or _ASKS_FOR_ANSWERS.search(context))


def _instruction(context: str) -> tuple[str, str]:
    """What the line before the first label tells to do with every item, and how: "Solve the
    following equations over the reals:" is "Solve" and "over the reals". Both "" for a title
    or an intro, and when a sentence stands above the order ("Work over the reals.")."""
    *above, line = [collapse_ws(line) for line in context.splitlines()] or [""]
    if any(before.endswith((".", ";", ",")) for before in above):
        return "", ""
    body = request_body(line)
    if "?" in body and _ASKS_FOR_ANSWERS.search(body) is None:
        return "", ""
    if (
        not body
        or len(_SENTENCES.split(body)) > 1
        or not (is_request(body, Cut.START) or _ANSWER_THEM.match(body))
    ):
        return "", ""
    read = _ORDER.fullmatch(body.rstrip(" .:"))
    if read is None or _TOGETHER.search(body):
        return "", ""
    if (them := _ANSWER_THEM.match(body)) is None:
        return read["order"].strip(), (read["how"] or "").strip()
    # "Can you do these for me?" says nothing of how: a bare "5 + 7" is worked out.
    order = "Work out" if them.group(1).lower() in ("answer", "do") else them.group(1)
    return order, "" if "?" in body else (read["how"] or "").strip()


def _is_about_the_items(outline: QuestionOutline) -> bool:
    """The order asks something of items that are orders themselves: "Explain what each of
    these commands does: (a) Switch to dark mode." asks for no dark mode."""
    order, _how = _instruction(outline.context)
    if not order or _ANSWER_THEM.match(request_body(outline.context)):
        return False
    return any("?" not in item.text and _asks(item.text) for item in outline.items)


def _conditions(context: str) -> str:
    """What was said before the questions that each is answered under."""
    sentences = (collapse_ws(sentence) for sentence in _SENTENCES.split(context))
    return " ".join(
        sentence for sentence in sentences if _CONDITION.match(sentence) or _states_facts(sentence)
    )


def _asks(text: str) -> bool:
    return "?" in text or any(
        ASK_VERBS.search(sentence) or is_request(sentence, Cut.START)
        for sentence in _SENTENCES.split(text)
    )


def _all_ask(questions: list[str] | tuple[str, ...]) -> bool:
    """Every item asks; or half of them do in so many words, or as a subject's exercise, and
    the rest open on an order of their own ("Differentiate x^3", "State Newton's first law").
    A recipe's "Add the flour" is a request, and asks nothing."""
    if all(_asks(question) for question in questions):
        return True
    # Below an item's first line may stand what is asked of the whole list ("Are these right?").
    first_lines = [question.splitlines()[0] for question in questions]
    asking = sum(
        "?" in line or ASK_VERBS.search(line) is not None or detect_subject(line) is not None
        for line in first_lines
    )
    return asking * 2 >= len(questions)


def _states_facts(context: str) -> bool:
    """A quantity stated before the first label: a number with its unit ("a constant
    acceleration of 0.5 m/s2"), or one in a sentence that asks nothing ("A class has 30
    students."), never a title's ("Unit 4 review")."""
    return any(
        _MEASURED.search(sentence)
        or (
            _DIGIT.search(sentence)
            and sentence.rstrip().endswith((".", ",", ";"))
            and not is_request(sentence, Cut.START)
        )
        for sentence in _SENTENCES.split(_LIST_NUMBER.sub(" ", _ORDINAL.sub(" ", context)))
    )


def _has_own_facts(item: OutlineItem) -> bool:
    """The question states quantities of its own before it asks, or has parts, which do."""
    sentences = _SENTENCES.split(item.text)
    return bool(item.parts) or any(
        _DIGIT.search(sentence) and not _asks(sentence) for sentence in sentences[:-1]
    )


def _leans(item: OutlineItem) -> bool:
    """The question is about what the one before it states."""
    first = _SENTENCES.split(item.text)[0]
    return not _has_own_facts(item) and leans_on_before(first)


def _facts(item: OutlineItem) -> str:
    """The question's statements, before anything it asks."""
    stated: list[str] = []
    for sentence in _SENTENCES.split(item.text):
        if _asks(sentence):
            break
        stated.append(sentence)
    return collapse_ws(" ".join(stated))


def _answer_choices(text: str, outline: QuestionOutline) -> bool:
    """One question's answers to choose from ("… A) joule B) newton"): the part reader drops
    them (``question_parts.part_labels``), and none of them asks."""
    if not _lettered(outline) or any(
        _asks(item.text) or _EQUATION.search(item.text) for item in outline.items
    ):
        return False
    return "?" in outline.context or not part_labels(text)
