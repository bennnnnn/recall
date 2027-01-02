"""Where one message asks for more than one thing: the text rules.

``request_clauses`` cuts a message where a new request can start and keeps a cut
only when what follows is a request of its own:

- strong: "…, and also …", "… Also, …", "btw", "one more thing", "I also want …";
- sentence: a new sentence after "?", "!", "." or a line break;
- comma: ", and how …", ", and tell me …", "; …";
- and: "… and tell me a joke";
- list: a comma before a task, after a piece that opens with one ("solve x² = 4 and graph
  it, draw the structure of aspirin"; "When teaching me, explain …" is not one). The plan
  keeps it only before or after a reminder or a setting, or between two solves of different
  subjects: "Draw me a cat, add a hat" is one picture. It does not count toward
  ``MAX_CLAUSES``.

A clause that points back ("and when to use each", "and graph it", "which is
faster") stays with the one before it, and so does one that names nothing of its
own ("and give me an example"). A statement is context, not a request. Code, a
quote, text after "translate this:" and long pasted text are never cut.
``intents.plan_turn`` then keeps a weaker cut only when the two sides go to
different places, or name different subjects.

A wrong single part is how every turn behaved before plans existed; a wrong cut
breaks one answer into sections. So every doubt keeps clauses together.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum

from app.modules.turn_reading.coding import has_code_syntax
from app.modules.turn_reading.question_kinds import VALUE_ORDERS
from app.services.law_binding.ask import ASK_VERBS
from app.services.subjects.registry import equation_check_request
from app.services.text.text_normalize import collapse_ws


class Cut(IntEnum):
    """How a clause was cut from the one before it, weakest first."""

    START = 0
    # A comma between two tasks: it stands only where the plan says (``intents._keeps_cut``).
    LIST = 1
    AND = 2
    COMMA = 3
    SENTENCE = 4
    STRONG = 5


@dataclass(frozen=True)
class Clause:
    text: str
    cut: Cut
    # What the clause is about (``topic_words``).
    topics: frozenset[str]
    # The statements that set up a problem of the clause's own, stated before it ("A train
    # goes 300 m in 10 s"), when the message holds several (``problems``). Its text is the
    # question alone.
    setup: str = ""


@dataclass(frozen=True)
class RequestSplit:
    # Statements before the first request: the user's situation, for every part.
    context: str
    clauses: tuple[Clause, ...]


# Pasted articles and long briefs are one request with a lot of detail.
_MAX_CHARS = 600
MAX_CLAUSES = 5

_WH = r"what|what's|whats|who|who's|whose|whom|when|where|where's|why|how|how's|which"
_AUX = r"is|are|was|were|can|could|should|would|will|do|does|did|has|have|any"
# A fresh task. "Include", "keep", "use", "avoid" only shape the request before them.
_TASK_VERBS = (
    "tell explain describe define write draft compose give show find search look google "
    "recommend suggest list compare translate summarize summarise teach draw create generate "
    "design plan solve balance calculate compute convert graph plot remind switch change set turn "
    "build implement debug review proofread rewrite brainstorm quiz check add make help"
).split()
_TASK = "|".join(_TASK_VERBS)
# The task verbs as one alternation, for readers that find a request inside a statement.
TASK_PATTERN = _TASK
_OPENER = rf"(?:{_WH}|{_AUX}|{_TASK})\b"
_LEAD_WORDS = (
    r"(?:and |but |oh )?also|btw|by the way|oh and|plus|separately|unrelated(?:ly)?|"
    r"on (?:another|a different) note|another (?:question|thing)|one more (?:question|thing)"
)
_CUTS = re.compile(
    r"(?P<strong>,? and also\b,?|[,;] also\b,?|,? and (?=(?:i|we) also\b)"
    r"|, (?=(?:i|we) also\b)|[,;] (?=(?:btw|by the way|oh and|one more (?:thing|question)"
    r"|another (?:thing|question)|on another note)\b))"
    r"|(?P<sentence>(?<=[?!]) |(?-i:(?<=[a-z0-9)\]\"'%])\. (?=[A-Z]))|(?<=\w): (?=\w))"
    rf"|(?P<comma>, and (?={_OPENER})|; )"
    rf"|(?P<and> and (?={_OPENER}))"
    rf"|(?P<list>, (?=(?:{_TASK})\b))",
    re.IGNORECASE,
)
_CUT_KIND = {
    "strong": Cut.STRONG,
    "sentence": Cut.SENTENCE,
    "comma": Cut.COMMA,
    "and": Cut.AND,
    "list": Cut.LIST,
}
# A task that opens a piece, "it" after it included ("graph it"): a comma between two of them
# is a list of tasks ("solve x² = 4 and graph it, draw the structure of aspirin").
_TASK_OPEN = re.compile(rf"^(?:{_TASK})\b", re.IGNORECASE)
_LINE_ITEM = re.compile(r"^(?:\d{1,2}[.)]|[-*\u2022]) ?")
_LEAD = re.compile(rf"^(?:{_LEAD_WORDS}|and|then|so|ok(?:ay)?)\b[,:]? ?", re.IGNORECASE)
_STRONG_START = re.compile(rf"^(?:{_LEAD_WORDS})\b", re.IGNORECASE)
# Politeness, and a length or manner said first: "in one sentence, what is DNS?".
_POLITE = re.compile(
    r"^(?:please|pls|hey|hi|hello|now|quick question|(?:can|could|would|will) (?:you|u)|"
    r"do you know|i was wondering|briefly|quickly|simply|honestly|in short|in brief|"
    r"in simple terms|in detail|in (?:one|a|two|three|\d+|a few) "
    r"(?:sentence|line|word|paragraph|bullet)s?)\b[,!:]? ?",
    re.IGNORECASE,
)
_QUESTION = re.compile(rf"^(?:{_WH})\b", re.IGNORECASE)
_AUX_QUESTION = re.compile(rf"^(?:{_AUX})\b", re.IGNORECASE)
_TASK_START = re.compile(rf"^(?:{_TASK})\b(?! (?:it|that|this|them)\b)", re.IGNORECASE)
_WANT = re.compile(
    r"^(?:i|we) (?:also |really |just )?(?:want|need|would like|'d like|wanna|"
    r"am looking for|'m looking for)\b",
    re.IGNORECASE,
)
# "Translate this: where is the station and how much is a ticket" is one text to translate.
_CONTENT_COLON = re.compile(
    r"\b(?:write|draft|translate|rewrite|reword|proofread|summari[sz]e|compose|reply|"
    r"respond|edit|correct|paraphrase|format)\b[^:]{0,80}:",
    re.IGNORECASE,
)
_QUOTED = re.compile(r"\"[^\"]{1,200}\"|\u201c[^\u201d]{1,200}\u201d|(?<!\w)'[^']{1,120}'(?!\w)")
# "What time is it", "is it going to rain": an "it" that names nothing earlier.
_EMPTY_IT = re.compile(
    r"\b(?:what (?:time|day|date|year|month) is it|(?:time|day|date) it is|"
    r"(?:is|will) it (?:going to )?(?:be )?(?:rain|snow|cold|hot|warm|sunny|windy|cloudy)\w*|"
    r"it(?:'s| is) (?:going to )?(?:rain|snow)\w*|how (?:long|far) (?:does|will|would|is) it)\b",
    re.IGNORECASE,
)
_POINTS_BACK = re.compile(
    r"\b(?:it|its|itself|they|them|their|theirs|these|those|he|him|his|she|her|hers|each|"
    r"both|either|neither|the same|the former|the latter|the other|why not|"
    r"(?:what|how) about|same for|compared? (?:with|to|against)|"
    r"which (?:is|are|was|were|one|ones|to|should|would|will|of)|"
    r"one of (?:them|those|these)|(?:which|that|this|a good|the best|get|buy|pick|choose|"
    r"recommend) one)\b"
    # "Go there", not "is there a museum".
    r"|(?<!\bis )(?<!\bare )(?<!\bwas )(?<!\bwere )\bthere\b(?! (?:is|are|was|were)\b)(?!')"
    # "Is that true", not "how do I know that my code works" or "this week".
    r"|\b(?:that|this)\b(?! (?:my|your|our|the|a|an|i|you|we|week|weekend|year|month|"
    r"morning|afternoon|evening|time|summer|winter|spring|fall|season)\b)",
    re.IGNORECASE,
)
_WORD = re.compile(r"[^\W_][\w'+#-]*")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
# It opens where its run of letters, digits and brackets does: a search from each of them read
# the rest of the run again (quadratic, the regex scan of 2026-12-14).
_MATH = re.compile(r"(?<![\w^.()])[\w^.()]+ ?(?:[-+*/^=<>] ?[\w^.()]+)+")
_STOP = frozenset(
    """a about above after again all also am an and any are as at be because been before
    being below between both but by can can't could did didn't do does doesn't doing don't
    done down during each few for from further going gonna got gotta had has have having he
    her here hers him his how how's i i'd i'll i'm i've if in into is isn't it it's its just
    know let let's like me mine more most much must my no nor not now of off ok okay on once
    only or other our ours out over own please pls really right same say she should so some
    such than thank thanks that that's the their them then there there's these they this
    those through to too under until up us very want wanna was we well were what what's
    whats when where where's which while who who's whom whose why will with would yeah yes
    you your yours actually maybe need think see looking way ways get use using used today
    tomorrow tonight yesterday current currently latest recent good best better great nice
    new thing things stuff something anything everything example examples summary tip tips
    detail details step steps code version answer explanation table pros cons difference
    differences idea ideas option options question questions info information overview
    breakdown work works working time quick another one ones lot made mean means happen
    happens""".split()
)
STOP_WORDS = _STOP
_TASK_WORD_SET = frozenset(_TASK_VERBS)
_MAX_LEADS = 4
_OPENS_ON_AN_ORDER = re.compile(rf"\A(?:{VALUE_ORDERS})\b", re.IGNORECASE)


def topic_words(text: str) -> frozenset[str]:
    """What a clause is about: its content words, each maths expression whole, and its
    numbers ("And what's 15% of 80?" asks about 15% and 80, not nothing)."""
    lowered = text.lower()
    found = {re.sub(r"\s", "", span) for span in _MATH.findall(lowered) if _is_math(span)}
    found.update(_NUMBER.findall(lowered))
    for raw in _WORD.findall(lowered):
        word = raw.strip("'-").removesuffix("'s")
        if len(word) >= 3 and word not in _STOP and word not in _TASK_WORD_SET:
            found.add(word)
    return frozenset(found)


def _is_math(span: str) -> bool:
    return any(ch.isdigit() for ch in span) or "=" in span


def points_back(text: str) -> bool:
    """True when the clause leans on the one before it ("graph it", "which is faster")."""
    # A substitution refers to the equation in this very clause. It
    # does not bind an independent question to the preceding chat.
    return _POINTS_BACK.search(_EMPTY_IT.sub(" ", text)) is not None and not (
        "=" in text and equation_check_request(text)
    )


def leans_on_before(text: str) -> bool:
    """The clause opens on something it does not name: "What is its momentum?", "Find its
    speed."; never "What is photosynthesis and why is it important?", whose "it" is its own."""
    body = _EMPTY_IT.sub(" ", request_body(text)).lstrip()
    found = _POINTS_BACK.search(body)
    if found is None:
        return False
    # "State its acceleration" asks as "Find its acceleration" does.
    before = ASK_VERBS.sub(" ", _OPENS_ON_AN_ORDER.sub(" ", body[: found.start()]))
    return not topic_words(before)


