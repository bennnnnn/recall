"""Whether the one force a question states is the whole net force on its body.

F = ma, m = F/a and a = F/m read a stated force as all the force there is. Beside a weight,
a lift's floor, friction that acts, a slope, a spring or a pull up against gravity it is not:
"60 N with μ = 0.2 gives 1 m/s²" was a 60 kg box for 20.3 kg, and a scale in a lift read
708.6 N was 354 kg for 60 kg (review 2026-11-12). A force the question calls the net one
("a net force of 20 N on a cart on a ramp") is all of it, whatever else acts.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import pairwise

from app.modules.physics.ask_words import quantity_names_for_unit
from app.modules.physics.extractors.cues import COEFFICIENT_BETWEEN, COEFFICIENT_LEADS
from app.modules.physics.force_mentions import NOT_PULLING, air_resistance_stated, force_set_aside
from app.modules.turn_reading.see_request import asks_to_see, asks_to_see_moving
from app.services.law_binding.ask import ASK_VERBS, ask_clause
from app.services.law_binding.words import word_pattern

# A lift or an elevator: its floor or scale pushes with m(g ± a), so a reading there is
# neither the weight mg nor the net force ma (``lift_normal_force``). "Reads 708.6 N
# accelerating up at 2 m/s²" was m = F/a = 354 kg, and an apparent weight over that
# 2 m/s² as g the same, for 60 kg.
LIFT = ("elevator", "lift")
# The marker the binder's excludes read (``binding._with_markers``).
NOT_NET_FORCE_MARKER = "notnetforce"
# The marker for a lift the body rides in, which the weight's laws exclude.
IN_A_LIFT_MARKER = "inalift"
# The car, not the verb: an elevator, or "lift" in a noun phrase ("the lift", "in a
# stationary lift", "a 1000 kg lift accelerates") that no object follows. "A crane lifts a
# 200 kg crate" and "the workers lift the box" still weigh mg; read as a word prefix,
# "lifts" set the weight aside and the question declined.
_LIFT_CAR = re.compile(
    r"\belevator"
    r"|\b(?:a|an|the|this|its|his|her|their|our|my|same|in|inside|into)\s+"
    r"(?:[\w.\-]+\s+){0,3}?lifts?\b"
    r"(?!\s+(?:(?:a|an|the|it|them|him|her|his|their|its|up)\b|\d))"
)
# Forces that share the net force with one stated beside them.
_OTHER_FORCES = (
    "weigh",
    *LIFT,
    "frictional",
    "friction force",
    "force of friction",
    "with friction",
    "against friction",
    "rough",
    # A force up against gravity is m(g + a), not ma.
    "upward",
    "vertical",
    "raise",
    "raising",
    "hoist",
    "rocket",
    "launch",
    "normal force",
    "incline",
    "ramp",
    "slope",
    "pulley",
    "spring",
    "centripetal",
    "buoyan",
)
# The words above that name a friction, which the question may set aside ("frictional forces can
# be ignored"); the others place the body or push on it, whatever is neglected beside them.
_FRICTION_WORDS = frozenset(
    {"frictional", "friction force", "force of friction", "with friction", "against friction"}
)
_NET_FORCE = re.compile(r"\b(?:net|resultant|unbalanced)\s+force\b")
# A coefficient of friction said as one: "μ = 0.2", "μk = 0.3", "a coefficient of kinetic
# friction of 0.3", "friction coefficient 0.25". A bare "coefficient of 0.47" may be a drag
# coefficient, and "5 μC" is a charge. Each run of space is read once (possessive): split
# between the \s* either side of an optional mark, "mu" and a run of spaces took quadratic time.
_STATED_MU_RE = re.compile(
    rf"(?:coefficient\s+of\s+(?:kinetic\s+|static\s+)?friction{COEFFICIENT_BETWEEN}"
    r"|friction\s+coefficient|(?:\bmu|\u03bc)(?:\s*+_?\s*+[ks\u2096\u209b])?)"
    rf"{COEFFICIENT_LEADS}(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def friction_coefficients(text: str) -> tuple[tuple[int, float], ...]:
    """Each coefficient of friction the question states: where its number starts, and it."""
    return tuple((match.start(1), float(match.group(1))) for match in _STATED_MU_RE.finditer(text))


def states_net_force(lower: str) -> bool:
    """The question gives a force as the net one, outside what it asks."""
    clause = ask_clause(lower)
    asked_at = len(lower) if clause is None else lower.rfind(clause)
    asked_at = len(lower) if asked_at < 0 else asked_at
    return _NET_FORCE.search(lower, 0, asked_at) is not None


def friction_acts(lower: str) -> bool:
    """A coefficient of friction above zero is stated: μ = 0 says none acts."""
    return any(value > 0 for _start, value in friction_coefficients(lower))


def in_a_lift(lower: str) -> bool:
    """The body rides in a lift or an elevator, whose floor pushes with m(g ± a)."""
    return _LIFT_CAR.search(lower) is not None


# The kinds of force a question names: a tension, a thrust, a friction. "Force" alone names
# none: it is the one measured, said again ("the applied force acts for 3 s").
_KINDS = sorted(set(quantity_names_for_unit("newton")) - {"force", "forces"}, key=len, reverse=True)
_FORCE_KIND = re.compile(
    rf"\b(?P<kind>{'|'.join(map(re.escape, _KINDS))})\b{NOT_PULLING}(?:[ -]+forces?\b)?"
)
_PLAIN_FORCE = re.compile(r"\bforces?\b")
# A force said to be another one: by its own word, or by what makes it ("the force of the
# wind"), never by what it acts on or how big it is ("a force of 12 N", "on the cart").
_ANOTHER_FORCE = re.compile(
    r"\b(?:another|second|other|opposing|opposite|resistive|resisting|retarding)"
    r"\s+(?:[a-z]+\s+)?forces?\b"
    r"|\bforces?\s+(?:of|from|due\s+to|exerted\s+by)\s+(?:the\s+|a\s+|an\s+)?(?=[a-z])"
    r"(?!(?:constant\s+)?magnitude\b|size\b|gravity\b|same\b)"
)
# "The tension acts for 3 s": a kind already measured, never "an engine supplies thrust".
_THE_SAME = re.compile(r"\b(?:the|this|that|its|the\s+same)\s+$")
_FORCE_VALUE = re.compile(r"\d\s*(?:[mk]?n|(?:milli|kilo)?newtons?)\b(?!\s*/)")
# The size beside a force called another: "a 5 N opposing force", "an opposing force of 5 N".
_SIZE_BEFORE = re.compile(r"\d\s*(?:[mk]?n|(?:milli|kilo)?newtons?)\s+(?:[a-z]+\s+)?$")
_SIZE_AFTER = re.compile(r"\s*(?:of|is|equals|=|:)?\s*(?:magnitude\s+)?(?=\d)")
# A force the question only wonders about: "How would air resistance change the answer?".
_WONDERED = re.compile(r"\b(?:how|why)\s+(?:would|will|might|could|does|do)\s+(?:the\s+|any\s+)?$")
# What an ask says about the setup: "Find its final speed if friction acts".
_CONDITION = re.compile(r"\b(?:if|when|while|assuming|given\s+that)\b")
_STATEMENT = re.compile(r"[;!?\n]|\.(?=\s|$)")
_CLAUSE = re.compile(r"[,;]|\b(?:while|but|and|whereas)\b")


def _setups(lower: str) -> Iterator[str]:
    """What each sentence states, before its question or as a condition on it, and never a
    request to draw."""
    for statement in _STATEMENT.split(lower):
        ask = ASK_VERBS.search(statement)
        condition = _CONDITION.search(statement, ask.end()) if ask else None
        setup = statement[: ask.start()] if ask else statement
        setup += statement[condition.start() :] if condition else ""
        if _FORCE_VALUE.search(setup) or not (asks_to_see(setup) or asks_to_see_moving(setup)):
            yield setup


_ANY_FORCE = re.compile(
    rf"\b(?:{'|'.join(map(re.escape, _KINDS))}|forces?)\b{NOT_PULLING}(?:[ -]+forces?\b)?"
)
_GRAVITY_ALONE = re.compile(r"weight\b|forces?\s+of\s+gravity\b")
_FIELD = re.compile(r"\b(?:electric|magnetic)\s+field\b")


def more_than_gravity(lower: str) -> bool:
    """The setup names a force or a field beside gravity, with or without its size. A field
    is the setting wherever it stands ("animate its fall in an electric field"); a force in
    the request to draw may be only an arrow to label."""
    return _FIELD.search(lower) is not None or any(
        not _GRAVITY_ALONE.match(setup, name.start()) and not force_set_aside(setup, name)
        for setup in _setups(lower)
        for name in _ANY_FORCE.finditer(setup)
    )


def _an_unsized_other(clause: str, sizes: int, named: int) -> bool:
    """``clause`` calls a force another and gives it no size: it names more forces than it
    sizes, and the size is not beside that one."""
    return any(
        not sizes
        or (
            named > sizes
            and not _SIZE_BEFORE.search(clause, 0, other.start())
            and not _SIZE_AFTER.match(clause, other.end())
        )
        for other in _ANOTHER_FORCE.finditer(clause)
    )


def _another_force(lower: str) -> bool:
    """A force beside the one measured: a kind the question names and gives no size, or one
    it calls another. Set aside is read on the whole statement ("neglect friction and air
    resistance"); a later mention of a measured kind is that force again."""
    if not _FORCE_VALUE.search(lower):
        return False
    measured: set[str] = set()
    unsized: list[tuple[str, bool]] = []
    for setup in _setups(lower):
        named = [
            m
            for m in _FORCE_KIND.finditer(setup)
            if not force_set_aside(setup, m) and not _WONDERED.search(setup, 0, m.start())
        ]
        edges = [0, *(c.start() for c in _CLAUSE.finditer(setup)), len(setup)]
        for start, end in pairwise(edges):
            clause = setup[start:end]
            sizes = len(_FORCE_VALUE.findall(clause))
            # "A 12 N force against friction": the size is the plain force's.
            plains = len(_PLAIN_FORCE.findall(_FORCE_KIND.sub("", clause)))
            plain = plains > 0
            kinds = [m for m in named if start <= m.start() < end]
            if _an_unsized_other(clause, sizes, plains + len(kinds)):
                return True
            bound = max(0, sizes - plain)
            measured.update(m["kind"] for m in kinds[:bound])
            unsized += [
                (m["kind"], bool(_THE_SAME.search(setup, 0, m.start()))) for m in kinds[bound:]
            ]
    return any(kind not in measured or not same for kind, same in unsized)


def _acts(word: str, lower: str) -> bool:
    return any(
        word not in _FRICTION_WORDS or not force_set_aside(lower, mention)
        for mention in word_pattern(word).finditer(lower)
    )


def others_share_the_force(lower: str) -> bool:
    """Another force acts on the body beside the one stated, which is not called the net
    force."""
    if states_net_force(lower):
        return False
    return (
        friction_acts(lower)
        or air_resistance_stated(lower)
        or _another_force(lower)
        or any(_acts(word, lower) for word in _OTHER_FORCES)
    )
