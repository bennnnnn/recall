"""A message of labelled questions: are they separate, or one problem's parts?

``question_outline`` reads the labels; this reads what stands under them. Facts stated once,
before the first label, that the questions work on ("A 2 kg ball is dropped from 20 m. 1. Find
the time to land. 2. Find its speed.") are carried by each, answered under its own label; up to
eight lettered ones stay one problem in parts. Questions that each state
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
from app.modules.chat.turn_prep.worksheet_order import (
    ANSWER_THEM,
    ASKS_FOR_ANSWERS,
    EXPRESSION,
    SAYS_HOW,
    SENTENCES,
    UNKNOWN,
    instruction_of,
    ordered_item,
    under_order,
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

_DIGIT = re.compile(r"\d")
# "9th grade" states no quantity.
_ORDINAL = re.compile(r"\b[0-9]{1,3}(?:st|nd|rd|th)\b", re.IGNORECASE)
_MEASURED = re.compile(r"[0-9] ?(?:[^\W\d_]{1,3}\b|[°%\u03a9\u2126])")
# "How long does it take to land?" after a ball is dropped; alone, its "it" names nothing.
_HOW_LONG_IT = re.compile(r"how (?:long|far) (?:does|will|would|is) it\b", re.IGNORECASE)
# So does one that names nothing else, further below: never "… take to learn piano?".
_ONLY_IT = re.compile(r"how (?:long|far) (?:does|will|would) it (?:take to )?\w+\?", re.IGNORECASE)
# "In what year?", "Why?", "Write one about autumn.": nothing says of what.
_ONLY_ADDS = re.compile(
    r"(?:and )?(?:(?:in|on|at|by|for|with|from|to) (?:what|which|whom?)(?: \w+)?|why|how|when|where)"
    r"\W*\Z|\w+ (?:another )?one\b",
    re.IGNORECASE,
)
# "Which of the following is a noble gas", typed with no question mark.
_QUESTION_LINE = re.compile(r"^(?:which|what|who|whose|where|when|why)\b[^\n]*\Z", re.I | re.M)
# Something to work out, which a condition on the list bears on: never "What is a haiku?".
_CALCULATES = re.compile(r"[=<>^+*/\u221a\u2192]|\d")
_OF_IT = re.compile(r"\bof (?:it|them|that|this)\s*[.?!]?\s*\Z", re.IGNORECASE)
_THE_THING = re.compile(r"\bthe (\w{3,})\b", re.IGNORECASE)
# "What is its momentum at twice the speed?": the facts above are not its own, and a solver
# given them would answer the first question again.
_CHANGES = re.compile(
    # "How far does it go before it stops?" asks of the motion stated, up to its end.
    r"\b(?!(?:before|until|till) (?:it|(?:the|this|that) \w+) (?:stops?|comes? to (?:rest|a stop))\b)"
    r"(?:twice|doubl\w*|half|halv\w*|tripl\w*|instead|chang\w*|increas\w*|decreas\w*|reduc\w*|"
    r"times (?:the|as|its)|"
    # A condition of its own ("when it stops", "if it slows down"), but for a time the facts
    # themselves reach: "after 3 s", "when it hits the ground".
    # A question's own "When does it land?" and "while stopping" set no condition.
    r"(?:when|if|once|after|before|until|till|while)\b(?!\s+(?:(?:do|does|did|will|is|was|would|can)\b|\w+ing\b|t\b|\d[\d.,]*\s*(?:s|secs?|seconds?|min\w*|h|hrs?|hours?|days?|weeks?|months?|years?)\b|(?:it|(?:the|this|that) \w+) "
    r"(?:lands?|hits?|reach\w*|strikes?|falls?|touch\w*)\b))|"
    # The state a change left: "What is its kinetic energy now?", "at that speed".
    r"now\b(?!\s+(?:find|calculate|work|solve|show|what|how))|new\b|at (?:that|this)\b(?! rate\b)|"
    r"then(?=\s*[.?!]*\s*\Z))",
    re.IGNORECASE,
)
# Items that are one problem together: "Solve these simultaneous equations:", "Calculate the
# mean of the following:"; never "the mean of each".
_TOGETHER = re.compile(
    r"\b(?:simultaneous\w*|systems?|pairs?|together)\b|^(?!.*\beach\b).*\b(?:mean|average|median|"
    r"mode|range|sum|total|product|variance|deviation|gcd|gcf|hcf|lcm|common|largest|smallest|"
    r"greatest|highest|lowest|least|order|sort|arrange)\b",
    re.IGNORECASE | re.MULTILINE,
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


@dataclass(frozen=True, slots=True)
class Worksheet:
    # The facts one problem's parts share, which a question opens with while they still hold
    # for it; else "".
    setup: str
    # Each question's own words, its parts' included; none when the list cannot be answered
    # question by question ("Solve these simultaneous equations:"): the message stays whole.
    questions: tuple[str, ...]
    labels: tuple[str, ...]
    # What was said before separate questions, when it is no order to answer them; beside a
    # list that stays whole, all that stands around it; beside one problem's parts, only how
    # to answer them.
    context: str = ""
    # The labels of the questions past the most one reply answers.
    left_over: tuple[str, ...] = ()


_WHOLE = Worksheet("", (), ())


def read_worksheet(text: str, *, chemistry_enabled: bool = True) -> Worksheet | None:
    """``text``'s labelled questions, or None when it holds no worksheet (the module docstring)."""
    if "```" in text or has_code_syntax(text):
        return None
    outline = question_outline(text)
    if outline is None:
        return None
    first = replace(outline, items=outline.items[:MAX_QUESTIONS])
    sheet = _read(text, first, chemistry_enabled=chemistry_enabled)
    rest = tuple(item.label for item in outline.items[MAX_QUESTIONS:])
    return replace(sheet, left_over=rest) if sheet is not None and rest else sheet