def hands_over_text(text: str) -> bool:
    """ "Translate these sentences:": what follows is text to work on, not requests."""
    return _CONTENT_COLON.search(text) is not None


_DEFINITE = re.compile(r"\bthe ([a-z][\w'-]*)(?! of\b)", re.IGNORECASE)


def leans_on_definite(text: str) -> bool:
    """ "Who scored the goals": "the goals" are the ones just asked about.

    "The capital of Australia" says whose; "the best" names no thing.
    """
    return any(
        word.lower() not in _STOP and word.lower() not in _TASK_WORD_SET
        for word in _DEFINITE.findall(request_body(text))
    )


# The asker's own thing: "my monthly payment", "our flight".
_OWN = re.compile(r"\b(?:my|our)\b", re.IGNORECASE)


# "Should I walk or drive?": a choice about the plan just said. "Should I see a doctor about my
# headache?" may be about anything.
_DECIDES = re.compile(
    r"^(?:so |then )?(?:(?:do|don't) you (?:think|reckon) |would you say )?"
    r"(?:(?:should|shall|can) (?:i|we)|(?:i|we) should|is it (?:better|best) to)\b[^.?!]{0,120}\bor\b",
    re.IGNORECASE,
)
# "I want an explanation of photosynthesis" asks for a piece of writing; it is no plan of theirs.
_WANTS_WRITTEN = re.compile(
    r"\b(?:want|need|like) (?:you to|(?:an?|the|some|your) (?:\w+ )?"
    r"(?:explanation|summary|recipe|list|definition|translation|essay|paragraph|email|letter|message"
    r"|poem|story|speech|examples?|overview|answer|code|script))\b",
    re.IGNORECASE,
)


