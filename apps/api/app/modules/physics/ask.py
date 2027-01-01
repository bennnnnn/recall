"""What a physics question asks for, read as physical dimensions.

An extractor that does not recognise how a question is asked falls back to its
default operation: "a ball is dropped from 80 m, what is its speed just before
it hits the ground" was answered with a time, 4.04 s. Reading the asked
quantity independently lets the block refuse a result of another dimension.

Only a confident reading counts. A question whose ask cannot be read, or that
names an ambiguous quantity ("field strength", "components"), gets no guard.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.modules.physics.ask_numbers import PURE_NUMBER, STATE_ASK, last_state_ask, pure_number_ask
from app.modules.physics.ask_words import _DIMENSIONLESS, _MONEY, _QUANTITIES, _UNKNOWN
from app.modules.physics.givens import ANGLE, scan_givens, unit_at, unit_dimension, unit_readings
from app.modules.physics.unit_runs import unit_run, whole_unit
from app.modules.turn_reading.see_request import asks_to_see
from app.services.law_binding.ask import ASK_VERBS, SELF_NAMING
from app.services.law_binding.ask import ask_clause as _verb_ask_clause
from app.services.law_binding.ask import ask_clauses as _verb_ask_clauses
from app.services.law_binding.roles import Role, asked_role
from app.services.stem.question_parts import PART_NAMES

__all__ = [
    "AVERAGE",
    "Ask",
    "AskedEnd",
    "ask_clause",
    "asked_dimensions",
    "asked_end",
    "asked_phrases",
    "asked_unit",
    "asks",
    "asks_for_a_part",
    "averaged_asks",
    "has_ask",
    "result_dimension",
    "result_reading",
]

QUANTITY = re.compile(
    r"\b(?:"
    + "|".join(re.escape(phrase) for phrase in sorted(_QUANTITIES, key=len, reverse=True))
    + r")(?![\w-])",
    re.IGNORECASE,
)
_ADJECTIVES = (
    r"maximum|max|minimum|min|total|final|initial|average|horizontal|vertical|"
    r"resultant|net|peak|new|common|equivalent|effective|kinetic|potential"
)
# A part label between two asked quantities: "find (a) its speed and (b) the distance".
_PART_LABEL = rf"(?:\(?(?:{PART_NAMES})\)\s*)?"
# What may sit between two asked quantities in one list: "the time of flight,
# the maximum height and the range".
_CONNECTOR = re.compile(
    r"\s*(?:magnitude\b\s*)?,?\s*(?:and\s+|as\s+well\s+as\s+)?"
    + _PART_LABEL
    + r"(?:also\s+)?(?:(?:the|its|their)\s+)?(?:magnitude\s+of\s+(?:(?:the|its|their)\s+)?)?"
    rf"(?:(?:{_ADJECTIVES})\s+)*",
    re.IGNORECASE,
)
# A sentence, with a decimal point kept inside it: "I got 19.8 m/s."
SENTENCE = re.compile(r"(?:[^.?!]|(?<=\d)\.(?=\d))+[.?!]*")
# A question asked by its quantity alone: "max speed?", "acceleration?",
# "time to hit the ground?". The fragment after the last stop, before the "?".
# A decimal point stays inside the question: "frequency of a 1.2 m long pendulum?".
_BARE_QUESTION = re.compile(
    # A run of line breaks opens at its first: from each later one the search read the rest of
    # the run again (quadratic, the regex scan of 2026-12-14).
    r"(?:^|(?<!\d)[.,;:!?]\s*|[.,;:!?](?!\d)\s*|(?<!\n)\n)\s*(?P<ask>(?:(?:the|its|their|what)\s+)?"
    rf"(?:(?:{_ADJECTIVES})\s+)*[a-z](?:[^.,;:!?\n]|(?<=\d)\.(?=\d)){{0,60}})\?\s*$",
    re.IGNORECASE,
)


# A quantity asked by a compound name, its head noun last: "refraction angle?", "orbital
# period?", "escape velocity?" (live physics round, 2026-12-18: "… at 40° to the normal.
# refraction angle?" asked nothing, and the reply's own "no solution" stood unchecked). Only a
# name a law is asked by: the readers after this one see the head noun, so any modifier read
# "mean speed?" or "first-second distance?" as a plain speed or distance (review of #3128).
# The catalog names them when it is built (``name_compound_asks``); this module sits below it.
_COMPOUND_ASKS: set[str] = set()


def name_compound_asks(names: Iterable[str]) -> None:
    """The laws' own compound names (``Binding.asks``) a question may ask by alone."""
    _COMPOUND_ASKS.update(name.casefold() for name in names if " " in name)


