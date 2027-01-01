"""Every quantity a physics question asks for, each by a catalog law, laws chained.

"A ball is thrown straight up at 15 m/s. How high does it go and how long till it comes
back down?" asks for a height and a time; "a car going 72 km/h stops in 4 s, what's the
deceleration and how far does it go" for an acceleration and a distance. One law answered
one of each and the model wrote the rest unchecked (live, 2026-11-03). The shared chain
(``services/law_binding/chain``) answers every ask in turn from the stated values and the
values earlier laws worked out; this module brings physics' laws and solver to it, checks
over the whole chain that every stated value was used, and writes one verified part per
ask, a value another part needed shown in that part's working.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from dataclasses import replace

from app.core.config import Settings
from app.modules.physics.accounting import competing_given_of
from app.modules.physics.ask import Ask, asks, has_ask, result_reading
from app.modules.physics.asked_end_check import answers_the_other_end, asks_a_part_of
from app.modules.physics.binding import (
    PHYSICS_SUBJECT,
    asks_another_thing,
    bindable_of_kind,
    drop_unit_request,
    named_laws,
)
from app.modules.physics.block import build_verified_physics_block
from app.modules.physics.counted import accounts_for_counted_items
from app.modules.physics.display import si_symbol
from app.modules.physics.extract import read_physics_request
from app.modules.physics.givens import PHYSICS_UNITS
from app.modules.physics.law_range import holds_its_range
from app.modules.physics.motion import read_motion
from app.modules.physics.parts import asks_count
from app.modules.physics.request import PhysicsRequest, complete_physics_intent
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solver import solve_physics
from app.modules.physics.split_parts import changes_the_situation, joined_parts, part_working
from app.services.law_binding.chain import Asked, Step, chain
from app.services.law_binding.fit import Fit, read_question
from app.services.solving import NoSuchCaseError, PhysicsPartWorking, VerifiedPhysicsBlock

logger = logging.getLogger(__name__)

# A paste full of numbers is not one question's givens (as in the binder).
_MAX_GIVENS = 16


def solve_chain(text: str, settings: Settings) -> VerifiedPhysicsBlock | None:
    """One verified block answering every quantity ``text`` asks for, or None."""
    request = read_physics_request(text)
    if request is None or request.collision is not None or not has_ask(request.text):
        return None
    source = drop_unit_request(request.text)
    asked = asks(source)
    if (
        not asked
        or asks_another_thing(source)
        or any(changes_the_situation(ask.words) for ask in asked)
    ):
        return None
    # A part asked without a question word ("b) The power developed") is still asked:
    # answering fewer parts than the question has left the rest to the model.
    if len(asked) < asks_count(source):
        return None
    question = read_question(source, asked[0].words, PHYSICS_UNITS, max_givens=_MAX_GIVENS)
    if question is None:
        return None
    steps = chain(
        question,
        [Asked(ask.words, ask.dimension) for ask in asked],
        PHYSICS_SUBJECT,
        named=lambda words: named_laws(source, words),
        of_kind=bindable_of_kind,
        solve=lambda filled, ask: _solved_value(filled, ask, request),
    )
    if steps is None:
        return None
    intents = [_intent(step.fit, step.answers, asked, request) for step in steps]
    if None in intents:
        return None
    chained = [intent for intent in intents if intent is not None]
    # One law may use some stated values and the next the rest; each must be used.
    if competing_given_of(chained, request.text) is not None:
        return None
    if not all(accounts_for_counted_items(intent, request.text) for intent in chained):
        return None
    return _block(steps, chained, asked, source, settings)


# What the laws the chain tried said does not happen (``NoSuchCaseError``), when asked.
_NO_CASE: ContextVar[list[str] | None] = ContextVar("physics_chain_no_case", default=None)


def chain_without_a_case(text: str, settings: Settings) -> str | None:
    """What the law the chain reads ``text`` by says does not happen: "a string can only
    pull, so it goes slack" for a negative tension at the top of a vertical circle. The
    chain is how such a question is read ("At the top its speed is 2 m/s. Find the tension
    at the top."), and it declines the law; this says why (``out_of_range``)."""
    cases: list[str] = []
    token = _NO_CASE.set(cases)
    try:
        found = solve_chain(text, settings)
    finally:
        _NO_CASE.reset(token)
    return cases[0] if cases and found is None else None


def _brakes_forwards_while_moving_back(filled: Fit, text: str) -> bool:
    """A braking rate the binder wrote as negative, on a body already moving the negative way:
    that sign would speed it up. The direct reader signs it against the motion, so what it
    declined ("at -12 m/s, brakes at 3 m/s², after 30 m": it stops at 24 m) stays declined."""
    u, a = filled.params.get("u"), filled.params.get("a")
    if filled.spec.kind != "suvat" or u is None or a is None or u >= 0 or a >= 0:
        return False
    motion = read_motion(text)
    return motion.brakes and not motion.speeds_up


def _intent(
    filled: Fit, answers: int | None, asked: tuple[Ask, ...], request: PhysicsRequest
) -> PhysicsIntent | None:
    if _brakes_forwards_while_moving_back(filled, request.text):
        return None
    try:
        # The catalog's kind is a str; the model validates it against its Literal.
        intent = PhysicsIntent.model_validate(
            {
                "kind": filled.spec.kind,
                "physics_op": filled.spec.id,
                "physics_params": dict(filled.params),
                "physics_units": dict(filled.units),
            }
        )
    except ValueError:
        return None
    if answers is not None and answers_the_other_end(intent, request.text, asked[answers].words):
        # "Hits the ground at 25 m/s … its initial speed?": the impact law took 25 m/s as v₀.
        return None
    if asks_a_part_of(intent, request.text):
        # "The combination has 2 D; one lens is 5 D: the other?" is no sum of the two.
        return None
    own = () if answers is None else (asked[answers].dimension,)
    return complete_physics_intent(intent, request, step_of=own)


def _solved_value(filled: Fit, ask: Asked, request: PhysicsRequest) -> tuple[float, str] | None:
    """The law's result in SI, for the next law and for comparing two routes."""
    intent = _intent(filled, None, (), request)
    if intent is None or filled.spec.binding is None or not holds_its_range(filled.spec, intent):
        return None
    try:
        result = solve_physics(intent)
    except NoSuchCaseError as found:
        cases = _NO_CASE.get()
        if cases is not None:
            cases.append(str(found))
        return None
    except Exception:
        logger.info("chained physics law declined: %s", filled.spec.id, exc_info=True)
        return None
    if len(result.quantities) != 1:
        return None
    quantity = result.quantities[0]
    reading = result_reading(quantity.unit)
    si = filled.spec.binding.result[0]
    if reading is None or (ask.dimension and reading[0] != ask.dimension):
        return None
    return quantity.value * reading[1] + reading[2], si_symbol(si)


def _block(
    steps: tuple[Step, ...],
    intents: list[PhysicsIntent],
    asked: tuple[Ask, ...],
    source: str,
    settings: Settings,
) -> VerifiedPhysicsBlock | None:
    """One part per ask; a value a part needed first is worked out in that part."""
    blocks: list[VerifiedPhysicsBlock] = []
    workings: list[PhysicsPartWorking] = []
    before: list[VerifiedPhysicsBlock] = []
    for step, intent in zip(steps, intents, strict=True):
        if step.answers is not None and asked[step.answers].magnitude:
            intent = intent.model_copy(update={"answer_magnitude": True})
        try:
            built = build_verified_physics_block(intent, settings)
        except Exception:
            logger.info("chained physics block declined: %s", intent.physics_op, exc_info=True)
            return None
        if built is None:
            return None
        block = built
        if step.answers is None:
            before.append(block)
            continue
        working = part_working(block, asked[step.answers].words, source)
        if working is None:
            return None
        if before:
            working = _with_steps_before(working, before)
            # The value worked out first is the reply's to explain, not a given.
            block = replace(
                block,
                text="\n\n".join([*(earlier.text for earlier in before), block.text]),
                allow_direct=False,
            )
            before = []
        blocks.append(block)
        workings.append(working)
    if not blocks:
        return None
    if len(blocks) == 1:
        only, working = blocks[0], workings[0]
        return replace(
            only,
            physics_formulas=working.formulas,
            physics_substitutions=working.substitutions,
        )
    return joined_parts(blocks, workings)


def _with_steps_before(
    working: PhysicsPartWorking, before: list[VerifiedPhysicsBlock]
) -> PhysicsPartWorking:
    formulas = tuple(row for block in before for row in block.physics_formulas)
    rows = tuple(row for block in before for row in block.physics_substitutions)
    return PhysicsPartWorking(
        op=working.op,
        symbol=working.symbol,
        title=working.title,
        formulas=formulas + working.formulas,
        substitutions=rows + working.substitutions,
        answer=working.answer,
        display_answer=working.display_answer,
        answer_values=working.answer_values,
        answer_units=working.answer_units,
        comparison_values=working.comparison_values,
    )