def asks_of_own_plan(text: str, before: str) -> bool:
    """ "I want to borrow $20,000 for a car at 7% over 5 years. What will my monthly payment
    be?": a question about the asker's own thing, right after the asker said what they want
    or need, asks about that plan; cut apart, the reply answered the payment twice, under a
    heading each (walkthrough, 2026-12-02). "I want to wash my car. … Should I walk or drive?"
    is one too, figures or not: cut apart, the reply said walk, under its own heading, and how
    to wash a car under another (owner, 2026-12-28)."""
    plan = request_body(before)
    chooses = _DECIDES.match(request_body(text)) and not _WANTS_WRITTEN.search(plan)
    if chooses and _WANT.match(plan):
        return True
    # The plan states its figures ("$20,000", "5 years"): "I want to learn Spanish. How do I
    # fix my sleep schedule?" is two requests (review, #2688).
    stated = any(char.isdigit() for char in plan)
    return _WANT.match(plan) is not None and stated and _OWN.search(text) is not None


def without_connector(text: str) -> str:
    """The clause without the "and also" / "btw" that joined it to the one before."""
    body = text.strip(" ,;")
    for _ in range(_MAX_LEADS):
        stripped = _LEAD.sub("", body).strip(" ,;")
        if stripped == body:
            break
        body = stripped
    return body


