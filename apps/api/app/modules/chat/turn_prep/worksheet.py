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
from app.modules.turn_reading.question_kinds import VALUE_ORDERS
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
from app.services.worked_parts import MARKS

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
# "What is its momentum at twice the speed?": the facts above are not its own.
_SCALES = re.compile(
    r"\b(?:twice|doubl\w*|half(?!.li)|halv\w*|tripl\w*|instead|times (?:the|as|its))\b",
    re.IGNORECASE,
)
# "Its speed decreases.", "It comes to rest.": a statement that leaves the facts untrue.
# At rest from here, by itself or by something else: "it stops", "is stopped", "comes to rest",
# "is brought to a halt"; never the time or distance "it takes to come to rest".
_RESTS = r"(?:stops|stopped|(?<!to )(?!come\b)\b[a-z]+ to (?:rest|a (?:stop|halt|standstill)))"
_CHANGES = re.compile(
    rf"{_SCALES.pattern}|\b(?:chang\w*|increas\w*|decreas\w*|reduc\w*|slows|speeds up|"
    rf"rebounds|{_RESTS})\b",
    re.IGNORECASE,
)
# "How far has it travelled when it comes to rest?": the whole of the motion stated. Its
# speed or momentum then is another matter.
_TO_THE_END = re.compile(
    r"\b(?:how (?:far|long|high)|distance|time|displacement|height)\b.*"
    rf"\b(?:when|once|after) (?:it|(?:the|this) \w+) (?:(?:is|has|been) )*{_RESTS}\b",
    re.IGNORECASE,
)
# "It is brought to rest in 2 s. What is the force on it?": asked of the stop itself, which
# starts from the facts. Its momentum or energy then is another matter.
_STOPPED = re.compile(rf"\b{_RESTS}\b", re.IGNORECASE)
_OF_THE_STOP = re.compile(
    r"\b(?:how (?:far|long)|distance|time|force|(?:de|ac)celeration|work|impulse)\b", re.IGNORECASE
)
# "What is its speed if it falls from 45 m?", "… when it stops?": said inside the question.
_CLAUSE = re.compile(r"\b(if|when|once|after)\b[^.?!]*(?:\.\d[^.?!]*)*", re.IGNORECASE)
# "… if its mass is 2 kg?" adds a value; "… if 50% of it is removed?" gives none.
_VALUE = re.compile(r"=|\d(?![\d.]*\s?%)")
_NEGLECTS = re.compile(r"\b(?:neglect|ignor|negligib|disregard|no\b|without\b)", re.IGNORECASE)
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
_SOLVES = re.compile(r"\bsolve\b", re.IGNORECASE)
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
    # The questions read without the facts they stand under, by place. No solver is given one:
    # alone, "How fast is it after it falls 5 m?" is another problem, and has another answer.
    bare: frozenset[int] = frozenset()
    # Each question as it was written, without what it was given.
    own: tuple[str, ...] = ()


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


# "Neglect air resistance.", "Take g = 10 m/s².": how to work it, which leaves the facts true.
_THIS_ONE = r"(?:for|in) this (?:part|question)(?: only| alone)?"
_ASSUMES = re.compile(
    rf"(?:{_THIS_ONE},? )?"
    r"(?:please )?[(\[]?(?:neglect|ignore|disregard|g\s*=|(?:take|use|let|assume) (?:that )?(?:g\b|the acceleration "
    r"due to gravity)|assume (?:that )?(?:there is )?no\b)[^.?!]*(?:\.\d[^.?!]*)*[.!]?\s*\Z",
    re.IGNORECASE,
)
# "Take g = 1.6 m/s² for this part only.": it holds for no other question.
_ONLY_HERE = re.compile(rf"\b(?:{_THIS_ONE}|only|here)\b", re.IGNORECASE)
# The value given to g: "g = 10", "take g as 10", never the grams of "5 g = 0.005 kg".
_G_VALUE = re.compile(
    r"((?:(?<!\d)(?<!\d )\bg|\b[Dd]ue to gravity)\s*(?:=|\u2248|as|is|of|to be)\s*)(\d+(?:\.\d+)?)"
    r"(\s*(?:(?:m|cm|ft|km)\s*/\s*s(?:ec)?\s*(?:\^?\s*\{?2\}?|\u00b2)|m\s*s\s*(?:\^?\s*\{?-2\}?|\u207b\u00b2)|N\s*/\s*kg|"
    r"(?:met(?:er|re)s?|feet) per second (?:squared|per second)))?"
)
# A unit with its power: "4 m/s^2" is no second speed beside "20 m/s".
_QUANTITY = re.compile(r"(\d+(?:\.\d+)?)\s?([^\W\d_]+(?:/[^\W\d_]+)?(?:\^?-?\d)?)")


