"""Stable public facade for physics detection and extraction."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import TYPE_CHECKING

from app.core.readings import reading
from app.modules.physics.numbers import fold_lost_powers, fold_written_mu_0
from app.modules.physics.question_split import reads_in_parts
from app.modules.physics.registry import (
    PHYSICS_CUE_RES,
    PHYSICS_CUES,
    PHYSICS_EXTRACTORS,
    has_supported_physics_cue,
)
from app.modules.physics.schemas import PhysicsIntent
from app.services.stem.latex_markup import without_markup
from app.services.stem.symbolic_text import (
    _MAX_PHYSICS_REQUEST,
    _MAX_SUBJECT_TEXT,
    normalize_symbolic_request,
)
from app.services.text.bare_celsius import with_celsius_marked
from app.services.text.number_text import fold_scientific
from app.services.text.text_normalize import cap_text_head_tail

if TYPE_CHECKING:
    from app.modules.physics.request import PhysicsRequest

__all__ = [
    "PHYSICS_CUES",
    "PHYSICS_CUE_RES",
    "PHYSICS_EXTRACTORS",
    "extract_physics_intent",
    "has_supported_physics_cue",
    "needs_physics",
]

_DIGIT_FREE_PHYSICS_RE = re.compile(
    r"\b(?:escape velocity|escape speed|orbital velocity|orbital speed|"
    r"surface gravity|gravitational field strength|hawking temperature|"
    r"hawking power|hawking luminosity|acceleration due to gravity|"
    r"gravitational acceleration)\b"
    r"[^.?!]{0,60}?\b(?:earth|moon|mars|jupiter|sun)\b"
    r"|\b(?:earth|moon|mars|jupiter|sun)\b[^.?!]{0,60}?"
    r"\b(?:escape velocity|escape speed|orbital velocity|orbital speed|"
    r"surface gravity|gravitational field strength|hawking temperature|"
    r"hawking power|hawking luminosity|acceleration due to gravity|"
    r"gravitational acceleration)\b"
    r"|\bpair[- ]production\b[^.?!]{0,80}?\b(?:electron|proton|neutron|positron)\b"
    r"|\b(?:electron|proton|neutron|positron)\b[^.?!]{0,80}?\bpair[- ]production\b",
    re.IGNORECASE,
)

# Recognized as physics, then left unverified. Closed school templates that
# now have a solver stay off this list, including Kirchhoff, Gauss, Faraday,
# inductors, RL, AC, Poiseuille, the quantum oscillator's levels and the
# Rydberg formula.
_ADVANCED_PHYSICS_RE = re.compile(
    r"\b(?:schr[oö]dinger|hamilton(?:ian|'s equations?)?|lagrang(?:ian|e)|"
    r"maxwell(?:'s)? equations?|general relativity|schwarzschild|"
    r"quantum harmonic oscillator|wave ?function|probability density|"
    r"diffraction grating|capillary rise|transformer|nuclear reaction|"
    r"binding energy|mass defect|rydberg|blackbody distribution|"
    r"planck(?:'s)? distribution|gear ratio)\b",
    re.IGNORECASE,
)


# A reminder or a to-do that names a battery or a bulb: "remind me to buy a 9V
# battery tomorrow" is an errand, not a circuit. "remind me how ..." still asks.
_ERRAND_RE = re.compile(
    r"^\s*(?:(?:please|hey|ok|okay|can\s+you|could\s+you)[\s,]+)*"
    r"(?:remind\s+me\s+(?:to|at|on|in|tomorrow|tonight|about|later|every|this|next)\b"
    r"|set\s+(?:a|an|me\s+a)\s+(?:reminder|alarm|timer)\b"
    r"|add\b[^.?!\n]{0,80}\bto\s+(?:my\s+)?(?:(?:to-?do|todo|shopping|grocery)\s*)?list\b"
    r"|(?:don'?t|do\s+not)\s+let\s+me\s+forget\b)",
    re.IGNORECASE,
)

# "What if it's dropped from 80 m?": a hypothetical that continues a thread.
_HYPOTHETICAL_RE = re.compile(
    r"\s*(?:(?:and|but|so|ok|okay)\s+)?(?:what\s+(?:if|about)|how\s+about|suppose|imagine)\b",
    re.IGNORECASE,
)

# A supplied nuclear mass is a chemistry mass-defect calculation. A bare
# ``mass =`` is not that mass, so those words stay on the unverified physics path.
_SUPPLIED_NUCLEAR_MASS_RE = re.compile(
    r"\b(?:mass defect|binding energy)\b[\s\S]{0,80}\bnuclear mass\s*=\s*-?(?:\d|\.\d)",
    re.IGNORECASE,
)


# Detection reads the head and tail of a long message, where the question sits
# in a paste. It runs on every chat turn, so its cost must not grow with the
# paste; the extractors still read the whole request, up to their own cap.
_DETECTION_WINDOW = 4_000

# Detection and extraction are pure functions of the text, and one chat turn
# asks both questions of the same line from turn prep, routing, the prompt
# builder, and the direct reply. Each turn pays once.
_CACHE_SIZE = 128


def _named_symbol_request(text: str) -> str | None:
    """``F = 20 N, m = 5 kg, find a`` as the named question the binder reads."""
    from app.modules.physics.symbol_givens import named_symbol_request

    return named_symbol_request(text, lambda request: _extract_physics_intent(request) is not None)


@reading(declined=False)
@lru_cache(maxsize=_CACHE_SIZE)
def needs_physics(text: str) -> bool:
    """True for a verified template or an unmistakable physics-only request."""
    from app.modules.physics.symbolic.request import is_symbolic_physics_request

    if is_symbolic_physics_request(text):
        return True
    # A question pasted in LaTeX is read as its plain text: "\\(12.0 \\text{ V}\\)" is 12.0 V.
    text = without_markup(text)
    if _ERRAND_RE.search(text) is not None:
        return False
    from app.modules.physics.force_pictures import force_picture

    # "Draw the forces on a hanging mass" has no number and is physics all the same. A
    # ladder's picture is drawn on a turn read as physics, and makes none (review of #3125).
    if force_picture(text, ladders=False) is not None:
        return True
    if _named_symbol_request(text) is not None:
        return True
    normalized = normalize_symbolic_request(
        fold_lost_powers(fold_scientific(text)), limit=_MAX_SUBJECT_TEXT
    )
    if not normalized:
        return False
    from app.modules.physics.numbers import normalize_physics_units

    # The spellings the extractors read: "m per s squared", "accelaration".
    cleaned = normalize_physics_units(cap_text_head_tail(normalized, _DETECTION_WINDOW))
    if _SUPPLIED_NUCLEAR_MASS_RE.search(cleaned) is not None:
        return False
    if _ADVANCED_PHYSICS_RE.search(cleaned) is not None:
        return True
    from app.modules.physics.extractors.drag import closed_drag_request

    if closed_drag_request(cleaned):
        return True
    if not any(char.isdigit() for char in cleaned):
        return _DIGIT_FREE_PHYSICS_RE.search(cleaned) is not None
    if has_supported_physics_cue(cleaned):
        return True
    # The catalog is a cue too: a question that states one law's inputs and
    # asks for its result exactly ("the weight of a 70 kg person") is physics, and
    # so is one that states its result and asks an input ("a density of 0.789 g/mL:
    # what volume does 50 g take up?").
    from app.modules.physics.binding import bind_physics_intent, bind_solved_for

    if bind_physics_intent(cleaned) is not None or bind_solved_for(cleaned) is not None:
        return True
    # So is a complete reading of a trip in two stages, a chase, or two legs at
    # right angles, which no single law fits.
    from app.modules.physics.extractors.relative_motion import (
        extract_chase_intent,
        extract_legs_intent,
    )
    from app.modules.physics.extractors.two_stage import extract_two_stage_intent

    if any(
        reader(cleaned) is not None
        for reader in (extract_two_stage_intent, extract_chase_intent, extract_legs_intent)
    ):
        return True
    # A question in lettered parts whose parts a law reads, though the whole is read by none.
    return reads_in_parts(cleaned)


def extract_physics_intent(text: str) -> PhysicsIntent | None:
    """Extract one complete physics request without entering math dispatch.

    Callers get their own copy, so none can change what the next one reads.
    """
    intent = _extract_physics_intent(text)
    return None if intent is None else intent.model_copy(deep=True)


def kept_physics_intent(text: str) -> PhysicsIntent | None:
    """The intent this turn already read in ``text``, never read here: None when it read none
    or did not read it (``core.readings.kept_reading``)."""
    from app.core.readings import kept_reading

    return kept_reading(_extract_physics_intent, text)


def _answers_another_kind(intent: PhysicsIntent) -> bool:
    """An extractor's law whose catalog result is not what the question asks.

    "A 2 kW kettle heats 1.5 kg of water from 20 °C to 100 °C. How long?"
    names Q = mcΔT's values, and the heat it gives is not a time; the block
    would refuse it, and the law that answers (t = mcΔT/P) was never tried.
    Only a law whose binding states its result is checked here.
    """
    from app.modules.physics.catalog import formula_spec
    from app.services.law_binding.units import dimension_of

    spec = formula_spec(intent.physics_op or "")
    # A law that solves for any of its quantities, or a list of asked parts,
    # is checked by the block, which knows each result.
    if (
        spec is None
        or spec.binding is None
        or spec.solve_for
        or len(intent.asked) != 1
        or intent.requested_ops
    ):
        return False
    produced = {dimension_of(unit) for unit in spec.binding.result}
    return not set(intent.asked) <= produced


def read_physics_request(text: str) -> PhysicsRequest | None:
    """The question as every reader reads it, or None when it is empty or refused.

    A side question about another body is not the main question's setting ("Would it be
    different on Mars?"), and a student's own result is never a given ("I got 19.8
    m/s"). Both are read out before anything binds a value, and so is a top the motion is
    said to reach beside the launch that decides it (``stated_peak``): a check, no given.
    """
    from app.modules.physics.bodies import main_question
    from app.modules.physics.claims import question_without_claims
    from app.modules.physics.request import prepare_physics_request

    # A bare C that reads as a temperature is °C (``bare_celsius``, the owner's rule).
    text = with_celsius_marked(without_markup(text))
    named = _named_symbol_request(text)
    if named is not None:
        text = named
    cleaned = normalize_symbolic_request(
        fold_written_mu_0(fold_lost_powers(fold_scientific(text))), limit=_MAX_PHYSICS_REQUEST
    )
    if not cleaned:
        return None
    from app.modules.physics.stated_peak import without_redundant_peaks

    question = without_redundant_peaks(question_without_claims(main_question(cleaned)))
    request = prepare_physics_request(question)
    return None if request.rejected else request


@reading(declined=None)
@lru_cache(maxsize=_CACHE_SIZE)
def _extract_physics_intent(text: str) -> PhysicsIntent | None:
    """The question's intent, marked ``shown`` when it asks to see the motion, with the
    bodies it sends off together (``side_by_side``)."""
    from app.modules.physics.ask import without_a_closing_look
    from app.modules.physics.side_by_side import side_by_side
    from app.modules.physics.solvers.line_scenes import SEES_MOTION
    from app.modules.physics.vertical_work import travels_vertically

    intent = _read_physics_intent(text)
    if intent is None:
        # A closing request to see it ("… find (a) the max height (b) the range. draw it")
        # asks no quantity of its own: the question is read without it, and every reader
        # then reads the question it closes; the request still shows it (live STEM round,
        # 2026-12-17, and review of #3117).
        question = without_a_closing_look(text)
        intent = _read_physics_intent(question) if question != text else None
    if intent is None:
        return None
    # Shown on a level line only: a drop or a lift moves up or down (``vertical_scene``).
    if intent.physics_op in {"double_slit_fringe_spacing", "diffraction_central_width"}:
        from app.modules.physics.extractors.wave_optics import (
            asks_for_slit_result,
            separation_is_a_width,
        )
        from app.modules.turn_reading.see_request import asks_for_a_drawing

        plain = without_markup(text)
        if not asks_for_slit_result(plain, intent.physics_op):
            return None
        size = (intent.physics_params or {}).get("d")
        if (
            intent.physics_op == "double_slit_fringe_spacing"
            and size
            and separation_is_a_width(plain, size)
        ):
            return None
        shown = any(asks_for_a_drawing(s.strip()) for s in re.split(r"[.?!;\n]|,\s+|\band\b", text))
    else:
        shown = SEES_MOTION.search(text) is not None and not travels_vertically(text)
    seen = {"shown": shown, "beside": side_by_side(intent, text, lambda: _folded(text))}
    return intent.model_copy(update=seen) if any(seen.values()) else intent


def _folded(text: str) -> str:
    """``text`` as the physics readers fold it, or as written when they refuse it."""
    request = read_physics_request(text)
    return request.text if request is not None else text


def _read_physics_intent(text: str) -> PhysicsIntent | None:
    from app.modules.physics.ask import asked_phrases, has_ask
    from app.modules.physics.request import complete_physics_intent

    text = without_markup(text)
    named = _named_symbol_request(text)
    if named is not None:
        return _extract_physics_intent(named)
    request = read_physics_request(text)
    if request is None:
        return None
    if request.collision is not None:
        return complete_physics_intent(request.collision, request)
    if not has_ask(request.text):
        # "A ball is dropped from 80 m." asks nothing. An extractor's default
        # (the fall time) would pick a question for the student.
        return None
    if _HYPOTHETICAL_RE.match(request.text) and not asked_phrases(request.text):
        # "What if it's dropped from 80 m?" asks the thread's question again;
        # alone it names none, and the fall time would be a guess at it.
        return None
    from app.modules.physics.extractors.two_stage import (
        extract_two_stage_intent,
        whole_trip_of_two_stages,
    )

    if whole_trip_of_two_stages(request.text):
        # A trip in two stages asked about whole: only the two-stage reading
        # answers it. One interval's law answered the first stage alone.
        two_stage = extract_two_stage_intent(request.text)
        return None if two_stage is None else complete_physics_intent(two_stage, request)
    from app.modules.physics.expression import without_law_constants

    # A law's own constant the question states ("μ0 = 4π x 10^-7 T m/A") is no quantity of
    # the question's: the extractors and the binder read without it, and the solve takes its
    # value (``complete_physics_intent`` reads the whole request). Where that leaves no law,
    # the constant is the question's own quantity: "the frequency of light of wavelength 600
    # nm (c = 3 x 10^8 m/s)" is f = c/λ with c read as the wave's speed (review).
    quantities = without_law_constants(request.text)
    found = _read_quantities(quantities, request, text)
    if found is None and quantities != request.text:
        found = _read_quantities(request.text, request, text)
    return found


def _read_quantities(quantities: str, request: PhysicsRequest, text: str) -> PhysicsIntent | None:
    """The intent the extractors, then the binder, read in ``quantities``, completed against
    the whole ``request``; None when none fits."""
    from app.modules.physics.request import complete_physics_intent

    for extractor in PHYSICS_EXTRACTORS:
        intent = extractor(quantities)
        if intent is not None:
            completed = complete_physics_intent(intent, request)
            if completed is not None and not _answers_another_kind(completed):
                return completed
            # The claim was refused: a given it left unused, or a different
            # asked quantity. Its law is not the question's, but a catalog law
            # may still fit exactly. Returning here left "orbits Earth at a
            # radius of 7 x 10^6 m" unanswered behind the altitude formula.
            break
    # Last: a question the extractors declined, or whose claim was refused,
    # may still state a catalog law's inputs plainly and ask for its result.
    # Only one exact fit is answered, and only for text the physics gate calls
    # physics, so the binder adds answers to physics questions and never takes
    # a question from math.
    if not needs_physics(text):
        return None
    from app.modules.physics.binding import bind_physics_intent, bind_solved_for

    bound = bind_physics_intent(quantities)
    completed = None if bound is None else complete_physics_intent(bound, request)
    if completed is not None:
        return completed
    # A law whose result the question states, solved for the quantity it asks: "400 J of
    # work with a force of 80 N. How far?" is W = Fs solved for s. So is one whose forward
    # reading was refused: "the pair has 5 D; one lens is 3 D: the other?" asks P₂ = P - P₁.
    solved = bind_solved_for(quantities)
    return None if solved is None else complete_physics_intent(solved, request)