def _read(text: str, outline: QuestionOutline, *, chemistry_enabled: bool) -> Worksheet | None:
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
        or ASKS_FOR_ANSWERS.search(said)
        or (not _asks_for_working(said) and (_CONDITION.match(said) or not _asks(said)))
        for said in SENTENCES.split(context)
        if said.strip()
    )


def _lettered(outline: QuestionOutline) -> bool:
    return all(len(item.label) == 1 and item.label.isalpha() for item in outline.items)


def _each_stands_alone(outline: QuestionOutline) -> bool:
    """Nothing is said before the first label but an order to answer, and no question points
    to anything outside itself ("(b) How many moles are in 34 g of it?")."""
    if outline.context and not instruction_of(outline.context):
        return False
    return not any(points_back(item.text) for item in outline.items if not _has_own_facts(item))


_TIME = re.compile(
    r"\b(?:after|at|in|for)(?: the first)? \d[\d.]*\s?(?:s|sec\w*|min\w*|h|hours?)\b",
    re.IGNORECASE,
)
# "Neglect air resistance.", "Take g = 10 m/s².": how to work it, which leaves the facts true.
_ASSUMES = re.compile(
    r"(?:please )?(?:neglect|ignore|disregard|(?:take|use|let|assume) (?:that )?(?:g\b|the acceleration "
    r"due to gravity)|assume (?:that )?(?:there is )?no\b)[^.?!]*(?:\.\d[^.?!]*)*[.!]?\s*\Z",
    re.IGNORECASE,
)
# A unit with its power: "4 m/s^2" is no second speed beside "20 m/s".
_QUANTITY = re.compile(r"(\d+(?:\.\d+)?)\s?([^\W\d_]+(?:/[^\W\d_]+)?(?:\^?-?\d)?)")


def assumes(text: str) -> bool:
    """``text`` opens by saying how to work the facts above it."""
    return any(_ASSUMES.match(said) for said in SENTENCES.split(text)[:1])


# "At this rate, how long will 600 km take?" holds the facts to a new amount.
_AT_THIS_RATE = re.compile(r"\bat (?:this|that|the same) rate\b", re.IGNORECASE)


def _restates(said: str, facts: str) -> bool:
    """``said`` gives a quantity ``facts`` already gave: "8 m/s" where it was 4 m/s."""
    given, now = (
        _QUANTITY.findall(text.replace("²", "2").replace("³", "3").replace("^", ""))
        for text in (facts, said)
    )
    units = {unit for _, unit in given}
    return any(unit in units and (n, unit) not in given for n, unit in now)


def _alters(said: str, facts: str) -> bool:
    """A question's own statement leaves ``facts`` out of date: it changes one, gives one
    again, or says in words what happens then ("It comes to rest."), which no solver can
    weigh. A new quantity ("Its mass is 3 kg") only adds to them."""
    return bool(said) and (
        not _DIGIT.search(said) or _CHANGES.search(said) is not None or _restates(said, facts)
    )