def _bare_question(text: str) -> str | None:
    match = _BARE_QUESTION.search(text)
    if match is None:
        return None
    ask = match.group("ask")
    words = re.sub(rf"^(?:(?:the|its|their)\s+)?(?:(?:{_ADJECTIVES})\s+)*", "", ask, flags=re.I)
    if len(ask.split()) > 8 or (
        QUANTITY.match(words) is None and words.strip().casefold() not in _COMPOUND_ASKS
    ):
        return None
    return ask


# Asking by telling, an order only (anchored as ``_IMPERATIVE`` is): "Tell me its final speed",
# "and give us the time", "Can you predict their final velocities?", "then show how far she
# goes". Never after a subject or a modal: "the slope will give the acceleration" tells nothing.
# An ask only when a quantity follows the verb: "give me the formula too", "tell me the steps"
# and "tell me why" ask none.
_TOLD = re.compile(
    r"(?:^|[.?!;:]\s+|\n[^\S\n]*|,\s*|\b(?:and|then|also)\s+)"
    r"(?:(?:please|now|also|so)\s+)?(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?"
    r"(?:(?:tell|give|show)(?:\s+(?:me|us))?|predict|let\s+(?:me|us)\s+know)\b",
    re.IGNORECASE,
)
_GENERIC = frozenset({"answer", "value"})
_TOLD_END = re.compile(r"[?!]|\.(?:\s|$)")


def _told_quantity(text: str, start: int) -> re.Match[str] | None:
    """The quantity the clause from ``start`` opens with, when it asks one."""
    end = _TOLD_END.search(text, start)
    clause = text[start : end.start() if end else len(text)]
    words = re.sub(r"^\s*(?:me|us)\b", "", clause, flags=re.IGNORECASE)
    words = re.sub(
        rf"^\s*(?:(?:the|its|their|what)\s+)?(?:(?:{_ADJECTIVES})\s+)*", "", words, flags=re.I
    )
    named = QUANTITY.match(words)
    # "Give the answer to 3 s.f.", "give its value in km/h": the question already asked, never
    # a quantity of its own.
    if named is None or named.group(0).lower() in _GENERIC or _STATES.search(clause):
        return None
    return named


def told_ask(text: str, start: int) -> bool:
    """The telling verb ending at ``start`` asks a quantity: what follows it opens with one."""
    return _told_quantity(text, start) is not None


def _told(text: str) -> tuple[str, str] | None:
    """The last order that asks a quantity: its clause and the quantity it names."""
    for told in reversed(list(_TOLD.finditer(text))):
        named = _told_quantity(text, told.end())
        if named is not None:
            end = _TOLD_END.search(text, told.end())
            return text[told.end() : end.start() if end else len(text)], named.group(0)
    return None


def told_second_ask(text: str) -> bool:
    """An order asking a quantity the question's own clause does not: "How long does it take
    to fall? Give me its final speed too" asks two things, never one."""
    told = _told(text)
    clause = _verb_ask_clause(text)
    return (
        told is not None
        and clause is not None
        and re.search(rf"\b{re.escape(told[1])}\b", clause, re.IGNORECASE) is None
    )


def ask_clause(text: str) -> str | None:
    """The last question's asked part; a bare quantity with a "?" asks too, and so does
    a closing phrase that is its quantity.

    "A 0.5 kg mass on a spring oscillates with amplitude 5 cm. max speed?" names
    no question verb, and read as asking nothing it was answered with the period.
    "A rock falls from a 15 m cliff, ignore air. speed just before it hits the ground"
    names no verb and no "?" either, and was answered with the fall's time.
    """
    text = without_a_closing_look(text)
    clause = _verb_ask_clause(text)
    # A direct question beats an order; an order names the ask only when nothing else asks
    # ("Animate the cart and tell me its final speed"). One naming another quantity beside a
    # question is a second ask (``told_second_ask``).
    told = _told(text) if clause is None else None
    if told is not None:
        clause = told[0]
    state = last_state_ask(text)
    if state is not None and (clause is None or state.end() > text.rfind(clause)):
        # "To which level does it fall?" names no verb the shared reader knows, and "What
        # energy level does it fall to?" read from its "what" asked for an energy.
        end = re.search(r"[?!]|\.(?:\s|$)", text[state.start() :])
        return text[state.start() : state.start() + end.start() if end else len(text)]
    if clause is not None:
        return clause
    where = _WHERE_IMAGE.search(text)
    if where is not None:
        end = re.search(r"[?!]|\.(?:\s|$)", text[where.start() :])
        return text[where.start() : where.start() + end.start() if end else len(text)]
    return _bare_question(text) or _closing_quantity(text)


