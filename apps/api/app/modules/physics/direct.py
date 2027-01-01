"""Complete literal physics requests may display their existing verified result.

The stored intent is checked against a fresh extraction of the user text.
The reply reads the solver's formula and substitution; it does not parse them
back out of the prompt line.
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.modules.chat import present_assistant_markdown
from app.modules.physics.ask import has_ask
from app.modules.physics.asked_names import asked_meaning
from app.modules.physics.bodies import side_questions
from app.modules.physics.catalog import (
    formula_spec,
    symbol_for,
    variable_for,
    visible_assumptions,
)
from app.modules.physics.claims import claim_verdict, read_claims
from app.modules.physics.display import is_conversion_row
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.fence import scene_fence, solver_specs
from app.modules.physics.formula_rows import formula_rows
from app.modules.physics.given_rows import given_value
from app.modules.physics.glossary import given_meaning
from app.modules.physics.law_steps import law_steps
from app.modules.physics.law_titles import laws_over
from app.modules.physics.notation import shown
from app.modules.physics.parts import asks_more_than_answered
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.schemas.simulation import SIMULATION_SPEC_TYPES
from app.modules.physics.solvers.momentum import positive_direction
from app.modules.physics.solvers.suvat import motion_condition
from app.modules.physics.working import result_symbol_for
from app.modules.physics.working_steps import (
    carried_to_answer,
    exact_givens,
    working_units,
)
from app.services.law_binding.inverse import form_params
from app.services.solving import PhysicsPartWorking, VerifiedPhysicsBlock
from app.services.stem.latex_markup import without_markup
from app.services.stem.question_form import asks_answer_only
from app.services.stem.workout import Workout, math_line, render_workout, text_line, where_line
from app.services.text.glyphs import SUPERSCRIPT_SIGNED
from app.services.worked_parts import WorkedPart, render_parts

_EXTRA_REQUEST = re.compile(
    r"\b(?:hint|air resistance|(?<!stokes )(?<!stokes' )drag|wind|"
    r"convert the answer|convert (?:it|this|that))\b"
    r"|\b(?:and|also|then)\s+(?:solve|calculate|compute|find|convert|explain|show|tell)\b",
    re.IGNORECASE,
)


def _expected_trajectory_type(intent: PhysicsIntent) -> str:
    """The one ``trajectory_type`` ``solve_physics`` emits for this intent.

    Must stay in lockstep with ``solve_kinematics`` / ``solve_projectile``. This
    guard exists to prove the fence came from that solve rather than from the
    model, so an extra value here would be a hole — and a missing one silently
    drops the whole direct reply, which is the harder failure to notice.
    """
    if intent.kind == "projectile":
        # One labelled scene, no graph: a trajectory fence here is not the solver's.
        return ""
    if intent.kind == "suvat":
        if intent.physics_op == "suvat_distance" or (
            intent.physics_op == "suvat_time" and "d" in (intent.physics_params or {})
        ):
            return "position_vs_time"
        return "velocity_vs_time"
    if intent.physics_op in ("velocity", "speed"):
        return "velocity_vs_time"
    if intent.kind in ("spring", "oscillations"):
        return "position_vs_time"
    # A fall is drawn as its scene; the height-time curve is gone.
    return ""


def _answers_every_ask(text: str, intent: PhysicsIntent) -> bool:
    """Whether the verified result is the whole reply this text asks for.

    Not when the text asks nothing (a statement), asks more parts than were
    solved, asks the question again on another body, or asks yes or no about
    a value: those go to the model with the verified block, so no part is
    dropped and the yes or no is said.
    """
    if not has_ask(text) or asks_more_than_answered(text, intent):
        return False
    if side_questions(text):
        return False
    return not any(claim.yes_no for claim in read_claims(text))


def can_direct_physics(
    verified: VerifiedPhysicsBlock, text: str, fences: list[dict[str, Any]]
) -> bool:
    intent = verified.physics_intent
    if intent is None:
        return False
    # The answer fence carries the typeset card; the plain answer is for guards.
    answer = verified.display_answer or verified.canonical_answer
    # P14 attaches a scene alongside the trajectory graph, so a projectile
    # carries two fences where the rule below expects one. A scene is not a
    # second answer — it is an illustration of the same one, server-owned and
    # never model-written — so it is set aside before the count rather than
    # counted. Without this, adding the scene silently switched every
    # projectile back to the provider path: this returned False, the
    # pre-computed reply was dropped, and nothing anywhere reported it.
    answering = [f for f in fences if f.get("type") not in SIMULATION_SPEC_TYPES]
    if not answer or len(answer) > 800 or len(answering) != 1:
        return False
    if not verified.physics_working:
        return False
    fence = answering[0]
    actual = extract_physics_intent(text)
    # The question as its readers read it: a LaTeX paste is its plain text (``latex_markup``).
    plain = without_markup(text)
    if actual is None or _EXTRA_REQUEST.search(plain):
        return False
    if actual.model_dump() != intent.model_dump():
        return False
    if not _answers_every_ask(plain, actual):
        return False
    if fence.get("type") == "answer":
        return fence.get("type") == "answer" and fence.get("content") == answer
    if fence.get("type") != "trajectory" or fence.get("expr2") or fence.get("points2"):
        return False
    points = fence.get("points")
    return bool(
        isinstance(points, list)
        and len(points) >= 2
        and all(
            isinstance(point, list)
            and len(point) == 2
            and all(type(value) in {int, float} and math.isfinite(value) for value in point)
            for point in points
        )
        and all(
            type(fence.get(key)) in {int, float} and math.isfinite(fence[key])
            for key in ("x_min", "x_max")
        )
        and fence["x_min"] < fence["x_max"]
        and bool(expected := _expected_trajectory_type(actual))
        and fence.get("trajectory_type") == expected
    )


def _parameter_symbol(name: str, operation: str) -> str:
    """Display symbol declared on this operation, as the reply shows it (``v_i`` for ``u``).
    The raw name is not a symbol."""
    spec = formula_spec(operation)
    if spec is None:
        raise ValueError(f"no physics formula named {operation}")
    symbol = symbol_for(spec, name)
    if symbol is None:
        raise ValueError(f"{operation} does not declare {name}")
    return shown(symbol, operation)


def format_direct_physics_working(verified: VerifiedPhysicsBlock) -> str | None:
    """Five-section worked layout for a solver-verified instant reply.

    This formats the intent and the formula and substitution the solver stored.
    It never derives a result. The answer remains the canonical answer fence
    appended by the generic direct formatter.
    """
    intent = verified.physics_intent
    if intent is None or not verified.physics_working:
        return None
    if not verified.physics_formulas or not verified.physics_substitutions:
        return None

    params = intent.physics_params or {}
    units = intent.physics_units or {}
    given_rows: list[str] = []
    steps = law_steps(intent, verified.physics_substitutions)
    # The arithmetic only: a conversion row restates the answer, and an answer equal to a
    # given (λ = d in Bragg's law at 30°) would read as that given written into the working.
    arithmetic = " ".join(
        row
        for row in (*steps.substitution, *verified.physics_substitutions)
        if not is_conversion_row(row)
    )
    operation = intent.physics_op or ""
    given_spec = formula_spec(operation)
    definitions: list[tuple[str, str]] = []
    for name, value in params.items():
        variable = variable_for(given_spec, name) if given_spec is not None else None
        if variable is not None and not variable.visible:
            continue
        path_given = (
            name == "d"
            and operation == "suvat_velocity"
            and "t" not in params
            and params.get("distance_path", 1.0)
        )
        symbol = "d" if path_given else _parameter_symbol(name, operation)
        shown = given_value(name, value, units.get(name, ""), arithmetic)
        given_rows.append(f"${symbol} = {shown}$")
        meaning = given_meaning(operation, given_spec.kind if given_spec else "", name)
        if path_given:
            meaning = "distance"
        if meaning:
            definitions.append((symbol, meaning))
    # Each given on its own line, then what each symbol stands for.
    naming = where_line(definitions)
    if naming:
        given_rows.append(naming)
    if frame := positive_direction(intent):
        given_rows.append(frame)

    if condition := motion_condition(intent):
        given_rows.append(condition)

    if len(verified.physics_parts) > 1:
        return _format_parts(verified, intent, given_rows)
    formulas = list(verified.physics_formulas)
    substitutions = list(verified.physics_substitutions)
    result_symbol = result_symbol_for(intent)
    find_symbol = result_symbol or formulas[0].split(" = ", 1)[0]
    if operation == "suvat_velocity" and intent.answer_magnitude:
        find_symbol = f"|{find_symbol}|"
    rows: list[str] = formula_rows(intent, formulas, find_symbol)
    heading: str | None = ""
    spec = formula_spec(intent.physics_op or "")
    if spec is not None:
        rows, heading = laws_over(spec.law_name, spec.formula_laws, formulas, rows)
    law_rows = [*rows, *steps.formula]
    answer = verified.display_answer or verified.canonical_answer
    worked = carried_to_answer(
        substitutions,
        answer,
        working_units(intent, formulas, answer),
        verified.answer_values,
        exact_givens(intent),
    )
    if spec is not None:
        law_rows.extend(
            text_line(f"Assumes {assumption}.")
            for assumption in visible_assumptions(spec, form_params(spec, params))
        )
    return render_workout(
        Workout(
            given=tuple(given_rows),
            # What is asked, named as the where-line names a given ("$v$ — speed").
            find=(
                math_line(
                    find_symbol,
                    _required(operation, find_symbol, verified.canonical_answer, params),
                ),
            ),
            formula=tuple(law_rows),
            substitution=tuple(math_line(row) for row in (*steps.substitution, *worked)),
            formula_heading=heading,
        )
    )


_SUPERSCRIPT_DIGITS = SUPERSCRIPT_SIGNED
# The first value of a plain verified answer: "19.8 m/s", "3.97 × 10⁻¹⁹ J".  # noqa: RUF003 - the answer's glyphs
_PLAIN_ANSWER = re.compile(
    r"^\s*(?P<number>-?\d+(?:\.\d+)?)(?:\s*×\s*10(?P<power>[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+))?"  # noqa: RUF001 - the answer's glyphs
    r"\s*(?P<unit>[^\s(;,]+)?"
)


# A negative answer with its sign's word after it: "-7700 J (released)".
_WORDED_SIGN = re.compile(r"\([A-Za-z][^()]*\)\s*$")


def _claim_line(verified: VerifiedPhysicsBlock, user_text: str) -> str | None:
    """Whether the student's stated result matches the verified one, in one line."""
    match = _PLAIN_ANSWER.match(verified.canonical_answer or "")
    if match is None or not match.group("unit"):
        return None
    value = float(match.group("number"))
    if match.group("power"):
        value *= 10.0 ** int(match.group("power").translate(_SUPERSCRIPT_DIGITS))
    worded = value < 0 and _WORDED_SIGN.search(verified.canonical_answer or "") is not None
    return claim_verdict(user_text, value, match.group("unit"), worded_sign=worded)