def request_body(text: str) -> str:
    """The clause without its connector or politeness: "and also, can you tell me" → "tell me"."""
    body = text.strip(" ,;")
    for _ in range(_MAX_LEADS):
        stripped = _POLITE.sub("", _LEAD.sub("", body)).strip(" ,;")
        if stripped == body:
            break
        body = stripped
    return body


def is_request(text: str, cut: Cut) -> bool:
    """A question, a fresh instruction, or (first, or after a strong cut) "I also want …"."""
    body = request_body(text)
    if not body:
        return False
    if (
        _QUESTION.match(body)
        or _TASK_START.match(body)
        or ("=" in body and equation_check_request(body))
    ):
        return True
    if _AUX_QUESTION.match(body):
        return body.endswith("?")
    return bool(_WANT.match(body)) and cut in (Cut.START, Cut.STRONG)


def _segments(line: str, first_cut: Cut) -> list[tuple[str, Cut]]:
    """One line cut at every candidate boundary, each with the cut before it."""
    # A quote keeps its length, so cuts found in the mask fall in the same place.
    masked = _QUOTED.sub(lambda match: "\u2063" * len(match.group(0)), line)
    pieces: list[tuple[int, int, Cut]] = []
    start, cut = 0, first_cut
    for match in _CUTS.finditer(masked):
        # A comma before a task cuts only after a task: "When teaching me, explain …" is one.
        if match.lastgroup == "list" and not _TASK_OPEN.match(
            request_body(line[start : match.start()])
        ):
            continue
        pieces.append((start, match.start(), cut))
        start = match.end()
        cut = _CUT_KIND[match.lastgroup or "and"]
    pieces.append((start, len(line), cut))
    out: list[tuple[str, Cut]] = []
    previous = 0
    for start, end, how in pieces:
        # Keep a check in its equation's own words, including the
        # connector. Otherwise the section title loses its "and".
        if out and "=" in out[-1][0] and equation_check_request(line[previous:end]):
            out[-1] = (line[previous:end].strip(" ,;"), out[-1][1])
            continue
        text = line[start:end].strip(" ,;")
        if not text:
            continue
        # "… Also, how do I …": a sentence that opens with "also" is a strong cut.
        if how == Cut.SENTENCE and _STRONG_START.match(text):
            how = Cut.STRONG
        previous = start
        out.append((text, how))
    return out


def _lines(text: str) -> list[str]:
    lines = (_LINE_ITEM.sub("", collapse_ws(line)) for line in text.splitlines())
    return [line for line in lines if line]


def _cuttable(text: str) -> bool:
    if len(text) > _MAX_CHARS or "```" in text or has_code_syntax(text):
        return False
    return _CONTENT_COLON.search(text) is None


def _whole(text: str) -> RequestSplit:
    # One clause is compared with nothing, so its topics are never read (and a long
    # paste is never scanned for them).
    return RequestSplit("", (Clause(text, Cut.START, frozenset()),))