# The message's last sentence, after its last stop: "… maximum compression? draw it".
# Each run read once (a stop then 2,000 blanks took 12 s, review of #3117).
_LAST_SENTENCE = re.compile(r"(?:^|(?<=[.?!])\s++)(?P<last>[^.?!]*+[.?!]?)\s*$")


def without_a_closing_look(text: str) -> str:
    """``text`` without the closing requests to see what it asks of ("draw it", "animate
    it", however many follow one another): they ask no quantity, and read as the last
    question they hid the one before them ("… maximum compression? animate it" asked
    nothing, live STEM round 2026-12-17)."""
    while True:
        last = _LAST_SENTENCE.search(text)
        if last is None or last.start("last") == 0 or not asks_to_see(last["last"]):
            return text
        text = text[: last.start("last")].rstrip()


# The last phrase of the message, after its last stop or comma: "..., ignore air. speed
# just before it hits the ground". A decimal point stays inside it.
_CLOSING_PHRASE = re.compile(
    r"(?:^\s*|(?<!\d)[.,;:!][^\S\n]*|[.,;:!](?!\d)[^\S\n]*|\n[^\S\n]*)"
    r"(?P<ask>[a-z](?:[^.,;:!?\n]|(?<=\d)\.(?=\d)){0,80}?)[\s.!]*$",
    re.IGNORECASE,
)
# A phrase that states, not asks: "the speed is 20 m/s", "mass = 5 kg".
_STATES = re.compile(r"\b(?:is|are|was|were|has|have|had|equals)\b|=", re.IGNORECASE)


def _closing_quantity(text: str) -> str | None:
    """The message's closing phrase when it is an asked quantity and states nothing."""
    match = _CLOSING_PHRASE.search(text)
    if match is None:
        return None
    ask = match.group("ask")
    words = re.sub(rf"^(?:(?:the|its|their)\s+)?(?:(?:{_ADJECTIVES})\s+)*", "", ask, flags=re.I)
    noun = QUANTITY.match(words)
    if len(ask.split()) > 12 or noun is None or _STATES.search(ask):
        return None
    return None if _labels_a_value(words, noun, text) else ask


# "Where is the image?" names no question verb the shared reader knows.
_WHERE_IMAGE = re.compile(r"\bwhere\s+(?:is|will|does|would)\s+(?:the\s+)?image\b", re.IGNORECASE)
# Every ask, the shared verbs with physics' own: "where is the image and how big is it".
_PHYSICS_ASKS = re.compile(
    rf"{STATE_ASK.pattern}|{ASK_VERBS.pattern}|{_WHERE_IMAGE.pattern}|\bhow\s+big\b",
    re.IGNORECASE,
)
_PHYSICS_SELF_NAMING = (
    *SELF_NAMING,
    "where is",
    "where will",
    "where does",
    "where would",
    "how big",
    "which",
    "what energy level",
    "what level",
    "what orbit",
    "what shell",
)


# Instructions that ask without a question word: "Solve for v.", "Use Gauss's law
# for ...", "Faraday's law for 100 turns ...", "resolve a 10 N force".
_IMPERATIVE = re.compile(
    r"(?:^\s*|[.?!;:]\s+|\n[^\S\n]*)(?:please\s+|now\s+)?"
    # "Tell me why it speeds up" asks a reason, never a quantity to pick for the student.
    r"(?:solve|resolve|use|apply|convert|state|express|list|derive|obtain|"
    r"(?:give|show|tell)(?!\s+(?:me|us)\s+(?:why|whether|if|about)\b)|"
    r"predict|plot|graph|draw|get|balance|i\s+need|i\s+want)\b",
    re.IGNORECASE,
)
# "Use Gauss's law for ...", "Kirchhoff's junction rule: currents of 2 A and 3 A ...".
_NAMED_LAW = re.compile(
    r"\b(?:law|rule|equation|principle|formula|relation|theorem|effect)"
    r"(?:\s+(?:for|to|on|with)\b|\s*:)",
    re.IGNORECASE,
)
# Question words that ASK_VERBS does not list: "where is the image", "how does it move".
_INTERROGATIVE = re.compile(r"\b(?:where|which|whether|how)\b", re.IGNORECASE)
# A sentence that is its quantity: "momentum of a 2 kg object at 3 m/s", "power
# dissipated by a 4 ohm resistor". A quantity followed by a verb is a statement.
_SENTENCE_START = re.compile(r"(?:^|[.?!;]\s+|\n)\s*", re.IGNORECASE)
_STATEMENT_VERB = re.compile(r"^\s+(?:is|are|was|were|has|have|had|equals|=)\b", re.IGNORECASE)