def assumes(text: str) -> bool:
    """``text`` opens by saying how to work the facts above it."""
    return any(_ASSUMES.match(said) for said in SENTENCES.split(text)[:1])


def _restates(said: str, facts: str) -> bool:
    """``said`` gives a quantity ``facts`` already gave: "8 m/s" where it was 4 m/s."""
    given, now = (
        _QUANTITY.findall(text.replace("²", "2").replace("³", "3").replace("^", ""))
        for text in (facts, said)
    )
    units = {unit for _, unit in given}
    return any(unit in units and (n, unit) not in given for n, unit in now)


# "x = 3", "when y = 4": a letter's value, no equation to solve ("2y - x = 3").
_SET = re.compile(
    r"(?:^|[,;:.(]\s*|\b[a-z]{2,}\s+)([a-z])\s*=\s*(-?\d+(?:\.\d+)?)\b", re.IGNORECASE
)


def _sets_again(said: str, facts: str) -> bool:
    given = dict(_SET.findall(facts))
    return any(given.get(letter, value) != value for letter, value in _SET.findall(said))


# Two letters that are a word, never a product ("ax").
_SMALL_WORDS = re.compile(r"\b(?:an|as|at|be|by|do|if|in|is|it|of|on|or|so|to|up|we)\b")


def letters(text: str) -> set[str]:
    """The unknowns written: "2x + 1" has x, "ax = 10" a and x; the article is none."""
    lowered = _SMALL_WORDS.sub(" ", re.sub(r"\ba (?=[a-z])", " ", text.lower()))
    return set("".join(re.findall(r"(?<![a-z])[a-z]{1,2}(?![a-z])", lowered)))


def has_own_equation(question: str, facts: str) -> bool:
    """The question is an equation to solve apart from ``facts``: "Solve 2x + 1 = 9." under
    "x = 3 and y = 4" is no system with them. One that uses a letter they give beside one of
    its own ("Solve ax = 10.") is about them, and so is a value ("… when y = 4") or a function
    of theirs ("Solve f(x) = 0.")."""
    if "=" not in _SET.sub(" ", question) or re.search(r"\b[a-z]\(", question, re.IGNORECASE):
        return False
    own, theirs = letters(question), letters(facts)
    given = {letter.lower() for letter, _ in _SET.findall(facts)}
    if not own & theirs:
        return bool(own)
    # "Is x + y = 7?" and "Show that …" check the facts.
    solves = _SOLVES.search(question) or ASK_VERBS.search(question)
    return solves is not None and own <= (theirs if len(own) == 1 else given)


def _changes(said: Sequence[str], facts: str) -> bool:
    """A statement leaves ``facts`` untrue: it says one changes, or gives one again."""
    return any(_CHANGES.search(words) or _restates(words, facts) for words in said)


