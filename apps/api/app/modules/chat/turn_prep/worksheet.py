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
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.modules.chat.turn_prep.clauses import (
    Cut,
    hands_over_text,
    is_request,
    leans_on_before,
    points_back,
    request_body,
)
from app.modules.chat.worked.worked_solution import MAX_PARTS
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

_SENTENCES = re.compile(r"(?<=[.?!])\s+|\n+")
_DIGIT = re.compile(r"\d")
# "9th grade" states no quantity.
_ORDINAL = re.compile(r"\b[0-9]{1,3}(?:st|nd|rd|th)\b", re.IGNORECASE)
_MEASURED = re.compile(r"[0-9] ?(?:[^\W\d_]{1,3}\b|[°%\u03a9\u2126])")
# Words that open how to answer, after the items an order names.
_HOW = (
    r"(?:over|in|on|for|to|as|at|from|within|giving|using|by|with|without|where|when|if|assuming|"
    r"correct|and|that|which)"
)
# What an order names its items by: "the following equations", "each of these", "each sequence".
_ITEMS = re.compile(
    r"\b(?:(?:each|all|every one)(?: of)? )?(?:the following|these|those|each|all)\b"
    rf"(?: (?!{_HOW}\b|\w+ly\b)[\w-]+){{0,3}}",
    re.IGNORECASE,
)
_SAYS_HOW = re.compile(rf"\b{_HOW}\b", re.IGNORECASE)
# "How long does it take to land?" after a ball is dropped; alone, its "it" names nothing.
_HOW_LONG_IT = re.compile(r"how (?:long|far) (?:does|will|would|is) it\b", re.IGNORECASE)
# So does one that names nothing else, further below: never "… take to learn piano?".
_ONLY_IT = re.compile(r"how (?:long|far) (?:does|will|would) it (?:take to )?\w+\?", re.IGNORECASE)
_ASKED_KINDLY = re.compile(r"(?:\s*(?:\?|\bfor (?:me|us)\b|\bplease\b))+$", re.IGNORECASE)
# "In what year?", "Why?", "Write one about autumn.": nothing says of what.
_ONLY_ADDS = re.compile(
    r"(?:and )?(?:(?:in|on|at|by|for|with|from|to) (?:what|which|whom?)(?: \w+)?|why|how|when|where)"
    r"\W*\Z|\w+ (?:another )?one\b",
    re.IGNORECASE,
)
# "Which of the following is a noble gas", typed with no question mark.
_QUESTION_LINE = re.compile(r"^(?:which|what|who|whose|where|when|why)\b[^\n]*\Z", re.I | re.M)
_EXPRESSION = re.compile(
    r"[=<>^+*/\u221a\u2192]|\s-\s|\b(?:sin|cos|tan|log|ln|sqrt|exp)\b", re.IGNORECASE
)
# Something to work out, which a condition on the list bears on: never "What is a haiku?".
_CALCULATES = re.compile(r"[=<>^+*/\u221a\u2192]|\d")
_OPENS_ON_A_WORD = re.compile(r"[^\W\d_]{4,} ")
_OF_IT = re.compile(r"\bof (?:it|them|that|this)\s*[.?!]?\s*\Z", re.IGNORECASE)
_THE_THING = re.compile(r"\bthe (\w{3,})\b", re.IGNORECASE)
# "What is its momentum at twice the speed?": the facts above are not its own, and a solver
# given them would answer the first question again.
_CHANGES = re.compile(
    r"\b(?:twice|doubl\w*|half|halv\w*|tripl\w*|instead|chang\w*|increas\w*|decreas\w*|reduc\w*|"
    r"times (?:the|as|its)|if (?:it|the|its|this|that)\b)",
    re.IGNORECASE,
)
_FOR_WHAT = re.compile(r"(?P<order>\w+)(?P<how> for .*)", re.IGNORECASE)
# Items that are one problem together: "Solve these simultaneous equations:", "Calculate the
# mean of the following:"; never "the mean of each".
_TOGETHER = re.compile(
    r"\b(?:simultaneous\w*|systems?|pairs?|together)\b|^(?!.*\beach\b).*\b(?:mean|average|median|"
    r"mode|range|sum|total|product|variance|deviation|gcd|gcf|hcf|lcm|common|largest|smallest|"
    r"greatest|highest|lowest|least|order|sort|arrange)\b",
    re.IGNORECASE | re.MULTILINE,
)
_ANSWER_THEM = re.compile(
    r"(?:please )?(answer|solve|do|complete|work (?:out|through))\b", re.IGNORECASE
)
# "I have 2 questions", "Unit 4", "grade 9", "15 years old": a count or a name of the list, or
# the student's own, not a quantity of the problem.
_LIST_NUMBER = re.compile(
    r"\b[0-9]+ (?:\w+ )?(?:questions?|problems?|exercises?|things?|parts?|marks?|points?|(?:years? old))\b"
    r"|\b[0-9]{1,2}(?::[0-9]{2})? ?[ap]\.?m\b"
    r"|\b(?:grade|year|unit|chapter|page|section|lesson|exercise|class|level|age) [0-9]+\b",
    re.IGNORECASE,
)
# Said below the list and safe to leave out of its questions: "Thanks!", "Show your working
# please". Anything else there may be one more request, or change what the answers are.
_ASIDE = re.compile(
    r"(?:(?:please |and |kindly )*(?:show|explain) (?:(?:your|the|all|each|every|me) )*"
    r"(?:work\w*|steps?)|thanks?|thank you|thx|please|cheers)(?: (?:so much|a lot|for (?:the |your )?"
    r"help|in advance|please|thanks?|thank you))*[\s.!]*",
    re.IGNORECASE,
)
_WORKING = re.compile(r"\b(?:show|explain)\b[^.?!\n]*\b(?:work\w*|steps?)\b", re.IGNORECASE)
# Below the list, words that ask for more or change the answers; a deadline or a mood does not.
_ASKS_MORE = re.compile(
    r"[?\d=]|\b(?:also|and|plus|another|answers?|them|these|each|only|but|not|use|using|give|"
    r"round|write|express|assume|take|degrees|radians|decimals?|fractions?)\b",
    re.IGNORECASE,
)
# "I need to submit this tonight", "no rush": opens like a request and asks nothing.
_DEADLINE = re.compile(r"\b(?:submit|hand (?:it|this) in|due|deadline|rush|hurry)\b", re.IGNORECASE)
# A condition on every answer said before the questions: "Take g = 10 m/s².", "Work over the
# reals.", "Give answers in degrees.".
_CONDITION = re.compile(
    r"(?:please )?(?:(?:use|take|work|assume|let(?=.*(?:=|\bbe\b))|round|leave|express|ignore|neglect|treat|suppose|"
    r"answer)\b|(?:give|write|state)\b(?=.*\b(?:answers?|results?|solutions?|values?|them|each|all)\b))",
    re.IGNORECASE,
)
# An order the server can say over each question: "Solve:", "Find x in each", "Help me with
# my homework". Any other ("Tell me a joke.", "Remind me at 6 pm to practise:") is a request
# of its own, or asks for one answer about the whole list.
_ORDERS_EACH = re.compile(
    r"(?:solve|answer|do|complete|work (?:out|through)|calculate|compute|evaluate|find|determine|"
    r"simplify|factor|factori[sz]e|expand|differentiate|integrate|balance|convert|help)\b",
    re.IGNORECASE,
)
_CLAUSES = re.compile(r"\s*(?:[.;!]+(?=\s|$)|\n)\s*")
_WORDY = re.compile(r"[^\W\d_]{3,}")
# Euler's e in "e^x = 5" is a number.
_UNKNOWN = re.compile(r"(?<![^\W\d_])(?!e\s*\^)[a-z](?:_?\d+)?(?![^\W\d_])")
_EQUATION = re.compile(r"[=<>\u2264\u2265]")
# "using your answer from 1", "the result of part (a)": it needs that answer, not its facts.
_USES_AN_ANSWER = re.compile(
    r"\b(?:answers?|results?|values?)\b[^.?!\n]{0,20}\b(?:from|of|to|in)\b[^.?!\n]{0,12}"
    r"(?:(?<!\w)\((?:[a-z]{1,4}|\d{1,2})\)|above|previous)"
    r"|\b(?:answers?|results?) (?:above|before)\b|\bprevious (?:answers?|results?)\b"
    r"|\b(?:answers?|results?) (?:from|of|to|in) \d{1,2}(?=\s*(?:[,.;:)]|$))"
    r"|\b(?:part|question)s? \(?(?:\d|[a-h]\b)|\b(?:from|to) (?:q\d|\(\d{1,2}\))",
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
    # What was said before separate questions, when it is no order to answer them; beside a
    # list that stays whole, all that stands around it.
    context: str = ""


_WHOLE = Worksheet("", (), ())


def read_worksheet(text: str, *, chemistry_enabled: bool = True) -> Worksheet | None:
    """``text``'s labelled questions, or None when it holds no worksheet (the module docstring)."""
    if "```" in text or has_code_syntax(text):
        return None
    outline = question_outline(text)
    if outline is None or len(outline.items) > MAX_QUESTIONS:
        return None
    if _uses_the_list(outline.context) or _answer_choices(text, outline):
        return None
    beside = f"{outline.context}\n{outline.after}".strip()
    # "4. Switch to dark mode." under numbers to average is a request of its own.
    everything = "\n".join((beside, *(item.text for item in outline.items)))
    if not _is_aside(outline.after):
        # One more request is cut from the list as from any message; a fact, a passage or how
        # to answer belongs to questions no cut can name.
        more = _asks(outline.after) and not _CONDITION.match(outline.after)
        return None if more else replace(_WHOLE, context=everything)
    if _TOGETHER.search(outline.context):
        return replace(_WHOLE, context=everything)
    if _is_about_the_items(outline) or share_unknowns([item.text for item in outline.items]):
        return replace(_WHOLE, context=beside)
    alone = all(_has_own_facts(item) for item in outline.items)
    if not alone and _states_facts(outline.context):
        return _one_problem(outline, chemistry_enabled=chemistry_enabled)
    # Letters name one question's parts unless each stands on its own.
    if not alone and _lettered(outline) and not _each_stands_alone(outline):
        return None
    if not _opens_a_list(outline.context):
        return None
    return _separate(outline, chemistry_enabled=chemistry_enabled)


def _opens_a_list(context: str) -> bool:
    """What stands above separate questions is of a kind known to leave them separate: a title,
    a fact, a condition, or an order to answer them. A list under anything else is cut as any
    message is."""
    return all(
        _ORDERS_EACH.match(request_body(said))
        or _ASKS_FOR_ANSWERS.search(said)
        or (not _asks_for_working(said) and (_CONDITION.match(said) or not _asks(said)))
        for said in _SENTENCES.split(context)
        if said.strip()
    )


def _lettered(outline: QuestionOutline) -> bool:
    return all(len(item.label) == 1 and item.label.isalpha() for item in outline.items)


def _each_stands_alone(outline: QuestionOutline) -> bool:
    """Nothing is said before the first label but an order to answer, and no question points
    to anything outside itself ("(b) How many moles are in 34 g of it?")."""
    if outline.context and not _instruction(outline.context):
        return False
    return not any(points_back(item.text) for item in outline.items if not _has_own_facts(item))


def _one_problem(outline: QuestionOutline, *, chemistry_enabled: bool) -> Worksheet | None:
    """One problem's parts. Lettered ones are left whole: each subject already splits them.
    More than a worked answer letters are answered as questions of their own, each with the
    facts, or the last of them shared one letter (ten parts, 2026-12-25)."""
    questions = tuple(collapse_ws(item.text) for item in outline.items)
    labels = tuple(item.label for item in outline.items)
    if not _all_ask(questions, chemistry_enabled=chemistry_enabled):
        return None
    setup = collapse_ws(outline.context)
    if len(questions) > MAX_PARTS:
        return Worksheet("", tuple(f"{setup} {question}" for question in questions), labels)
    return None if _lettered(outline) else Worksheet(setup, questions, labels)


def _separate(outline: QuestionOutline, *, chemistry_enabled: bool) -> Worksheet | None:
    instruction = _instruction(outline.context)
    ordered = 0
    if "(" in instruction:
        return None  # "Solve (real roots only):" restricts answers in a way no item would carry
    conditions = "" if instruction else _conditions(outline.context)
    questions: list[str] = []
    labels: list[str] = []
    facts = ""
    for before, item in zip((None, *outline.items), outline.items, strict=False):
        words = item.text
        if instruction and _asks(words) and _CALCULATES.search(words):
            words = _under(instruction, words)
        elif instruction and not _asks(words):
            if not (_DIGIT.search(words) or _EXPRESSION.search(words)):
                # "Explain the difference between: 1. mitosis 2. meiosis": words an order is
                # said over may be one thing together.
                return None
            words = _ordered(instruction, words)
            ordered += 1
        if not _leans(item, before, facts):
            # A question that states nothing apart from what it asks is itself the facts of the
            # next; one that only uses an answer leaves them as they were.
            if not _USES_AN_ANSWER.search(item.text):
                facts = _facts(item) or collapse_ws(words)
        elif facts and not _USES_AN_ANSWER.search(words) and not _CHANGES.search(words):
            words = f"{facts} {words}"
            facts = f"{facts} {_facts(item)}".strip()
        questions.append(f"{conditions} {words}".strip())
        labels.append(item.label)
    if len(questions) < 2 or not _all_ask(questions, chemistry_enabled=chemistry_enabled):
        return None
    # Said once in the order, "in French" still holds for questions that ask by themselves.
    said = ordered == len(outline.items) or not _SAYS_HOW.search(outline.context)
    context = "" if instruction and said else collapse_ws(outline.context)
    if _asks_for_working(outline.after):
        context = f"{context} {collapse_ws(outline.after)}".strip()
    return Worksheet("", tuple(questions), tuple(labels), context)


def _ordered(instruction: str, words: str) -> str:
    """``words`` where the order names its items: "Answer these:" is said over a sum, but
    "2x + 1 = 7" is solved and "Integrate 2x" is an order already."""
    if instruction == "Work out {}":
        if _OPENS_ON_A_WORD.match(words):
            return words
        if "=" in words and _UNKNOWN.search(words):
            return f"Solve {words}"
    return instruction.replace("{}", words)


def _under(instruction: str, words: str) -> str:
    """An order said over an item that is one itself keeps its condition: "Solve {} over the
    reals" and "Solve x^2+1=0" is "Solve x^2+1=0 over the reals"."""
    how = instruction.partition("{}")[2].strip()
    if not how or how.lower() in words.lower():
        return words
    if how.lower().startswith("for ") and not _EXPRESSION.search(how):
        return words  # "… for homework"
    return f"{words.rstrip(' .?')} {how}{'?' if words.rstrip().endswith('?') else ''}"


def _asks_for_working(text: str) -> bool:
    """ "Explain every step.", "Show your working please"."""
    return _WORKING.search(text) is not None


def _uses_the_list(context: str) -> bool:
    """What is said before the first label asks for something else of the list than its
    answers: text to translate, something to build of it, a question about it."""
    if hands_over_text(context) or _MAKES.search(context):
        return True
    asks = "?" in context or _QUESTION_LINE.search(context) is not None
    return asks and not (_states_facts(context) or _ASKS_FOR_ANSWERS.search(context))


def _instruction(context: str) -> str:
    """The order before the first label, "{}" where each item goes: "Solve the following
    equations over the reals:" is "Solve {} over the reals", "Find x in each of these:" is
    "Find x in {}". "" for a title or an intro, and when a sentence stands above the order
    ("Work over the reals.")."""
    *above, line = [collapse_ws(line) for line in context.splitlines()] or [""]
    if any(before.endswith((".", ";", ",")) for before in above):
        return ""
    body = request_body(line).rstrip(" .:").replace("{", "").replace("}", "")
    if "?" in body and _ASKS_FOR_ANSWERS.search(body) is None:
        return ""
    answers = _ANSWER_THEM.match(body)
    if not body or len(_SENTENCES.split(body)) > 1 or not (answers or is_request(body, Cut.START)):
        return ""
    if answers and answers.group(1).lower() in ("answer", "do"):
        # "Can you do these for me?": a bare "5 + 7" is worked out.
        body = f"Work out{body[answers.end() :]}"
    body = _ASKED_KINDLY.sub("", body)
    if (items := _ITEMS.search(body)) is not None:
        return f"{body[: items.start()]}{{}}{body[items.end() :]}"
    if (named := _FOR_WHAT.fullmatch(body)) is not None:
        return f"{named['order']} {{}}{named['how']}"
    return f"{body} {{}}" if " " not in body or body == "Work out" else f"{body}: {{}}"


def _is_aside(after: str) -> bool:
    """What stands below the list asks nothing more and changes no answer."""
    if not after or _ASIDE.fullmatch(after):
        return True
    # "No rush; use degrees." holds an instruction beside the deadline.
    return all(
        _ASIDE.fullmatch(said) or (_DEADLINE.search(said) and not _ASKS_MORE.search(said))
        for said in _CLAUSES.split(after.strip(" .;!\n"))
    )


def share_unknowns(equations: Sequence[str]) -> bool:
    """Equations of one system: "x + y = 3" and "x - y = 1", or "x + y = 10" and "x = 3"."""
    if any("=" not in equation or _WORDY.search(equation) for equation in equations):
        return False
    unknowns = [set(_UNKNOWN.findall(equation.lower())) for equation in equations]
    return len(set().union(*unknowns)) >= 2 and all(
        any(mine & other for at, other in enumerate(unknowns) if at != index)
        for index, mine in enumerate(unknowns)
    )


def _is_about_the_items(outline: QuestionOutline) -> bool:
    """The order asks something of items that are orders themselves: "Explain what each of
    these commands does: (a) Switch to dark mode." asks for no dark mode."""
    if not _instruction(outline.context) or _ANSWER_THEM.match(request_body(outline.context)):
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


# The words school exercises open on, beside those the readers of requests know.
_SCHOOL_ORDER = re.compile(
    r"(?:state|name|list|define|describe|explain|differentiate|integrate|expand|factor|factori[sz]e|"
    r"simplify|balance|convert|prove|show|sketch|draw|plot|graph|label|compare|contrast|discuss|"
    r"outline|identify|classify|complete|translate|give|write|evaluate|compute|estimate|round|"
    r"derive|verify|express|arrange|distinguish|suggest|justify|summari[sz]e)\b",
    re.IGNORECASE,
)


def _all_ask(questions: Sequence[str], *, chemistry_enabled: bool) -> bool:
    """Every item asks; or half of them do in so many words, or as a subject's exercise, and
    the rest open on an order of their own ("Differentiate x^3", "State Newton's first law").
    A recipe's "Add the flour" is a request, and asks nothing."""
    if all(_asks(question) for question in questions):
        return True
    # Below an item's first line may stand what is asked of the whole list ("Are these right?").
    first_lines = [question.splitlines()[0] for question in questions]
    asking = [
        "?" in line
        or ASK_VERBS.search(line) is not None
        or detect_subject(line, chemistry_enabled=chemistry_enabled) is not None
        for line in first_lines
    ]
    return sum(asking) * 2 >= len(questions) and all(
        # "2. Paris" and "2. I got 54 for this" are answers.
        asks or _SCHOOL_ORDER.match(line) is not None
        for asks, line in zip(asking, first_lines, strict=True)
    )


def _states_facts(context: str) -> bool:
    """A quantity stated before the first label: a number with its unit ("a constant
    acceleration of 0.5 m/s2"), or one in a sentence that asks nothing ("A class has 30
    students."), never a title's ("Unit 4 review")."""
    return any(
        _MEASURED.search(sentence)
        or "=" in sentence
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


def _leans(item: OutlineItem, before: OutlineItem | None, facts: str) -> bool:
    """The question is about what the one before it states, or about ``facts``, those of the
    last question with its own."""
    first = _SENTENCES.split(item.text)[0]
    if before is not None and (
        _ONLY_IT.fullmatch(first) or (_has_own_facts(before) and _HOW_LONG_IT.match(first))
    ):
        return True
    # "Its speed is 3 m/s. Find its kinetic energy." adds a value to the ball before it.
    return leans_on_before(first) or (
        not _has_own_facts(item)
        and (_ONLY_ADDS.match(first) is not None or _is_about(first, facts))
    )


def _is_about(question: str, before: str) -> bool:
    """ "Find the kinetic energy of the ball." after "A ball of mass 2 kg …", "What is the
    integral of it?"; never "What is the capital of Peru?" after the capital of Chile."""
    if before and _OF_IT.search(question):
        return True
    return any(
        re.search(rf"\ban? (?:[\w.-]+ ){{0,3}}{re.escape(noun)}\b", before, re.IGNORECASE)
        for noun in _THE_THING.findall(question)
    )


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