_WORD = re.compile(r"^[a-z'-]+\s+", re.IGNORECASE)
_VERB_WORD = re.compile(r"(?:is|are|was|were|has|have|had|does|do|did)\s+", re.IGNORECASE)


def _names_its_quantity(text: str) -> bool:
    for start in _SENTENCE_START.finditer(text):
        rest = text[start.end() : start.end() + 120]
        words = re.sub(
            rf"^(?:(?:the|its|their|a|an)\s+)?(?:(?:{_ADJECTIVES})\s+)*", "", rest, flags=re.I
        )
        at = 0
        # The quantity itself, or up to two words naming its kind first
        # ("centripetal force on a 2 kg mass"); a verb before it is a statement.
        for _ in range(3):
            noun = QUANTITY.match(words, at)
            if noun is not None:
                if not _STATEMENT_VERB.match(words[noun.end() :]):
                    return True
                break
            word = _WORD.match(words[at:])
            if word is None or _VERB_WORD.fullmatch(word.group()):
                break
            at += word.end()
    return False


# One of several like things a question asks about: "the other lens", "the second", "each".
_A_PART = re.compile(
    r"\b(?:other|another|first|second|third|fourth|remaining|missing|unknown|each)\b",
    re.IGNORECASE,
)


def asks_for_a_part(text: str) -> bool:
    """The question asks for one part of a whole ("what is the power of the other lens?"),
    never what the parts make together: lenses that "together have 5 D" with one of 3 D
    were added up to 8 D for the other's 2 D."""
    clause = ask_clause(text)
    return clause is not None and _A_PART.search(clause) is not None


def has_ask(text: str) -> bool:
    """Whether the text asks anything at all.

    "A ball is dropped from 80 m." states a situation and asks nothing; answering
    it with a fall time picks a question for the student.
    """
    return bool(
        "?" in text
        or ASK_VERBS.search(text)
        or _IMPERATIVE.search(text)
        or _NAMED_LAW.search(text)
        or _INTERROGATIVE.search(text)
        or _names_its_quantity(text)
        or _closing_quantity(text) is not None
    )


# "a planet of mass 6e24 kg": a quantity followed by its own value is a given.
# "the energy equivalent of 2 kg" is still the ask: kg is not an energy.
_VALUE_AFTER = re.compile(
    r"\s*(?P<link>of\s+|=\s*|is\s+|:\s*)?(?P<number>[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[-+]?\d+)?)",
    re.IGNORECASE,
)
# The asked quantity follows its verb closely: "find the speed", "what is the
# magnitude of the resultant force". Further on, a noun is part of a given.
_ASK_REACH = 60
# "lens" misses "lenses": the boundary after the singular is the next letter.
_LENS = re.compile(r"\blens(?:es)?\b|\bdiopt", re.IGNORECASE)
_LENS_POWER = "[length]^-1"


def _states_dioptres(text: str) -> bool:
    """The question states a value in dioptres, a lens's power."""
    return any(given.dimension == _LENS_POWER for given in scan_givens(text))


# "How long must the runway be?" and "how long is the rope?" ask for a length.
# The article keeps "how long will it be before it lands" a time.
_LENGTH_NOUNS = (
    r"runway|track|road|rope|string|wire|ramp|pendulum|rod|bridge|cable|tube|pipe|slide"
    r"|ladder|plank|board|strip|beam|bar|lane|path|wall|side|edge"
)
_HOW_LONG_IS_LENGTH = re.compile(
    r"\bhow long\s+(?:"
    r"(?:must|should|would|will|does|do|has\s+to|have\s+to|needs?\s+to)\s+"
    r"(?:the|a|an|its|this|that|each)\s+(?:[\w-]+\s+){0,2}?be\b"
    r"|(?:is|was|are|were|must|should)\s+(?:the|a|an|its|this|that|each)\s+"
    rf"(?:[\w-]+\s+){{0,2}}?(?:{_LENGTH_NOUNS})s?\b)",
    re.IGNORECASE,
)


