"""Plan a turn: the separate requests one message holds, before anything answers it.

"I need a new laptop, and I also want to find remote backend engineering jobs" is
two requests, each answered for itself. ``plan_turn`` cuts the message with the
text rules in ``clauses`` and labels each part with the classifier that already
owns that kind of request (settings, picture, photo, reminder, a STEM solve), so
the tool loop and the settings and picture paths each take their own part instead
of reading the whole line as one. Whether a part needs a search is the reply
model's call.

No model is asked. The plan is regex over the user's words: a one-part message
(nearly every turn) stops after the splitter, and a multi-part one runs each
part's classifiers once (cached, since several gates ask). Formatting the reply
is not this module's job: the prompt renders the plan (``prompt_constants.multi_part``).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache

from app.core.readings import reading
from app.modules.chat.turn_prep.clauses import (
    MAX_CLAUSES,
    Clause,
    Cut,
    RequestSplit,
    asks_of_own_plan,
    leans_on_before,
    leans_on_definite,
    points_back,
    request_body,
    request_clauses,
    topic_words,
    without_connector,
)
from app.modules.chat.turn_prep.problems import opens_problem, problem_clauses
from app.modules.chat.turn_prep.worksheet import (
    Worksheet,
    assumes,
    has_own_equation,
    letters,
    read_worksheet,
    share_unknowns,
)
from app.modules.images.gen_intent import extract_image_gen_prompt, stem_subject_claims
from app.modules.images.lookup_intent import extract_image_lookup_query
from app.modules.todos import asks_in_english
from app.modules.turn_reading.answer_form import orders_the_answer
from app.modules.turn_reading.plan import (
    HANDLED_KINDS,
    PartKind,
    TurnPart,
    TurnPlan,
    single_plan,
)
from app.modules.turn_reading.question_kinds import asks_in_words, names_beyond
from app.modules.turn_reading.solution_asks import asks_more_than_the_unknowns
from app.modules.web_search import asks_about_a_place
from app.services.stem.question_parts import labelled_equations
from app.services.subjects.dispatch import detect_subject
from app.services.subjects.registry import (
    adapter_named,
    checked_equations,
    equation_check_request,
    independent_calculation,
    number_line_request,
    subject_adapter,
)

# After a sentence or comma, two open questions need this many words of their own.
_MIN_OWN_TOPICS = 2
# Requests whose path decides them alone: what follows one is not a follow-up to it.
_OWNED_KINDS: frozenset[PartKind] = frozenset({"image", "photo", "reminder", "solve"})
_PLAN_CACHE = 256
# The requests a comma alone sets apart from a task beside them (``Cut.LIST``).
_LIST_KINDS: frozenset[PartKind] = frozenset({"reminder"})
# A calculation asked of the problem just stated: "find the total current", "work out
# how fast it lands". "Find me a book" is a request of its own.
_WORKS_ON_PROBLEM = re.compile(
    r"^(?:then\s+)?(?:find(?!\s+(?:me|us)\b)|calculate|compute|determine|work\s+out|"
    r"evaluate|estimate|how\s+(?:fast|far|long|high|deep|tall))\b",
    re.IGNORECASE,
)


def asks_a_reminder(text: str) -> bool:
    """The request asks for a reminder or an alarm (``part_kind``'s "reminder"); "remind me
    …" is the to-do reader's to tell apart: "remind me what the yellow fever thing was" asks
    to be told again (2026-11-06)."""
    return asks_in_english(request_body(text))


def part_kind(text: str, *, chemistry_enabled: bool = True) -> PartKind:
    """Which existing path owns this request, read with that path's own rules."""
    body = request_body(text)
    if extract_image_lookup_query(body):
        return "photo"
    stem = stem_subject_claims(body, chemistry_enabled=chemistry_enabled)
    if not stem and extract_image_gen_prompt(body):
        return "image"
    if asks_a_reminder(body):
        return "reminder"
    if stem or detect_subject(body, chemistry_enabled=chemistry_enabled) is not None:
        return "solve"
    return "ask"


def _continues_solve(
    clause: Clause, kind: PartKind, last: Clause, last_kind: PartKind, *, chemistry_enabled: bool
) -> bool:
    """A question relying on the procedure before it is part of the same solve.
    Physics reads a request for the quantity from its givens. A chemistry procedure
    ("Add water to the stock") may look like a request but only becomes a calculation
    when followed by its target ("Find the final concentration")."""
    body = request_body(clause.text)
    if last_kind != "solve" or kind != "ask" or any(ch.isdigit() for ch in body):
        return False
    setup = request_body(last.text)
    subject = detect_subject(setup, chemistry_enabled=chemistry_enabled)
    if subject == "physics":
        return _WORKS_ON_PROBLEM.match(body) is not None
    if subject == "chemistry":
        chemistry = subject_adapter(subject)
        return (
            chemistry.asks_of(setup, body)
            and not chemistry.reads(setup)
            and chemistry.reads(f"{setup}. {body}")
        )
    return False


# A letter standing alone: an unknown ("2x", "x squared"), not a word's.
_LONE_LETTER = re.compile(r"(?<![A-Za-z'\u2019])[A-Za-z](?![A-Za-z'\u2019])")
# An expression of a letter with no "=" ("the roots of x^2 - 5x + 6"): a power of it or a
# number before it.
_EXPRESSION = re.compile(r"(?<![A-Za-z])[A-Za-z]\s*(?:\^|²|³)|\d\s*[A-Za-z](?![A-Za-z])")


# The article and the pronoun, which are words.
_WORD_LETTERS = frozenset({"a", "A", "I"})
# One of them written as a term: after a number or an operator, or before one ("2a + 3").
_AS_A_TERM = {
    letter: re.compile(
        rf"(?:[\d^+\-*/=(]\s*{letter}(?![A-Za-z]))|(?:(?<![A-Za-z]){letter}\s*[\^+\-*/=)])"
    )
    for letter in _WORD_LETTERS
}
_RELATION = re.compile(r"[=<>≤≥]")


def _asks_of_its_unknowns(body: str, last: str, joined: str) -> bool:
    """A question that asks more of the solution of the equation before it than its values
    is about that equation: "Solve 2x+1=7. What is x squared?" and "Solve x^2-5x+6=0. Which
    root is larger?" are one problem each, which the solve's card does not answer. Cut apart, the
    solve's x = 3 was the checked card and the asked 9 sat below it unchecked (live,
    2026-12-03)."""
    if not (_RELATION.search(last) or _EXPRESSION.search(last)) or _RELATION.search(body):
        return False
    # "a" and "I" are words, unless the equation writes one as a term ("2a + 3 = 9").
    unknowns = {
        letter
        for letter in _LONE_LETTER.findall(last)
        if letter not in _WORD_LETTERS or _AS_A_TERM[letter].search(last)
    }
    return bool(unknowns) and asks_more_than_the_unknowns(f"{last}{joined}{body}", unknowns)


def _other_subjects(
    clause: Clause, kind: PartKind, last: Clause, last_kind: PartKind, *, chemistry_enabled: bool
) -> bool:
    """Two solves the subject order gives different subjects are two requests: "solve x³ - 6x²
    + 11x - 6 = 0 and graph it, draw the structure of aspirin" is maths, then chemistry."""
    if kind != "solve" or last_kind != "solve":
        return False
    subjects = {
        detect_subject(request_body(text), chemistry_enabled=chemistry_enabled)
        for text in (last.text, clause.text)
    }
    return None not in subjects and len(subjects) == 2


def _keeps_cut(
    clause: Clause, kind: PartKind, last: Clause, last_kind: PartKind, *, chemistry_enabled: bool
) -> bool:
    """A strong cut stands. A weaker one never splits one subject ("the weather in Paris
        and the best museum in Paris"), nor a physics problem from what it asks. It
        stands for a request another path owns, or an open question after one ("switch to
        dark mode and tell me a joke"). Two open questions need a sentence or comma between
        them and a later one that stands on its own words: "what should I pack" and "who
        scored the goals" lean on the question before, and so does a question about the asker's own
    thing after what they want ("… What will my monthly payment be?"). An order about the answer ("Give your
        answer in m/s") asks nothing: it is the question's before it (``answer_form``)."""
    if orders_the_answer(request_body(clause.text)):
        return False
    # "Solve 2x+1=7. Also, what is x squared?": a question of the equation's solution is
    # that problem's, whatever cut stands before it (review of #2816).
    if (
        last_kind == "solve"
        and kind == "ask"
        and _asks_of_its_unknowns(request_body(clause.text), last.text, ". ")
    ):
        return False
    if clause.cut == Cut.STRONG:
        return True
    if _other_subjects(clause, kind, last, last_kind, chemistry_enabled=chemistry_enabled):
        return True
    # Two self-contained calculations can share numbers, even every
    # number, without using one another's answers.
    if (
        kind == last_kind == "solve"
        and independent_calculation(last.text)
        and independent_calculation(clause.text)
    ):
        return True
    if clause.topics & last.topics or _continues_solve(
        clause, kind, last, last_kind, chemistry_enabled=chemistry_enabled
    ):
        return False
    if clause.cut == Cut.LIST:
        # A comma between tasks most often refines the one before ("Draw me a cat, add a
        # hat") or lists what a reminder is for ("Remind me at 8 am to take out the trash,
        # check the mail"): it stands only before a reminder or a setting.
        return kind in _LIST_KINDS
    if kind != last_kind and (kind != "ask" or last_kind in _OWNED_KINDS):
        return True
    if clause.cut == Cut.AND:
        return False
    return (
        len(clause.topics) >= _MIN_OWN_TOPICS
        and not leans_on_definite(clause.text)
        and not asks_of_own_plan(clause.text, last.text)
    )


@reading(declined=lambda text, **_: single_plan(text))
@lru_cache(maxsize=_PLAN_CACHE)
def plan_turn(text: str, *, chemistry_enabled: bool = True) -> TurnPlan:
    """The separate requests in ``text``, in order; one part when it asks one thing."""
    # Substituting the solution back is part of the same equation lesson.
    if equation_check_request(text) or number_line_request(text):
        return single_plan(text)
    if checks := checked_equations(text, limit=MAX_CLAUSES):
        if len(checks) == 1:
            return single_plan(text)
        return TurnPlan(tuple(TurnPart(question, "solve", label) for label, question in checks))
    sheet = read_worksheet(text, chemistry_enabled=chemistry_enabled)
    whole = sheet is not None and not sheet.questions
    if whole and sheet is not None and not _asks_beside(sheet.context):
        return single_plan(text)
    equations = labelled_equations(text, plain_only=True)
    if equations and share_unknowns(equations):
        return single_plan(text)
    if equations:
        return TurnPlan(tuple(TurnPart(f"Solve {part}", "solve") for part in equations))
    if sheet is not None and not whole:
        listed = _plan_worksheet(sheet, chemistry_enabled=chemistry_enabled)
        if listed is not None:
            return listed
    problems = problem_clauses(text)
    if problems is not None:
        planned = _plan_problems(problems, chemistry_enabled=chemistry_enabled)
        if planned is not None:
            return planned
    split = request_clauses(text)
    if len(split.clauses) < 2:
        return _asked_in_sentences(split, chemistry_enabled=chemistry_enabled) or single_plan(text)
    problem = _Problem.of(split.context, split.clauses, chemistry_enabled=chemistry_enabled)
    merged = _merged(split.clauses, problem, chemistry_enabled=chemistry_enabled)
    if len(merged) < 2:
        return single_plan(text)
    parts = tuple(problem.part(clause, kind) for clause, kind in merged)
    return TurnPlan(
        parts,
        context=_context(split.context, problem, merged),
        setup=_shared_setup(problem, merged, parts),
    )


# A turn paints or looks up one picture.
_PICTURE_KINDS: frozenset[PartKind] = frozenset({"image", "photo"})
_APP_KINDS = HANDLED_KINDS | {"reminder"}
_OWN_EXPRESSION = re.compile(r"[\d^=\n]|\b(?:sin|cos|tan|log|ln|sqrt|exp)\b", re.IGNORECASE)


def _asks_beside(context: str) -> bool:
    """What stands above the questions asks for something the app does itself: "Turn on dark
    mode. And:"."""
    return any(
        part_kind(clause.text, chemistry_enabled=False) in _APP_KINDS
        for line in context.splitlines()
        for clause in request_clauses(line).clauses
    )


def _stems(text: str) -> set[str]:
    """What ``text`` is about, "half-lives" as "half-life"."""
    return {word[:6] for word in topic_words(text)}


def _plan_worksheet(sheet: Worksheet, *, chemistry_enabled: bool) -> TurnPlan | None:
    """Labelled questions, each a request of its own, one problem's with the facts they share.
    None when it holds more than questions (a setting asked beside them, two pictures): it is
    then cut as any message is."""
    if _asks_beside(sheet.setup) or _asks_beside(sheet.context):
        return None
    questions: list[str] = []
    before = ""
    problem = _Problem.of(sheet.setup, (), chemistry_enabled=chemistry_enabled)
    adapter = adapter_named(problem.subject)
    unread: set[int] = set()
    for index, (question, bare) in enumerate(zip(sheet.questions, sheet.own, strict=True)):
        # "2. Can you switch to dark mode?", "What is the capital of Kenya?" among a problem's
        # parts: no question on its facts, whose value it was given ("2.02 s").
        alone = part_kind(bare, chemistry_enabled=chemistry_enabled)
        shares = not _stems(sheet.setup).isdisjoint(_stems(bare)) or (
            "=" in bare and not letters(sheet.setup).isdisjoint(letters(bare))
        )
        # "When does it reach its highest point?" is about the facts, read by a solver or not.
        carried = (
            problem.setup is None
            or leans_on_before(bare)
            or assumes(bare)
            or problem.carries(Clause(bare, Cut.SENTENCE, topic_words(bare)))
            # "How much remains after 24 days?" of a half-life of 8 days.
            or (shares and adapter is not None and adapter.reads(question))
        )
        if sheet.setup and (
            alone in _APP_KINDS
            or asks_about_a_place(bare)
            or has_own_equation(bare, sheet.setup)
            or (alone == "solve" and not carried and not shares)
            # "Who wrote Hamlet?" under a shop's prices.
            or (not leans_on_before(bare) and names_beyond(sheet.setup, bare) and not shares)
        ):
            question = bare
        elif not carried:
            unread.add(index)
        # One with an expression of its own ("the derivative of sin x") stands alone; one
        # about the unknown before it carries that equation. One problem's hold theirs already.
        leans = not sheet.setup and "=" in before and not _OWN_EXPRESSION.search(question)
        if leans and _asks_of_its_unknowns(question, before, ". "):
            question = f"{before} {question}"
        else:
            before = question
        questions.append(question)
    kinds = [
        # "Explain what momentum means.": words, with any values its facts hold.
        "ask" if kind == "solve" and (index in unread | sheet.bare or asks_in_words(own)) else kind
        for index, (question, own) in enumerate(zip(questions, sheet.own, strict=True))
        for kind in (part_kind(question, chemistry_enabled=chemistry_enabled),)
    ]
    if sum(kind in _PICTURE_KINDS for kind in kinds) > 1:
        return None
    # "1. Solve 2x=8 and also switch to dark mode.": one item, two requests.
    if any(
        kind in _APP_KINDS and len(request_clauses(question).clauses) > 1
        for question, kind in zip(questions, kinds, strict=True)
    ):
        return None
    return TurnPlan(
        tuple(map(TurnPart, questions, kinds, sheet.labels)),
        context=sheet.context,
        left_over=sheet.left_over,
        facts=sheet.setup,
    )


def _merged(
    clauses: Sequence[Clause], problem: _Problem, *, chemistry_enabled: bool
) -> list[tuple[Clause, PartKind]]:
    """The clauses with every cut that fails ``_keeps_cut`` merged back, each with its kind."""
    merged: list[tuple[Clause, PartKind]] = []
    for clause in clauses:
        kind = problem.kind(clause)
        if (
            not merged
            or problem.separate_questions(merged[-1][0], clause)
            or (
                not problem.asks_on(*merged[-1], clause, kind)
                and _keeps_cut(clause, kind, *merged[-1], chemistry_enabled=chemistry_enabled)
            )
        ):
            merged.append((clause, kind))
            continue
        last, _ = merged.pop()
        joined = Clause(
            f"{last.text} {clause.text}", last.cut, last.topics | clause.topics, last.setup
        )
        merged.append((joined, problem.kind(joined)))
    return merged


def _context(context: str, problem: _Problem, merged: Sequence[tuple[Clause, PartKind]]) -> str:
    """The plan's context: none when the setup opens each question it belongs to; a part it
    does not open keeps it as the plan's context."""
    every = problem.setup is not None and all(problem.carries(clause) for clause, _ in merged)
    return "" if every else context


# One question, a sentence of its own ending in a question mark.
_QUESTION_SENTENCE = re.compile(r"[^?]+\?")


def _asked_in_sentences(split: RequestSplit, *, chemistry_enabled: bool) -> TurnPlan | None:
    """The questions of one problem the clause rules kept as one request: "A square has side
    5 cm. What is its area? What is its perimeter?" asks two questions about the square, each
    its own sentence, as "… What is the area? And what is the perimeter?" does, which the rules
    cut. Each question is carried by the setup and solved (``_shared_setup``), and each is
    one its subject reads with the setup alone, a problem of its own: "… What is its area?
    Why?" and "… Can you show me the steps?" ask about the answer, and stay one request. Only
    a setup and two or more questions, and nothing else, are read further."""
    if len(split.clauses) != 1 or not split.context:
        return None
    body = split.clauses[0].text.strip()
    questions = _QUESTION_SENTENCE.findall(body)
    if len(questions) < 2 or "".join(questions).split() != body.split():
        return None
    problem = _Problem.of(split.context, split.clauses, chemistry_enabled=chemistry_enabled)
    adapter = adapter_named(problem.subject)
    if problem.setup is None or adapter is None:
        return None
    # Each names what it asks for (its own topic words) and is read with the setup alone.
    if not all(
        topic_words(question) and adapter.reads(f"{problem.setup} {question.strip()}")
        for question in questions
    ):
        return None
    clauses = [
        Clause(question.strip(), Cut.SENTENCE if index else Cut.START, topic_words(question))
        for index, question in enumerate(questions)
    ]
    asked = [(clause, problem.kind(clause)) for clause in clauses]
    parts = tuple(problem.part(clause, kind) for clause, kind in asked)
    setup = _shared_setup(problem, asked, parts)
    return TurnPlan(parts, setup=setup) if setup else None


def _shared_setup(
    problem: _Problem, merged: Sequence[tuple[Clause, PartKind]], parts: Sequence[TurnPart]
) -> str:
    """The setup every part asks about, when the parts are questions about one problem: each
    is solved, carried by the setup (``_Problem.carries``: its subject claims the question
    with the setup before it) and states no setup of its own after the first. "A rectangle
    has sides 3 and 4. What is the area? And what is the perimeter?" is one question in parts,
    as "… A. What is the area? B. What is the perimeter?" is; "Solve 2x = 8 and also write me a
    poem" and two problems each with its own setup are separate requests. "" otherwise."""
    setup = problem.setup
    if (
        setup is None
        or len(parts) < 2
        or any(part.kind != "solve" or not part.text.startswith(setup) for part in parts)
        or any(clause.setup for clause, _ in merged[1:])
        or not all(problem.carries(clause) for clause, _ in merged)
    ):
        return ""
    return setup


def _plan_problems(split: RequestSplit, *, chemistry_enabled: bool) -> TurnPlan | None:
    """A message of several problems (``problems.problem_clauses``), each planned as a message
    of its own: its setup carried to each question about it. None unless a subject solves
    every problem's first question with its setup: then the message is planned as before."""
    starts = [index for index, clause in enumerate(split.clauses) if index == 0 or clause.setup]
    parts: list[TurnPart] = []
    context = split.context
    setup = ""
    for start, end in zip(starts, [*starts[1:], len(split.clauses)], strict=True):
        group = split.clauses[start:end]
        if group[0].setup:
            problem = _Problem.opened(group[0], chemistry_enabled=chemistry_enabled)
        else:
            problem = _Problem.of(split.context, group, chemistry_enabled=chemistry_enabled)
        merged = _merged(group, problem, chemistry_enabled=chemistry_enabled)
        planned = [problem.part(clause, kind) for clause, kind in merged]
        if planned[0].kind != "solve":
            return None
        if start == 0 and not group[0].setup:
            context = _context(split.context, problem, merged)
        if len(starts) == 1:
            # One problem: its questions are one question in parts.
            setup = _shared_setup(problem, merged, planned)
        parts.extend(planned)
    return TurnPlan(tuple(parts), context=context, setup=setup)


@dataclass(frozen=True)
class _Problem:
    """The problem the statements before the first question set up, and its subject.

    "A ball is dropped from 20 m. What is its speed after 1 s? How long does it take to
    reach the ground?" states its givens once and asks two questions. Cut apart, the
    second lost the ball, read as a trip from the user, and searched. Each question about
    the problem carries the setup and is read with it (``carries``), so it stays that
    subject's homework; "I'm a backend dev" sets up no problem.
    """

    setup: str | None
    subject: str | None
    chemistry_enabled: bool

    @classmethod
    def opened(cls, clause: Clause, *, chemistry_enabled: bool) -> _Problem:
        """The problem a question's own setup states (``Clause.setup``), read with that first
        question: "A train goes 300 m in 10 s" has no subject until "find its speed"."""
        bare = cls(_sentence(clause.setup), None, chemistry_enabled)
        subject = detect_subject(bare.joined(clause), chemistry_enabled=chemistry_enabled)
        return replace(bare, subject=subject)

    @classmethod
    def of(cls, context: str, clauses: Sequence[Clause], *, chemistry_enabled: bool) -> _Problem:
        """Read a setup on its own, or with the first question when it points back to
        a stated problem. An unrelated opening stays outside the calculation."""
        subject = detect_subject(context, chemistry_enabled=chemistry_enabled) if context else None
        if subject is None and clauses and opens_problem(context) and points_back(clauses[0].text):
            first = request_body(clauses[0].text)
            subject = detect_subject(f"{context}. {first}", chemistry_enabled=chemistry_enabled)
        givens = any(ch.isdigit() for ch in context) or any(
            points_back(clause.text) for clause in clauses
        )
        if subject is None or not givens:
            return cls(None, None, chemistry_enabled)
        return cls(_sentence(context), subject, chemistry_enabled)

    def carries(self, clause: Clause) -> bool:
        """Whether a question is about the problem: the subject claims it with the setup
        before it, and nothing of its own words sends it elsewhere. They do when it follows
        a strong cut ("Also, …"), another path owns it (a setting, a picture, a photo, a
        reminder), it asks about a place or the weather, another subject claims it, or it
        asks nothing of the problem ("Who won the Arsenal game last night?")."""
        if clause.setup:
            return True
        if self.setup is None or clause.cut == Cut.STRONG:
            return False
        body = request_body(clause.text)
        alone = part_kind(body, chemistry_enabled=self.chemistry_enabled)
        if alone in HANDLED_KINDS or alone == "reminder":
            return False
        own = detect_subject(body, chemistry_enabled=self.chemistry_enabled)
        if own is not None:
            return own == self.subject
        if asks_about_a_place(body):
            return False
        joined = detect_subject(f"{self.setup} {body}", chemistry_enabled=self.chemistry_enabled)
        if joined is None or joined != self.subject:
            return False
        return subject_adapter(joined).asks_of(self.setup, body)

    def asks_on(self, last: Clause, last_kind: PartKind, clause: Clause, kind: PartKind) -> bool:
        """A question cut from the next only by "and" that its subject reads only with it:
        "A car accelerates from rest at 2 m/s². How fast is it going and how far does it
        travel in 5 s?" asks both at the 5 s the second half states. Cut apart, "How fast is
        it going" was an open question of its own and the reply two sections. It brings no
        numbers of its own, points back to the problem, and the two together are a question
        about it."""
        if not (
            clause.cut == Cut.AND
            and last_kind == "ask"
            and kind == "solve"
            and not last.setup
            and not any(char.isdigit() for char in last.text)
            # It leans on the problem itself ("how fast is *it*"): "what's the weather like
            # today and how far does it travel" asks the weather of its own.
            and points_back(last.text)
        ):
            return False
        joined = Clause(f"{last.text} {clause.text}", last.cut, last.topics | clause.topics)
        return self.carries(joined)

    def separate_questions(self, last: Clause, clause: Clause) -> bool:
        """Two questions about the problem, each its own sentence: each is solved with the
        setup before it ("How high does it go? How long does it take to reach the top?").
        "Give your answer as a fraction" shapes the answer; it asks nothing."""
        return (
            clause.cut >= Cut.SENTENCE
            and _asks(last)
            and _asks(clause)
            and self.carries(last)
            and self.carries(clause)
        )

    def kind(self, clause: Clause) -> PartKind:
        """The clause's kind: read with the setup when its own words ask something, a
        question it only seemed to be without its givens, and it is about the problem."""
        if clause.setup:
            return part_kind(self.joined(clause), chemistry_enabled=self.chemistry_enabled)
        alone = part_kind(clause.text, chemistry_enabled=self.chemistry_enabled)
        if alone == "ask" and self.carries(clause):
            return part_kind(
                f"{self.setup} {clause.text}", chemistry_enabled=self.chemistry_enabled
            )
        return alone

    def part(self, clause: Clause, kind: PartKind) -> TurnPart:
        """The request as its readers take it: a question about the problem with the setup
        before it, and read with it."""
        if not self.carries(clause):
            return TurnPart(_quoted(clause.text), kind)
        joined = self.joined(clause)
        return TurnPart(joined, part_kind(joined, chemistry_enabled=self.chemistry_enabled))

    def joined(self, clause: Clause) -> str:
        """The question with the setup before it; a question its own setup states opens
        a sentence ("A train goes 300 m in 10 s. Find its speed.")."""
        text = _quoted(clause.text)
        return f"{self.setup} {_sentence(_capital(text)) if clause.setup else text}"


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?", ":")) else f"{text}."


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _asks(clause: Clause) -> bool:
    return clause.text.rstrip().endswith("?")


def cuts_after_picture(text: str, is_picture: Callable[[str], bool]) -> bool:
    """Whether ``plan_turn`` cuts ``text`` after a first part that is a picture: "draw me a
    cat and also explain black holes", "draw me a cat. Also, what is the capital of
    France?", "draw me a cat and suggest names". The picture reader asks this before it
    draws the whole line, so the line is drawn whole exactly where the plan keeps it whole.

    The same clause and cut rules as ``plan_turn``, with ``is_picture`` (the picture
    reader's own, on a request's body) for ``part_kind``, and the reminder and settings
    readers, whose requests a comma alone sets apart (``Cut.LIST``); every other kind of
    request cuts alike after a picture, and the reader must not ask the SymPy-backed
    readings on the event loop.
    """

    def kind(clause: Clause) -> PartKind:
        if is_picture(request_body(clause.text)):
            return "image"
        return "reminder" if asks_a_reminder(clause.text) else "ask"

    clauses = request_clauses(text).clauses
    if len(clauses) < 2 or kind(clauses[0]) != "image":
        return False
    last = clauses[0]
    for index, clause in enumerate(clauses[1:], start=1):
        if _keeps_cut(clause, kind(clause), last, "image", chemistry_enabled=True):
            return True
        if index == len(clauses) - 1:
            return False
        last = Clause(f"{last.text} {clause.text}", last.cut, last.topics | clause.topics)
        if kind(last) != "image":
            return False
    return False


def _quoted(text: str) -> str:
    """The request as a reader would quote it: no leading "and also", no "I also want"."""
    return re.sub(r"\b(i|we) also\b", r"\1", without_connector(text), flags=re.IGNORECASE)