def _required(
    operation: str, symbol: str, answer: str | None, params: dict[str, float]
) -> str | None:
    """What the asked quantity is called on **Required**: a straight-line motion's distance
    is "distance" when the question asks the path's length (``distance_path``, which the
    solve itself works to: "how far does it travel"), never "displacement" under a part
    titled Distance (physics round, 2026-12-02)."""
    if operation == "suvat_velocity" and symbol.startswith("|"):
        return "final speed"
    meaning = asked_meaning(operation, symbol, _answer_unit(answer))
    if (
        meaning == "displacement"
        and operation == "suvat_distance"
        and params.get("distance_path", 1.0)
    ):
        return "distance"
    return meaning


def _part_path(part: PhysicsPartWorking, intent: PhysicsIntent) -> dict[str, float]:
    """A part's own ask where its title names it ("Displacement" asked in (b) beside a
    distance in (a)), else the question's (review of #2720)."""
    if part.title.strip().lower() == "displacement":
        return {"distance_path": 0.0}
    return intent.physics_params or {}


def _answer_unit(answer: str | None) -> str | None:
    """The unit of a plain verified answer ("669760 J" → "J"), when it has one."""
    match = _PLAIN_ANSWER.match(answer or "")
    return None if match is None else match.group("unit")


def _format_parts(
    verified: VerifiedPhysicsBlock, intent: PhysicsIntent, given_rows: list[str]
) -> str:
    """A question in parts: the givens and what is asked once, then each part worked on
    its own, closed by its own answer card, a hairline between parts."""
    worked: list[WorkedPart] = []
    for part in verified.physics_parts:
        spec = formula_spec(part.op)
        rows = formula_rows(intent, list(part.formulas), part.symbol, part.op)
        heading: str | None = ""
        if spec is not None:
            rows, heading = laws_over(spec.law_name, spec.formula_laws, list(part.formulas), rows)
            params = form_params(spec, intent.physics_params or {})
            rows.extend(text_line(f"Assumes {item}.") for item in visible_assumptions(spec, params))
        working = render_workout(
            Workout(
                formula=tuple(rows),
                substitution=tuple(
                    math_line(row)
                    for row in carried_to_answer(
                        part.substitutions,
                        part.display_answer,
                        working_units(intent, part.formulas, part.display_answer, part.op),
                        part.answer_values,
                        exact_givens(intent),
                    )
                ),
                formula_heading=heading,
            ),
            answer_heading=None,
        )
        worked.append(
            WorkedPart(
                title=part.title,
                working=working,
                answer=part.display_answer,
                required=(
                    math_line(
                        part.symbol,
                        _required(part.op, part.symbol, part.answer, _part_path(part, intent)),
                    ),
                ),
            )
        )
    # The one layout every question in parts has (``services/worked_parts``).
    return render_parts(worked, given_rows)