def _one_problem(outline: QuestionOutline, *, chemistry_enabled: bool) -> Worksheet | None:
    """One problem's parts. Up to a worked answer's letters, lettered ones are left whole: each
    subject already splits them. Any others are answered as questions of their own, each with
    the facts and under the label it was written with: "1, 2, 3" came back as (a), (b), (c)
    (owner, 2026-12-25)."""
    questions = tuple(collapse_ws(item.text) for item in outline.items)
    if not _all_ask(questions, chemistry_enabled=chemistry_enabled):
        return None
    if _lettered(outline) and len(questions) <= MAX_PARTS:
        return None
    setup = collapse_ws(outline.context)
    labels = tuple(item.label for item in outline.items)
    if setup[-1:] not in ".?!":
        setup = f"{setup.rstrip(' :;,')}."
    held: list[str] = []
    changed = False
    for item, question in zip(outline.items, questions, strict=True):
        # "Take g = 10 m/s^2.": how to work it, and no fact that changes another.
        # What is said after the last thing it asks changes only the questions below.
        sentences = SENTENCES.split(item.text)
        while len(sentences) > 1 and not _asks(sentences[-1]):
            sentences.pop()
        told_too = [said for said in sentences if not _ASSUMES.match(said)]
        said = _facts(replace(item, text="\n".join(told_too)))
        old = (
            changed
            or _alters(said, setup)
            or (
                not _AT_THIS_RATE.search(question)
                and _restates(
                    # "What is its speed after 4 s?" asks of a moment within the 8 s, and changes none.
                    _TIME.sub("", " ".join(told_too)),
                    setup,
                )
            )
        )
        old = old or _CHANGES.search(" ".join(told_too)) is not None
        held.append(question if old else f"{setup} {question}")
        # "Its speed is now 8 m/s.", "A 10 N force then acts.": from there on the facts above
        # are not all there is, and a solver given them alone would be sure of an old answer.
        changed = changed or bool(said) or _goes_on_to_state(item)
    working = collapse_ws(outline.after) if _asks_for_working(outline.after) else ""
    return Worksheet(setup, tuple(held), labels, f"{_told_how(outline.context)} {working}".strip())


# "Answer in Spanish:", "Do these on Mars, with no air:": an order on how to answer. It may
# also bear on the values, so it stays among the facts the solvers read.
_ORDERS_HOW = re.compile(
    r"\s*(?:(?:please|kindly)\s+)?(?:answer|reply|respond|write|show|give|keep|use|explain|solve|"
    r"work|do|don['\u2019]t|in)\b",
    re.IGNORECASE,
)


def _told_how(context: str) -> str:
    """The order above one problem's facts, which the server's own reply would not follow."""
    first, *facts = SENTENCES.split(context.strip())
    ordered = _ORDERS_HOW.match(first) is not None and SAYS_HOW.search(first) is not None
    # "In 5 s it goes 20 m." states a quantity; "in 2 sentences" does not.
    return collapse_ws(first) if facts and ordered and not _MEASURED.search(first) else ""


def _separate(outline: QuestionOutline, *, chemistry_enabled: bool) -> Worksheet | None:
    instruction = instruction_of(outline.context)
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
            words = under_order(instruction, words)
        elif instruction and not _asks(words):
            if not (_DIGIT.search(words) or EXPRESSION.search(words)):
                # "Explain the difference between: 1. mitosis 2. meiosis": words an order is
                # said over may be one thing together.
                return None
            words = ordered_item(instruction, words)
            ordered += 1
        if not _leans(item, before, facts):
            # A question that states nothing apart from what it asks is itself the facts of the
            # next; one that only uses an answer leaves them as they were.
            if not _USES_AN_ANSWER.search(item.text):
                facts = _facts(item) or collapse_ws(words)
        elif _CHANGES.search(words) or _alters(_facts(item), facts):
            if _alters(_facts(item), facts):
                facts = ""  # "Its speed doubles.": nor are they the next question's
        elif facts and not _USES_AN_ANSWER.search(words):
            words = f"{facts} {words}"
            facts = f"{facts} {_facts(item)}".strip()
        if _goes_on_to_state(item):
            facts = ""
        questions.append(f"{conditions} {words}".strip())
        labels.append(item.label)
    if len(questions) < 2 or not _all_ask(questions, chemistry_enabled=chemistry_enabled):
        return None
    # Said once in the order, "in French" still holds for questions that ask by themselves.
    said = ordered == len(outline.items) or not SAYS_HOW.search(outline.context)
    context = "" if instruction and said else collapse_ws(outline.context)
    if _asks_for_working(outline.after):
        context = f"{context} {collapse_ws(outline.after)}".strip()
    return Worksheet("", tuple(questions), tuple(labels), context)