def _labels_a_value(clause: str, noun: re.Match[str], text: str) -> bool:
    value = _VALUE_AFTER.match(clause, noun.end())
    if value is None:
        return False
    link = (value.group("link") or "").strip()
    unit = unit_at(clause, value.end("number"))
    if unit is None:
        # "strain of 0.001" is a label; "the energy of 2" is too vague to call.
        return link != "of" or _dimension(noun.group(), text) == _DIMENSIONLESS
    if link == "=":
        return True
    reading = unit_dimension(unit[1])
    return reading is not None and reading[0] == _dimension(noun.group(), text)


# What an image's size is asked as: beside a lens or a mirror and with no height stated,
# "how big is it" asks how many times the object's size, a magnification.
_IMAGE_SIZE = frozenset({"how big", "image size", "size of the image"})
_OPTIC = re.compile(r"\blens(?:es)?\b|\bmirrors?\b", re.IGNORECASE)
_HEIGHT_STATED = re.compile(r"\b(?:tall|high|height)\b", re.IGNORECASE)


def _dimension(phrase: str, text: str) -> str | None:
    if phrase == PURE_NUMBER:
        return _DIMENSIONLESS
    if phrase.lower() in _IMAGE_SIZE:
        if _OPTIC.search(text) is None:
            return None
        return _DIMENSIONLESS if _HEIGHT_STATED.search(text) is None else "[length]^1"
    expression = _QUANTITIES[phrase.lower()]
    if expression == "watt" and _LENS.search(text):
        # Beside lenses stated in dioptres, "the power of the other" is a lens's power.
        return _LENS_POWER if _states_dioptres(text) else None
    if expression in {ANGLE, _DIMENSIONLESS, _MONEY}:
        return expression
    if expression == _UNKNOWN:
        return None
    reading = unit_dimension(expression)
    return None if reading is None else reading[0]


def asked_phrases(text: str) -> tuple[str, ...]:
    """The quantities the last question asks for, lowercased, in order.

    "Find the time of flight, the maximum height and the range" asks for three.
    Empty when no asked quantity follows the question's verb closely.
    """
    clause = ask_clause(text)
    if clause is None:
        return ()
    return tuple(phrase for phrase, _ in _asked_nouns(clause, text))


def _asked_nouns(clause: str, text: str) -> list[tuple[str, re.Match[str]]]:
    """The quantities one asked clause lists, each with where it is said."""
    nouns = [noun for noun in QUANTITY.finditer(clause) if not _labels_a_value(clause, noun, text)]
    counted = pure_number_ask(clause)
    if counted is not None and (not nouns or counted.start() < nouns[0].start()):
        nouns = [counted, *(noun for noun in nouns if noun.start() >= counted.end())]
    if not nouns or nouns[0].start() > _ASK_REACH:
        return []
    listed: list[tuple[str, re.Match[str]]] = []
    previous_end = nouns[0].start()
    for noun in nouns:
        if listed and not _CONNECTOR.fullmatch(clause, previous_end, noun.start()):
            break
        if noun is counted:
            listed.append((PURE_NUMBER, noun))
            previous_end = noun.end()
            continue
        phrase = re.sub(r"\s+", " ", noun.group().lower())
        if phrase == "how long" and _HOW_LONG_IS_LENGTH.search(clause):
            phrase = "length"
        listed.append((phrase, noun))
        previous_end = noun.end()
    return listed


@dataclass(frozen=True, slots=True)
class Ask:
    """One quantity a question asks for: its words, from its noun to the next asked
    noun, and its dimension."""

    words: str
    dimension: str
    magnitude: bool = False