def maybe_direct_physics_reply(
    verified: VerifiedPhysicsBlock | None,
    user_text: str,
    *,
    has_image_attachment: bool = False,
) -> str | None:
    """Render a complete physics reply from solver-owned data only."""
    if verified is None or has_image_attachment:
        return None
    if verified.symbolic_request is not None:
        from app.modules.physics.symbolic.request import parse_symbolic_physics_request

        if (
            verified.allow_direct
            and verified.direct_reply
            and verified.direct_request_text == user_text
            and verified.symbolic_request == parse_symbolic_physics_request(user_text)
            and verified.direct_answer_binding == verified.display_answer
            and verified.canonical_fence == {"type": "answer", "content": verified.display_answer}
            and not verified.canonical_fences
        ):
            return present_assistant_markdown(verified.direct_reply)
        return None
    fences = solver_specs(verified)
    if not can_direct_physics(verified, user_text, fences):
        return None
    answer = (verified.display_answer or verified.canonical_answer or "").strip()
    if not answer:
        return None
    card = f"```answer\n{answer}\n```"
    intent = verified.physics_intent
    direction = (
        "Upward is positive.\n\n"
        if intent
        and intent.kind == "kinematics"
        and intent.physics_op in {"velocity", "acceleration"}
        else ""
    )
    if asks_answer_only(user_text):
        if len(verified.physics_parts) > 1:
            return render_parts(
                [WorkedPart(part.title, "", part.display_answer) for part in verified.physics_parts]
            )
        return direction + card
    working = format_direct_physics_working(verified)
    if working is None:
        return None
    # A question in parts carries a card per part already.
    parts = [working] if len(verified.physics_parts) > 1 else [working, card]
    # Written as every physics picture is (``scene_fence``), so finalize reads it back the same.
    parts.extend(scene_fence(fence) for fence in fences if fence.get("type") != "answer")
    reply = "\n\n".join(parts) + "\n"
    verdict = _claim_line(verified, user_text)
    if verdict is not None:
        reply = f"{verdict}\n\n{reply}"
    return present_assistant_markdown(f"{direction}{reply}")