def _asks_of_a_change(item: OutlineItem, facts: str) -> bool:
    """What the question states before it last asks changes ``facts``, or it asks of another
    case: at a multiple of a value, once the motion changed, or if something else were so. A
    value it only asks about ("after it falls 5 m") changes none."""
    sentences = _sentences(item)
    while len(sentences) > 1 and not _asks(sentences[-1]):
        sentences.pop()
    asked = " ".join(sentences)
    stated = _statements(sentences)
    if _OF_THE_STOP.search(sentences[-1]):
        stated = [words for words in stated if not _STOPPED.search(words)]
    if _SCALES.search(asked) or _changes(stated, facts):
        return True
    for clause in _CLAUSE.finditer(asked):
        words = clause.group()
        supposes = clause[1].lower() == "if" and not _NEGLECTS.search(words)
        ends = clause[1].lower() != "if" and _TO_THE_END.search(asked)
        if (
            (_CHANGES.search(words) and not ends)
            or _sets_again(words, facts)
            or (supposes and (_restates(words, facts) or not _VALUE.search(words)))
        ):
            return True
    return False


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
    bare: set[int] = set()
    changed = False
    # "2. What is its final velocity? [g = 10 m/s^2]": said last, it holds for all of them.
    last = _sentences(outline.items[-1])
    assumed = ""
    if len(last) > 1 and _ASSUMES.match(last[-1]) and not _ONLY_HERE.search(last[-1]):
        assumed = _assumed_value(outline.items[-1])
    for index, (item, question) in enumerate(zip(outline.items, questions, strict=True)):
        own = _assumed_value(item)
        facts = _with_g_of(_with_g_of(setup, assumed), item.text)
        # An answer no solver was sure of is no given of the part that uses it.
        unsure = bool(bare) and _USES_AN_ANSWER.search(item.text) is not None
        if changed or unsure or _asks_of_a_change(item, facts):
            bare.add(index)
            held.append(question)
        else:
            said_already = own or _G_VALUE.search(facts)
            held.append(" ".join(filter(None, (facts, "" if said_already else assumed, question))))
        if not _ONLY_HERE.search(own):
            assumed = own or assumed
        # From "A 10 N force then acts." on, the facts above are not all there is, and a solver
        # given them alone would be sure of an old answer.
        said = _statements(_sentences(item))
        changed = changed or _changes(said, setup) or _gives_a_quantity(said)
    working = collapse_ws(outline.after) if _asks_for_working(outline.after) else ""
    context = f"{_told_how(outline.context)} {working}".strip()
    return Worksheet(setup, tuple(held), labels, context, bare=frozenset(bare), own=questions)


# "Answer in Spanish:", "Do these on Mars, with no air:": an order on how to answer. It may
# also bear on the values, so it stays among the facts the solvers read.
_ORDERS_HOW = re.compile(
    r"\s*(?:(?:please|kindly)\s+)?(?:answer|reply|respond|write|show|give|keep|use|explain|solve|"
    r"work|do|don['\u2019]t|in)\b",
    re.IGNORECASE,
)


def _told_how(context: str) -> str:
    """The order above one problem's facts, which the server's own reply would not follow."""
    # "Answer in Spanish: A 2 kg ball …": the order ends at its colon.
    said = re.split(r"(?<=[.?!:])\s+|\n+", context.strip())
    # "In 5 s it goes 20 m." states a quantity; "in 2 sentences" does not.
    orders = (
        collapse_ws(words)
        for words in said
        if _ORDERS_HOW.match(words) and SAYS_HOW.search(words) and not _MEASURED.search(words)
    )
    return " ".join(orders) if len(said) > 1 else ""