def asks(text: str) -> tuple[Ask, ...]:
    """Every quantity the question asks for, in every asked clause, in order; empty
    unless each one's dimension is certain.

    "How high does it go and how long till it comes back down" asks for a height and a
    time; "find (a) the maximum height (b) the time to the top" lists two in one clause.
    """
    found: list[Ask] = []
    for _, clause in _verb_ask_clauses(text, _PHYSICS_ASKS, _PHYSICS_SELF_NAMING):
        listed = _one_per_quantity(clause, _asked_nouns(clause, text))
        start = 0
        for index, (phrase, noun) in enumerate(listed):
            # From the last asked noun's end, so "the maximum height" keeps its "maximum".
            end = listed[index + 1][1].start() if index + 1 < len(listed) else len(clause)
            dimension = _dimension(phrase, text)
            if dimension is None:
                return ()
            tail = clause[noun.end() : end]
            separator = _SEPARATOR.search(tail)
            suffix = tail[: separator.start()] if separator else tail
            phrase_words = clause[start : noun.end()] + suffix
            found.append(Ask(clause[start:end], dimension, names_magnitude(phrase_words)))
            start = noun.end() + (separator.end() if separator else 0)
    return tuple(found)


# What lists a second quantity: "and", a comma, "as well as", a part label.
_SEPARATOR = re.compile(r",|;|\band\b|\bas\s+well\s+as\b|\(?\b[a-h]\)", re.IGNORECASE)
_MAGNITUDE = re.compile(r"\bmagnitude\b", re.IGNORECASE)


def names_magnitude(clause: str) -> bool:
    return _MAGNITUDE.search(clause) is not None


def _one_per_quantity(
    clause: str, listed: list[tuple[str, re.Match[str]]]
) -> list[tuple[str, re.Match[str]]]:
    """The asked nouns, one per quantity: two nouns with nothing listing them apart name
    one ("the kinetic friction force" is a force, not a friction and a force), the last
    noun its head."""
    merged: list[tuple[str, re.Match[str]]] = []
    for phrase, noun in listed:
        if merged and not _SEPARATOR.search(clause, merged[-1][1].end(), noun.start()):
            merged[-1] = (phrase, noun)
            continue
        merged.append((phrase, noun))
    return merged


def quantity_questions(text: str, limit: int) -> list[str]:
    """Read each noun in one list under its original verb, givens and conditions.

    Only the connector-checked quantity list changes. Keep what follows the
    final noun in every reading, including any extra conditions or values.
    """
    clause = ask_clause(text)
    if not clause or text.count(clause) != 1:
        return []
    # A modifier may belong to the law itself. Splitting only the recognized
    # heads left the last compound request attached to every other question.
    items = re.split(r",\s*(?:and\s+)?|(?<!\s)\s+and\s+", clause.strip(), flags=re.I)
    if 2 <= len(items) <= limit:
        names = [re.sub(r"^(?:the|its|their)\s+", "", item.strip().casefold()) for item in items]
        if all(n in _QUANTITIES or n in _COMPOUND_ASKS for n in names):
            before, _, after = text.partition(clause)
            return [f"{before} {item.strip()}{after}" for item in items]
    nouns = _one_per_quantity(clause, _asked_nouns(clause, text))
    if not 2 <= len(nouns) <= limit:
        return []
    parts: list[str] = []
    start = 0
    for _, noun in nouns:
        if parts:
            separator = _SEPARATOR.search(clause, start, noun.start())
            if separator is None:
                return []
            start = separator.end()
        parts.append(clause[start : noun.end()].strip())
        start = noun.end()
    before, _, after = text.partition(clause)
    return [f"{before} {part}{clause[start:]}{after}" for part in parts]


def asked_dimensions(text: str) -> tuple[str, ...]:
    """Dimensions of the asked quantities; empty unless every one is certain."""
    dimensions = [_dimension(phrase, text) for phrase in asked_phrases(text)]
    if None in dimensions:
        return ()
    return tuple(dict.fromkeys(dimension for dimension in dimensions if dimension is not None))


# An asked quantity over the whole change, not at one moment of it: "its average velocity".
# "Mean" is an average too ("its mean speed" of v = u + at answered the end speed, review of
# #3128); a root mean square is not.
AVERAGE = re.compile(r"\b(?:average|(?<!root[ -])mean)\b", re.IGNORECASE)
# The asked noun's adjectives: the words just before it ("the average braking force").
_ADJECTIVE_REACH = 3


def averaged_asks(text: str, clause: str | None = None) -> tuple[str | None, ...]:
    """The kinds of the asked quantities the question names an average (None for a kind
    not certain), in order; empty when it asks for none.

    ``clause`` is one asked part (a chain's ask); by default the last question's.
    """
    clause = ask_clause(text) if clause is None else clause
    if clause is None:
        return ()
    return tuple(
        _dimension(phrase, text)
        for phrase, noun in _asked_nouns(clause, text)
        if AVERAGE.search(" ".join(clause[: noun.start()].split()[-_ADJECTIVE_REACH:]))
    )


