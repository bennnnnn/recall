"""The quantities a question states, and a described value held to one of them.

A scene a reply describes is drawn from the question's own numbers. Each value it names,
with its unit, must be one the question states, of the kind the scene's part takes, each
used once. Every other quantity the question states must be one the scene can leave aside
(a slope's length beside the block on it), or the question is another situation than the
scene draws: a pushing force, a pulley's moment of inertia, a time the scene would contradict.
A quantity is a number with a unit, or a decimal a pure number may be (a coefficient, an
index); a bare whole number is no quantity ("Question 3", "2 significant figures").
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.core.readings import reading
from app.modules.physics.claims import read_claims
from app.modules.physics.extractors.cues import FROM_REST_RE
from app.modules.physics.extractors.surface_gravity import detect_gravity
from app.modules.physics.givens import PHYSICS_UNITS
from app.services.law_binding.ask import ASK_VERBS
from app.services.law_binding.fit import read_givens
from app.services.law_binding.givens import Given
from app.services.stem.latex_markup import without_markup
from app.services.text.number_text import count_word_pattern, fold_scientific, number_word_value

# A clause that sets a condition ("if the second starts 2 s later"), and a delay after a time.
# The clause must still be open at the time: "If it is dropped, how fast is it after 3 s?" asks.
_CONDITION_BEFORE = re.compile(
    r"\b(?:if|suppose|supposing|assum\w*|given\s+that|unless)\b[^,;:]*$", re.IGNORECASE
)
_CONDITION_AFTER = re.compile(r"\s*(?:later|earlier|before\b|ahead\b|head[- ]start|delay)", re.I)
# Where a sentence ends: a full stop not inside a number ("1.5").
_SENTENCE_END = re.compile(r"[.;?!](?!\d)")
# "the 5 kg mass": the noun after a value written straight after "the".
_RESTATED = re.compile(r"\bthe[ \t]+$", re.IGNORECASE)
_NOUN = re.compile(r"[ \t]*([a-z]{3,})", re.IGNORECASE)
_WORD = re.compile(r"[a-z]{3,}", re.IGNORECASE)
# A sentence that states a result for the student to reach ("Show that the vertical component
# is 12.5 m/s", "Explain why the horizontal component is 21.7 m/s"): its value is the
# answer to a part, never a given of the setup a scene must use.
_CLAIMED = re.compile(r"\b(?:show|verify|prove)\s+that\b|\bexplain\s+why\b", re.IGNORECASE)
# "m = 10 kg", "θ = 30°", "μₖ = 0.20": a value written as a symbol's, as a list of givens
# writes the values the words stated already.
_ASSIGNED = re.compile(r"(?<![\w.])[^\W\d_]{1,3}(?:_?[\w\u2080-\u209c]{1,2})?\s*=\s*$")
# The values a stated g takes: Earth's, as a school question rounds it.
_GRAVITY = (9.8, 9.81, 9.807, 9.80665, 10.0)


def _plain(text: str) -> str:
    """The text as the physics readers read it: markup off, "5.97 x 10^24" one number."""
    return fold_scientific(without_markup(text))


# Only a complete positive length assignment. The general solver still declines
# word quantities. Replacing the last word of "two point five metres" would invent 5 m.
_LENGTH_IN_WORDS = (
    rf"(?P<number>{count_word_pattern()})[ \t]+(?P<unit>(?:centi|milli|kilo)?met(?:er|re)s?)"
)
_STATED_LENGTH = re.compile(
    rf"\b(?:length\s+(?:is|of)|string\s+is|length\s*=)\s+{_LENGTH_IN_WORDS}"
    r"(?:\s+long\b|(?=\s*(?:[.!?;]|$)))",
    re.I,
)
_NAMED_LENGTH = re.compile(_LENGTH_IN_WORDS, re.I)


def _numeric_length(match: re.Match[str]) -> str:
    start, end = match.span("number")
    return (
        match.string[match.start() : start]
        + str(number_word_value(match["number"]))
        + match.string[end : match.end()]
    )


def dimension_of(sample: str) -> str | None:
    if not sample:
        return None
    read = read_givens(f"1 {sample}", PHYSICS_UNITS)
    return read[0].dimension if read else None


@dataclass
class Stated:
    """The quantities one question states, the ones a described scene used taken out."""

    text: str
    left: list[Given]
    taken: list[Given] = field(default_factory=list)

    @classmethod
    def of(cls, text: str) -> Stated:
        """The quantities ``text`` states. A value the student or someone else claims as a
        result ("my teacher says total is 18 Ω", "I got 19.8 m/s") is a value to check,
        never one of the setup's: three 6 Ω resistors in parallel beside a claimed 18 Ω
        were read as a fourth resistor, and "draw it" drew nothing (physics round,
        2026-12-17, T11 #10)."""
        plain = _STATED_LENGTH.sub(_numeric_length, _plain(text))
        claimed = [(claim.start, claim.end) for claim in read_claims(plain)]
        quantities = [
            given
            for given in read_givens(plain, PHYSICS_UNITS)
            if (given.dimension is not None or "." in plain[given.start : given.end])
            and not any(start <= given.start < end for start, end in claimed)
        ]
        return cls(plain, quantities)

    def take(self, written: str, sample: str) -> Given | None:
        """The stated quantity ``written`` names ("20 m/s", "0.25"), of the kind ``sample``'s
        unit is ("m/s"; "" for a pure number), taken so no other part uses it."""
        for given in self.equal_to(written, sample):
            self.left.remove(given)
            self.taken.append(given)
            return given
        return None

    def equal_to(self, written: str, sample: str) -> list[Given]:
        """Every stated quantity not yet taken that ``written`` names, of ``sample``'s kind, in
        the question's order: "20 m/s" twice when two cars travel at 20 m/s."""
        plain = _plain(written)
        if (named := _NAMED_LENGTH.fullmatch(plain)) is not None:
            plain = _numeric_length(named)
        read = list(read_givens(plain, PHYSICS_UNITS))
        if len(read) != 1:
            return []
        (value,) = read
        kind = dimension_of(sample)
        if value.dimension != kind:
            return []
        return [given for given in self.left if given.dimension == kind and _same(given, value)]

    def take_air(self) -> Given | None:
        """A stated index of 1.00, air's, which a refraction from air need not name."""
        for given in self.left:
            if given.dimension is None and math.isclose(given.value, 1.0):
                self.left.remove(given)
                self.taken.append(given)
                return given
        return None

    def take_gravity(self) -> Given | None:
        """A stated g, which every scene drawn under gravity takes: Earth's (9.8, 9.81 or
        10 m/s²), or the one the physics reader reads, by its label or its world ("On the
        Moon (g = 1.62 m/s²)", ``detect_gravity``)."""
        kind = dimension_of("m/s^2")
        values = (*_GRAVITY, detect_gravity(self.text))
        for given in self.left:
            value = given.si if given.si is not None else given.value
            if given.dimension == kind and any(math.isclose(value, g) for g in values):
                self.left.remove(given)
                self.taken.append(given)
                return given
        return None

    def leaves_out(self, tolerated: Sequence[str]) -> bool:
        """A stated quantity no part used, beyond the ones the scene can leave aside (one
        of each kind ``tolerated`` names: a slope's length, a bob's mass) and a time a
        sentence asks about ("How fast is it after 3 s?")."""
        spare = [dimension_of(sample) for sample in tolerated]
        time = dimension_of("s")
        for given in self.left:
            if self._restated(given) or _CLAIMED.search(self.sentence(given)):
                continue
            if self._listed_again(given) or self._at_rest(given):
                continue
            if given.dimension == time and self._asks(given) and not self._condition(given):
                continue
            if given.dimension in spare:
                spare.remove(given.dimension)
                continue
            return True
        return False

    def _listed_again(self, given: Given) -> bool:
        """``given`` is a symbol's value in a list of givens ("Mass: m = 10 kg") that a part
        took where the words stated it ("A block of mass 10 kg"): one value, written twice."""
        before = self.text[max(0, given.start - 12) : given.start]
        listed = _ASSIGNED.search(before) is not None
        # The same quantity, of the same kind: "t = 2 s" is never the 2 kg said again.
        return listed and any(
            used.dimension == given.dimension and _same(used, given) for used in self.taken
        )

    def _at_rest(self, given: Given) -> bool:
        """A starting speed of 0 beside words that start the body from rest ("released from
        rest ... u = 0 m/s"): the scenes that start from rest draw it."""
        return (
            given.dimension == dimension_of("m/s")
            and given.value == 0
            and starts_from_rest(self.text)
        )

    def restated(self, given: Given) -> bool:
        """``given`` names again a value one of the scene's parts took ("the 8 N force")."""
        return self._restated(given)

    def _restated(self, given: Given) -> bool:
        """ "the speed of the 5 kg mass": a value straight after "the", followed by the noun
        the same value's first statement names ("masses of 3 kg and 5 kg", "a 5 kg mass"),
        is a body the scene already holds. "over the 2 kg pulley" beside "masses of 2 kg
        and 4 kg" is another body."""
        if not _RESTATED.search(self.text[max(0, given.start - 6) : given.start]):
            return False
        noun = _NOUN.match(self.text, self.after_at(given))
        if noun is None:
            return False
        name = noun.group(1).lower()
        for used in self.taken:
            if not _same(used, given):
                continue
            # The words naming the first statement: just before it, or just after its unit.
            beside = self.text[max(0, used.start - 20) : used.start]
            beside += " " + self.text[self.after_at(used) : self.after_at(used) + 12]
            if any(_one_noun(word.lower(), name) for word in _WORD.findall(beside)):
                return True
        return False

    def after_at(self, given: Given) -> int:
        """Where the words after ``given``'s unit start."""
        at = self.text.find(given.unit, given.end) if given.unit else -1
        return given.end if at < 0 or at > given.end + 2 else at + len(given.unit)

    def asks(self, given: Given) -> bool:
        """``given`` is in a sentence that asks about it (``_asks``)."""
        return self._asks(given)

    def _asks(self, given: Given) -> bool:
        """``given`` is in a sentence that asks ("How fast is it after 3 s?"): a time the
        question asks about, never one it states ("it lands 4 s later")."""
        start = max((m.end() for m in _SENTENCE_END.finditer(self.text, 0, given.start)), default=0)
        end_match = _SENTENCE_END.search(self.text, given.end)
        asked = end_match is not None and end_match.group() == "?"
        return asked or ASK_VERBS.search(self.text[start : given.start]) is not None

    def _condition(self, given: Given) -> bool:
        """``given`` sets a condition of the asked situation rather than a time asked about:
        "where do they meet if the second starts 2 s later?" is a delay the scene must take,
        and a picture without it is another motion."""
        sentence_start = max(
            (m.end() for m in _SENTENCE_END.finditer(self.text, 0, given.start)), default=0
        )
        before = self.text[sentence_start : given.start]
        return (
            _CONDITION_BEFORE.search(before) is not None
            or _CONDITION_AFTER.match(self.text, given.end) is not None
        )

    def sentence(self, given: Given) -> str:
        """The sentence ``given`` is written in."""
        start = max((m.end() for m in _SENTENCE_END.finditer(self.text, 0, given.start)), default=0)
        end_match = _SENTENCE_END.search(self.text, given.end)
        return self.text[start : end_match.start() if end_match else len(self.text)]


def starts_from_rest(text: str) -> bool:
    """The words start the body from rest ("released from rest", "Both masses start from
    rest")."""
    return FROM_REST_RE.search(_plain(text)) is not None


# A body let go with no speed of its own: "is dropped from 20 m", "released from a bridge".
_LET_GO = re.compile(r"\b(?:dropped|released|let\s+go)\b", re.IGNORECASE)


def released_from_rest(text: str) -> bool:
    """The body starts from rest (``starts_from_rest``) or is let go ("dropped"): the one
    reader of a release, for the drawn drop and the solve's drop alike."""
    return starts_from_rest(text) or _LET_GO.search(_plain(text)) is not None


def _one_noun(word: str, name: str) -> bool:
    """ "masses" and "mass", "balls" and "ball": one noun, singular or plural."""
    return word == name or word in (f"{name}s", f"{name}es") or name in (f"{word}s", f"{word}es")


def _same(one: Given, other: Given) -> bool:
    if one.si is None or other.si is None:
        return one.si is None and other.si is None and math.isclose(one.value, other.value)
    return math.isclose(one.si, other.si, rel_tol=1e-9)


def stated_texts(texts: Sequence[str]) -> Stated:
    """The quantities of the problem the picture is of: the first text, which is the
    user's message or, on a follow-up ("draw it", "now with 25 m/s"), the problem the
    turn's follow-up resolution points to (``StreamContext.followup_problem``)."""
    return Stated.of(texts[0] if texts else "")


@reading(declined=False)
def states_quantities(text: str) -> bool:
    """The message states a quantity with a unit the physics readers read. A reading: the
    turn reads it in the pool with its message (``PhysicsSubject.reads``)."""
    return any(given.dimension is not None for given in Stated.of(text).left)