def candidate_segments(text: str) -> list[tuple[str, Cut]]:
    """The message cut at every candidate boundary, each piece with the cut before it; none
    when it is never cut (code, a quote to translate, a long paste)."""
    if not collapse_ws(text) or not _cuttable(text):
        return []
    segments: list[tuple[str, Cut]] = []
    for index, line in enumerate(_lines(text)):
        segments.extend(_segments(line, Cut.START if index == 0 else Cut.SENTENCE))
    return segments


def counted_clauses(clauses: Sequence[Clause]) -> int:
    """The clauses ``MAX_CLAUSES`` counts: a list cut (``Cut.LIST``) is not one, as the plan
    folds most back ("Explain photosynthesis, give three real examples, …, and draw a
    diagram")."""
    return sum(1 for clause in clauses if clause.cut != Cut.LIST)


# A short word of thanks or agreement opening the message, its own sentence: "ok ill do it.",
# "thanks.", "got it!". Typed in lower case, the sentence after it is cut by nothing, and
# its "it" leans on the chat: "ok ill do it. also two things: whats 18% of 240, and how do u
# say good luck in french" was read as one request (live chat, 2026-12-09).
_ACKNOWLEDGED = re.compile(
    r"(?P<word>(?i:ok(?:ay)?|k|kk|cool|thanks|thank you|thx|ty|got it|alright|all right|sure"
    r"|nice|great|perfect|sounds good|yeah|yep|yes|solid|bet))\b"
    r"[^.!?\n]{0,40}+[.!]++\s++(?=\S)"
)


# What a word of agreement says of the user alone, never yes to an offer: thanks ("thanks.",
# "ok thanks."), or a statement of their own ("ok ill do it.", "got it, i get it now.").
_THANKS = frozenset({"thanks", "thank you", "thx", "ty"})
_OWN_STATEMENT = re.compile(
    r"(?i:thanks|thank you|thx|ty|i|im|i'm|ill|i'll|ive|i've|we|we'll|that makes sense"
    r"|makes sense|lol|haha)\b"
)


def _acknowledged(text: str) -> tuple[str, str] | None:
    """The word of agreement opening ``text`` and what follows it, when that sentence thanks
    or says something of the user's own, sits in no quote, and the whole message may be cut
    at all (``candidate_segments``: no code, no text to translate, no long paste). None
    otherwise: "ok solve 2x=4." asks, and "ok do it.", "yes please." or "sure go ahead."
    accept the offer before, which is the message's first request (review of #2967)."""
    body = text.lstrip()
    said = _ACKNOWLEDGED.match(body)
    if said is None or not candidate_segments(text):
        return None
    head = said.group()
    masked = _QUOTED.sub(lambda match: "\u2063" * len(match.group(0)), body)
    if masked[: said.end()] != head or is_request(head, Cut.START):
        return None
    after = head[said.end("word") :].strip(" ,.!")
    if said.group("word").casefold() not in _THANKS and not _OWN_STATEMENT.match(after):
        return None
    return head, body[said.end() :]


def request_clauses(text: str) -> RequestSplit:
    """The message's requests in order; a cut that fails the rules above is merged back. An
    acknowledgement opening it (``_acknowledged``) is context when the rest holds several
    requests; one request stays the whole message, as it was."""
    if (said := _acknowledged(text)) is not None:
        head, after = said
        rest = request_clauses(after)
        if len(rest.clauses) > 1:
            return RequestSplit(collapse_ws(f"{head} {rest.context}"), rest.clauses)
    segments = candidate_segments(text)
    # "Why does it look like that? What are the scales made of": a follow-up to the
    # chat, all of it.
    if not segments or points_back(segments[0][0]):
        return _whole(collapse_ws(text))
    context: list[str] = []
    clauses: list[Clause] = []
    for raw, cut in segments:
        topics = topic_words(request_body(raw))
        if not clauses:
            if is_request(raw, Cut.START):
                clauses.append(Clause(raw, Cut.START, topics))
            else:
                context.append(raw)
        elif is_request(raw, cut) and topics and not points_back(raw):
            clauses.append(Clause(raw, cut, topics))
        else:
            last = clauses[-1]
            clauses[-1] = Clause(f"{last.text} {raw}", last.cut, last.topics | topics)
    if not clauses or counted_clauses(clauses) > MAX_CLAUSES:
        return _whole(collapse_ws(text))
    return RequestSplit(" ".join(context), tuple(clauses))