@dataclass(frozen=True, slots=True)
class AskedEnd:
    """The end of the change the asked quantity is at ("its starting speed"), and its kind."""

    role: Role
    dimension: str | None


def asked_end(text: str, clause: str | None = None) -> AskedEnd | None:
    """Which end of the change the question asks about: the first asked noun that names one.

    ``clause`` is one asked part (a chain's ask); by default the last question's.
    "What was its starting speed?" asks the initial end, "what is the new volume?" the
    final one, and "what is its speed?" names neither.
    """
    clause = ask_clause(text) if clause is None else clause
    if clause is None:
        return None
    for phrase, noun in _asked_nouns(clause, text):
        role = asked_role(clause, noun.start(), noun.end())
        if role is not None:
            return AskedEnd(role, _dimension(phrase, text))
    return None


def result_reading(unit: str) -> tuple[str, float, float] | None:
    """(dimension, scale, offset) of a solver's result unit; None when unreadable."""
    spelled = unit.strip()
    if not spelled or spelled == "%" or spelled.lower() in {"db", "decibel", "decibels"}:
        return _DIMENSIONLESS, 1.0, 0.0
    for reading in unit_readings(spelled):
        expression = reading.replace("·", "*").replace("^", "**")
        if expression in {"deg", "°"}:
            expression = "degree"
        if expression in {"D", "dioptre", "diopter", "dioptres", "diopters"}:
            expression = "1 / meter"
        if expression in {"Bq", "becquerel"}:
            # Pint counts decays; an activity is a rate, per second.
            expression = "1 / second"
        found = unit_dimension("radian" if expression == "rad" else expression)
        if found is not None:
            return found
    return None


def result_dimension(unit: str) -> str | None:
    """Dimension of a solver's result unit; None when it cannot be read."""
    reading = result_reading(unit)
    return None if reading is None else reading[0]


# "How much energy does it use in kWh?", "what is its speed in km/h".
_IN_UNIT = re.compile(r"\b(?:in|into)\s+(?:units?\s+of\s+)?", re.IGNORECASE)
# The unit ends its phrase: the clause ends, or a phrase about where or when
# follows it ("the gauge pressure in psi at a depth of 10 m").
_CLAUSE_END = re.compile(
    r"^\s*(?:[?.!,;)]|$)"
    r"|^\s+(?:at|for|when|after|before|during|on|from|below|above|under|inside|of|if)\b",
    re.IGNORECASE,
)


# "How many kWh does a 60 W bulb use": the unit counted is the one asked in.
_HOW_MANY = re.compile(r"\bhow\s+many\s+", re.IGNORECASE)


def _attached_unit(text: str, match: re.Match[str], unit: tuple[str, str]) -> bool:
    """A complete unit attached to its requested quantity survives trailing
    instructions and constants. Never take a prefix of a longer compound."""
    start = match.end()
    end = start + len(unit[0])
    if not re.match(r"\s+[^\W\d_]", text[end:]):
        return False
    run = unit_run(text, start, unit_at(text, start))
    if run is not None and run != unit[0]:
        return False
    before = text[: match.start()].rstrip()
    names = asked_phrases(before)
    if not names or not before.casefold().endswith(names[-1].casefold()):
        return False
    reading = result_reading(unit[1])
    return reading is not None and reading[0] == _dimension(names[-1], before)


def asked_unit(text: str) -> str | None:
    """The unit the question wants its answer in, as written; None when unsaid."""
    found: str | None = None
    for match in _HOW_MANY.finditer(text):
        unit = unit_at(text, match.end())
        reading = None if unit is None else unit_dimension(unit[1])
        # A count of things ("how many turns") asks for a number, not a unit,
        # and "how many moles" or "how many joules" is the SI answer already.
        if (
            unit is not None
            and reading is not None
            and reading[0] != _DIMENSIONLESS
            and not (reading[1] == 1.0 and reading[2] == 0.0)
        ):
            found = unit[0]
    for match in _IN_UNIT.finditer(text):
        unit = whole_unit(text, match.end())
        if unit is None:
            continue
        end = match.end() + len(unit[0]) + (1 if text[match.end() : match.end() + 1] == " " else 0)
        if _CLAUSE_END.match(text[end:]) or _attached_unit(text, match, unit):
            found = unit[1]
    return found