def _asks_for_working(text: str) -> bool:
    """ "Explain every step.", "Show your working please"."""
    return _WORKING.search(text) is not None


def _uses_the_list(context: str) -> bool:
    """What is said before the first label asks for something else of the list than its
    answers: text to translate, something to build of it, a question about it."""
    if hands_over_text(context) or _MAKES.search(context):
        return True
    asks = "?" in context or _QUESTION_LINE.search(context) is not None
    return asks and not (_states_facts(context) or ASKS_FOR_ANSWERS.search(context))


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
    unknowns = [set(UNKNOWN.findall(equation.lower())) for equation in equations]
    return len(set().union(*unknowns)) >= 2 and all(
        any(mine & other for at, other in enumerate(unknowns) if at != index)
        for index, mine in enumerate(unknowns)
    )


def _is_about_the_items(outline: QuestionOutline) -> bool:
    """The order asks something of items that are orders themselves: "Explain what each of
    these commands does: (a) Switch to dark mode." asks for no dark mode."""
    if not instruction_of(outline.context) or ANSWER_THEM.match(request_body(outline.context)):
        return False
    return any("?" not in item.text and _asks(item.text) for item in outline.items)


def _conditions(context: str) -> str:
    """What was said before the questions that each is answered under."""
    sentences = (collapse_ws(sentence) for sentence in SENTENCES.split(context))
    return " ".join(
        sentence for sentence in sentences if _CONDITION.match(sentence) or _states_facts(sentence)
    )


def _asks(text: str) -> bool:
    return "?" in text or any(
        ASK_VERBS.search(sentence) or is_request(sentence, Cut.START)
        for sentence in SENTENCES.split(text)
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
        for sentence in SENTENCES.split(_LIST_NUMBER.sub(" ", _ORDINAL.sub(" ", context)))
    )


def _has_own_facts(item: OutlineItem) -> bool:
    """The question states quantities of its own before it asks, or has parts, which do."""
    sentences = SENTENCES.split(item.text)
    return bool(item.parts) or any(
        _DIGIT.search(sentence) and not _asks(sentence) for sentence in sentences[:-1]
    )


def _leans(item: OutlineItem, before: OutlineItem | None, facts: str) -> bool:
    """The question is about what the one before it states, or about ``facts``, those of the
    last question with its own."""
    first = SENTENCES.split(item.text)[0]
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
    # "Its speed doubles; what is its momentum?" states as "Its speed doubles." does.
    for sentence in SENTENCES.split(re.sub(r";\s+", ". ", item.text)):
        if _asks(sentence):
            break
        stated.append(sentence)
    return collapse_ws(" ".join(stated))


def _goes_on_to_state(item: OutlineItem) -> bool:
    """ "What is its momentum? It comes to rest.": said after what the question asks, it
    changes the facts for the questions below, never for its own."""
    asked = False
    for sentence in SENTENCES.split(item.text):
        if _asks(sentence):
            asked = True
        elif (
            asked
            # "(2 marks)", "Thanks!", "Keep it brief.", "Take g = 10 m/s^2."
            and _WORDY.search(_LIST_NUMBER.sub("", sentence))
            and not any(
                said.match(sentence) for said in (_ASIDE, _CONDITION, _ORDERS_HOW, _ASSUMES)
            )
        ):
            return True
    return False


def _answer_choices(text: str, outline: QuestionOutline) -> bool:
    """One question's answers to choose from ("… A) joule B) newton"): the part reader drops
    them (``question_parts.part_labels``), and none of them asks."""
    if not _lettered(outline) or any(
        _asks(item.text) or _EQUATION.search(item.text) for item in outline.items
    ):
        return False
    return "?" in outline.context or not part_labels(text)