def _separate(outline: QuestionOutline, *, chemistry_enabled: bool) -> Worksheet | None:
    instruction = instruction_of(outline.context)
    ordered = 0
    if "(" in instruction:
        return None  # "Solve (real roots only):" restricts answers in a way no item would carry
    conditions = "" if instruction else _conditions(outline.context)
    questions: list[str] = []
    labels: list[str] = []
    facts = ""
    bare: set[int] = set()
    own: list[str] = []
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
        own.append(words)
        if not _leans(item, before, facts):
            # A question that states nothing apart from what it asks is itself the facts of the
            # next; one that only uses an answer leaves them as they were.
            if not _USES_AN_ANSWER.search(item.text):
                facts = _facts(item) or collapse_ws(words)
        elif (
            not facts
            or _USES_AN_ANSWER.search(words)
            or _asks_of_a_change(item, _with_g_of(facts, item.text))
        ):
            if before is not None:  # "1. It takes a car 5 s …" leans on nothing above
                bare.add(len(questions))
            if _changes([_facts(item)], facts):
                facts = ""  # "Its speed doubles.": nor are they the next question's
        else:
            words = f"{_with_g_of(facts, item.text)} {words}"
            facts = f"{facts} {_facts(item)}".strip()
        # "What is its momentum? It comes to rest.": nor after this one.
        after = _statements(_sentences(item)[_asked_at(item) :])
        if _changes(after, facts) or _gives_a_quantity(after):
            facts = ""
        elif (
            facts
            and (assumed := _assumed_value(item)) not in facts
            and not _ONLY_HERE.search(assumed)
        ):
            facts = _with_g_of(facts, assumed)
            if not _G_VALUE.search(facts):
                facts = f"{facts} {assumed}"
        questions.append(f"{_with_g_of(conditions, item.text)} {words}".strip())
        labels.append(item.label)
    if len(questions) < 2 or not _all_ask(questions, chemistry_enabled=chemistry_enabled):
        return None
    # Said once in the order, "in French" still holds for questions that ask by themselves.
    said = ordered == len(outline.items) or not SAYS_HOW.search(outline.context)
    context = "" if instruction and said else collapse_ws(outline.context)
    if _asks_for_working(outline.after):
        context = f"{context} {collapse_ws(outline.after)}".strip()
    return Worksheet(
        "", tuple(questions), tuple(labels), context, bare=frozenset(bare), own=tuple(own)
    )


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
    rf"(?:{VALUE_ORDERS}|define|describe|explain|prove|show|sketch|draw|plot|graph|label|compare|"
    r"contrast|discuss|outline|classify|complete|translate|round|verify|arrange|distinguish|"
    r"suggest|justify|summari[sz]e)\b",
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


def _sentences(item: OutlineItem) -> list[str]:
    # "Its speed doubles; what is its momentum?" states as "Its speed doubles." does.
    return SENTENCES.split(re.sub(r";\s+", ". ", MARKS.sub("", item.text)))


def _asked_at(item: OutlineItem) -> int:
    """Where the question first asks, among its sentences."""
    sentences = _sentences(item)
    asked = (at for at, words in enumerate(sentences) if _asks(words) or _SCHOOL_ORDER.match(words))
    return next(asked, len(sentences))


def _facts(item: OutlineItem) -> str:
    """The question's statements, before anything it asks: none it says of itself alone."""
    said = _sentences(item)[: _asked_at(item)]
    return collapse_ws(
        " ".join(w for w in said if not (_ASSUMES.match(w) and _ONLY_HERE.search(w)))
    )


def _statements(sentences: Sequence[str]) -> list[str]:
    """The sentences that state something of the problem: none that asks, orders or assumes."""
    return [
        words
        for words in sentences
        if not (_asks(words) or _SCHOOL_ORDER.match(words) or _ASSUMES.match(words))
    ]


def _assumed_value(item: OutlineItem) -> str:
    """ "Take g = 1.6 m/s^2 throughout.": said in one question, it holds for those below."""
    said = (words for words in _sentences(item) if _ASSUMES.match(words) and _DIGIT.search(words))
    return collapse_ws(next(said, ""))


def _with_g_of(facts: str, said: str) -> str:
    """``facts`` with the value of g ``said`` gives in place of theirs: a question that takes
    g = 1.6 under "Take g = 10." is worked with its own alone."""
    own = _G_VALUE.search(said)
    if own is None:
        return facts
    # With its unit: 1.6 m/s² under "Take g = 32 ft/s²." is no 1.6 ft/s².
    return _G_VALUE.sub(lambda shared: f"{shared[1]}{own[2]}{own[3] or shared[3] or ''}", facts)


def _gives_a_quantity(said: Sequence[str]) -> bool:
    return any(_QUANTITY.search(_LIST_NUMBER.sub(" ", words)) for words in said)


def _answer_choices(text: str, outline: QuestionOutline) -> bool:
    """One question's answers to choose from ("… A) joule B) newton"): the part reader drops
    them (``question_parts.part_labels``), and none of them asks."""
    if not _lettered(outline) or any(
        _asks(item.text) or _EQUATION.search(item.text) for item in outline.items
    ):
        return False
    return "?" in outline.context or not part_labels(text)
