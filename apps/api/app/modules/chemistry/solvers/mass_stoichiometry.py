# ruff: noqa: RUF001, RUF002
"""Stoichiometry from measured amounts: grams, or a solution's or a gas's volume, via moles."""

from __future__ import annotations

from dataclasses import dataclass, replace

from app.modules.chemistry.catalog import stated
from app.modules.chemistry.equations import balance_equation
from app.modules.chemistry.schemas import ChemistryIntent
from app.modules.chemistry.schemas.scene import StoichScene, StoichStep
from app.modules.chemistry.solvers.constants import AVOGADRO, GAS_R
from app.modules.chemistry.solvers.display import (
    carried,
    const,
    difference,
    inp,
    molar_mass_working,
    num,
    verified,
)
from app.modules.chemistry.solvers.stoichiometry import balanced_text
from app.modules.chemistry.solvers.types import ChemistryResult
from app.modules.chemistry.species import as_written
from app.modules.chemistry.stoichiometry import (
    molar_mass,
)
from app.services.solving import SolveServiceError


def _pressure_temperature(params: dict[str, float], what: str) -> tuple[float, float]:
    pressure = params.get("pressure")
    temperature = params.get("temperature")
    if pressure is None or temperature is None or pressure <= 0 or temperature <= 0:
        raise SolveServiceError(f"{what} needs positive pressure and temperature")
    return pressure, temperature


# What the Required line names, by the unit asked for: "how many grams of water" asks the
# mass, never the "Amount" (moles) the line said for every unit (live chat, 2026-12-07).
_REQUIRED = {
    "mol": "Amount of",
    "g": "Mass of",
    "particles": "Number of particles of",
    "L": "Volume of",
}


def _required(unit: str, formula: str) -> str:
    """``_from_moles`` has refused any other unit by now."""
    return f"{_REQUIRED[unit]} {formula}"


def _symbol(unit: str, formula: str) -> str:
    return {
        "mol": f"n({formula})",
        "g": f"m({formula})",
        "particles": f"N({formula})",
        "L": f"V({formula})",
        "solution": f"V({formula})",
    }.get(unit, formula)


def _known_lines(formula: str, amount: float, unit: str, params: dict[str, float]) -> list[str]:
    """Given lines for one supplied amount, including the conditions its conversion needs."""
    if unit == "L":
        pressure, temperature = _pressure_temperature(params, "gas amount")
        return [
            f"V({formula}) = {inp(amount)} L",
            f"P = {inp(pressure)} atm",
            f"T = {inp(temperature)} K",
        ]
    if unit == "solution":
        return [
            f"V({formula}) = {inp(amount)} L",
            f"M({formula}) = {inp(params.get('molarity', 0.0))} mol/L",
        ]
    noun = "particles" if unit == "particles" else unit
    return [f"{_symbol(unit, formula)} = {inp(amount)} {noun}"]


def _to_moles(
    formula: str,
    amount: float,
    unit: str,
    params: dict[str, float],
) -> tuple[float, str | None]:
    """``(moles, working)``; the working is None when the amount was already in moles."""
    if amount < 0:
        raise SolveServiceError("amount cannot be negative")
    if unit == "mol":
        return amount, None
    if unit == "g":
        molar = molar_mass(formula)
        return amount / molar, f"{inp(amount)} g / {molar_mass_working(molar)} g/mol"
    if unit == "particles":
        return amount / AVOGADRO, f"{inp(amount)} / {const(AVOGADRO)} mol⁻¹"
    if unit == "L":
        pressure, temperature = _pressure_temperature(params, "gas amount")
        return (
            pressure * amount / (GAS_R * temperature),
            f"({inp(pressure)} atm)({inp(amount)} L) / "
            f"(({const(GAS_R)} L·atm/(mol·K))({inp(temperature)} K))",
        )
    if unit == "solution":
        molarity = params.get("molarity")
        if molarity is None or molarity < 0:
            raise SolveServiceError("solution amount needs molarity")
        return molarity * amount, f"({inp(molarity)} mol/L)({inp(amount)} L)"
    raise SolveServiceError(f"unsupported amount unit {unit}")


def _from_moles(
    formula: str, moles: float, unit: str, params: dict[str, float]
) -> tuple[float, str, str | None]:
    """``(value, unit, working)`` for an amount of product expressed in ``unit``."""
    if unit == "mol":
        return moles, "mol", None
    if unit == "g":
        molar = molar_mass(formula)
        return moles * molar, "g", f"{carried(moles)} mol × {molar_mass_working(molar)} g/mol"
    if unit == "particles":
        return moles * AVOGADRO, "particles", f"{carried(moles)} mol × {const(AVOGADRO)} mol⁻¹"
    if unit == "L":
        pressure, temperature = _pressure_temperature(params, "gas volume")
        return (
            moles * GAS_R * temperature / pressure,
            "L",
            f"({carried(moles)} mol)({const(GAS_R)} L·atm/(mol·K))({inp(temperature)} K) / "
            f"{inp(pressure)} atm",
        )
    raise SolveServiceError(f"unsupported result unit {unit}")


def _ratio(intent: ChemistryIntent) -> tuple[str, str, int, int, str]:
    equation = intent.equation
    target = intent.target
    if not equation or not target or len(intent.species) != 1:
        raise SolveServiceError("one reactant, an equation, and a product are required")
    known = next(iter(intent.species))
    balanced = balance_equation(equation)
    if not balanced.balanced:
        raise SolveServiceError(balanced.error or "equation could not be balanced")
    # Any two species of the balanced equation: a product from a reactant, or the reactant
    # needed for a product, or one reactant for another.
    coefficients = {**balanced.reactants, **balanced.products}
    # An amount stated with no state ("2.0 mol H2") is the H2(g) the equation writes.
    known = as_written(known, coefficients) or known
    if known == target or known not in coefficients or target not in coefficients:
        raise SolveServiceError("both species must be in the balanced equation")
    return known, target, coefficients[known], coefficients[target], equation


def _yielded(intent: ChemistryIntent, symbol: str, amount: float, unit: str) -> tuple[float, str]:
    """The stated yield's fraction of the theoretical amount, and the step that takes it:
    "actual m(H2O) = 35.74 g × 0.75 = 26.81 g" (``stoichiometry.stated_yield``)."""
    fraction = intent.params["yield"]
    actual = amount * fraction
    return actual, (
        f"actual {symbol} = {carried(amount)} {unit} × {inp(fraction)} = {num(actual)} {unit}"
    )


def _yield_given(intent: ChemistryIntent) -> tuple[str, ...]:
    """The stated yield among the givens, as the question's fraction."""
    if "yield" not in intent.params:
        return ()
    return (f"yield = {inp(intent.params['yield'] * 100)}%",)


def solve_mass_stoichiometry(intent: ChemistryIntent) -> ChemistryResult:
    known, target, reactant_coeff, product_coeff, equation = _ratio(intent)
    known_unit = intent.units.get("known", "g")
    find_unit = intent.units.get("find", "g")
    amount = next(iter(intent.species.values()))
    moles, known_working = _to_moles(known, amount, known_unit, intent.params)
    product_moles = moles * product_coeff / reactant_coeff
    value_num, unit, find_working = _from_moles(target, product_moles, find_unit, intent.params)
    value = f"{num(value_num)} {unit}"
    steps = [
        f"n({known}) = {known_working} = {carried(moles)} mol"
        if known_working
        else f"n({known}) = {carried(moles)} mol",
        f"n({target}) = {carried(moles)} mol × ({product_coeff} / {reactant_coeff}) "
        f"= {carried(product_moles)} mol",
    ]
    if find_working:
        steps.append(f"{_symbol(find_unit, target)} = {find_working} = {value}")
    if "yield" in intent.params:
        value_num, step = _yielded(intent, _symbol(find_unit, target), value_num, unit)
        steps.append(step)
        value = f"{num(value_num)} {unit}"
    result = verified(
        "Verified stoichiometry chain",
        (
            f"Balanced equation: {balanced_text(equation)}",
            *_known_lines(known, amount, known_unit, intent.params),
            *_yield_given(intent),
        ),
        _required(find_unit, target),
        stated(intent.chemistry_op)[0],
        f"n({target}) = n({known}) × ({product_coeff} / {reactant_coeff})",
        steps,
        f"{_symbol(find_unit, target)} = {value}",
        value,
    )
    return replace(
        result,
        scene=StoichScene(
            title="Stoichiometry chain",
            steps=[
                StoichStep(
                    label=f"n({known})",
                    value=f"{known_working} = {carried(moles)} mol"
                    if known_working
                    else f"{carried(moles)} mol",
                ),
                StoichStep(
                    label=f"n({target})",
                    value=f"{carried(moles)} mol × ({product_coeff} / {reactant_coeff}) "
                    f"= {carried(product_moles)} mol",
                ),
                StoichStep(
                    label=f"{'actual ' if 'yield' in intent.params else ''}"
                    f"{_symbol(find_unit, target)}",
                    value=value,
                ),
            ],
        ),
    )


@dataclass(frozen=True, slots=True)
class _Comparison:
    """Every reactant's moles against its coefficient: the one that runs out first."""

    reactants: dict[str, int]
    products: dict[str, int]
    moles: dict[str, float]
    fewest: float
    limiting: tuple[str, ...]
    given: tuple[str, ...]
    steps: tuple[str, ...]
    # The unit the amounts were stated in, and each reactant's amount as stated.
    known: str
    stated: dict[str, float]
    # The reaction units that react: all the limiting reagent allows, or the stated yield's
    # fraction of them (``stoichiometry.stated_yield``).
    reacted: float


def _compare_reactants(intent: ChemistryIntent, unit: str) -> _Comparison:
    """Each reactant's stated amount (in ``unit``) as moles and reaction units, and the
    limiting reagent: the fewest reaction units."""
    equation = intent.equation
    if not equation or not intent.target or len(intent.species) < 2:
        raise SolveServiceError("two reactant amounts, an equation, and a species are required")
    balanced = balance_equation(equation)
    if not balanced.balanced:
        raise SolveServiceError(balanced.error or "equation could not be balanced")
    moles: dict[str, float] = {}
    working: dict[str, str | None] = {}
    given: list[str] = []
    for formula, amount in intent.species.items():
        if formula not in balanced.reactants:
            raise SolveServiceError(f"{formula} is not a reactant")
        params = dict(intent.params)
        if unit == "solution":
            molarity = intent.params.get(formula)
            if molarity is None:
                raise SolveServiceError(f"missing molarity for {formula}")
            params["molarity"] = molarity
        moles[formula], working[formula] = _to_moles(formula, amount, unit, params)
        given.extend(_known_lines(formula, amount, unit, params))
    missing = [name for name in balanced.reactants if name not in moles]
    if missing:
        raise SolveServiceError(f"an amount is needed for every reactant, missing {missing[0]}")
    reaction_units = {name: moles[name] / balanced.reactants[name] for name in moles}
    fewest = min(reaction_units.values())
    limiting = tuple(name for name, value in reaction_units.items() if value <= fewest * (1 + 1e-9))
    steps = []
    for formula in moles:
        steps.append(
            f"n({formula}) = {working[formula]} = {carried(moles[formula])} mol"
            if working[formula]
            else f"n({formula}) = {carried(moles[formula])} mol"
        )
        steps.append(
            f"{formula}: {carried(moles[formula])} mol / {balanced.reactants[formula]} = "
            f"{carried(reaction_units[formula])} reaction units"
        )
    steps.append(f"limiting reagent = {' and '.join(limiting)} (fewest reaction units)")
    reacted = fewest * intent.params.get("yield", 1.0)
    return _Comparison(
        dict(balanced.reactants),
        dict(balanced.products),
        moles,
        fewest,
        limiting,
        tuple(given),
        tuple(steps),
        unit,
        dict(intent.species),
        reacted,
    )


def _reacted_step(compared: _Comparison, fraction: float | None) -> list[str]:
    """At a stated yield, the line that says how much reacts, before any leftover; none at
    completion, where the limiting reagent's reaction units all react."""
    if fraction is None:
        return []
    return [
        f"reaction units that react = {carried(compared.fewest)} × {inp(fraction)} "
        f"= {carried(compared.reacted)}"
    ]


def _excess(compared: _Comparison, formula: str, unit: str) -> tuple[str | None, str | None]:
    """What is left of a reactant the limiting one leaves, written in ``unit`` ("g" or "mol"),
    and the line that works it out; both None when the givens cannot tell it from zero
    (``difference``). One rounding, whichever answer prints it."""
    available = compared.moles[formula]
    used = compared.reacted * compared.reactants[formula]
    leftover = available - used
    molar = molar_mass(formula)
    value = leftover * molar if unit == "g" else leftover
    if compared.known in ("g", "mol"):
        in_given = leftover * molar if compared.known == "g" else leftover
        shown = difference(
            value, in_given, compared.stated[formula], same_unit=unit == compared.known
        )
    else:
        shown = num(value)
    if shown is None:
        return None, None
    # The limiting reagent is in no excess: at a stated yield, some of it is just left.
    name = f"{formula} left" if formula in compared.limiting else f"excess {formula}"
    if unit == "g":
        return shown, (
            f"{name} = ({carried(available)} mol − {carried(used)} mol) × "
            f"{molar_mass_working(molar)} g/mol = {shown} g"
        )
    return shown, f"{name} = {carried(available)} mol − {carried(used)} mol = {shown} mol"


def solve_limiting_amounts(intent: ChemistryIntent, *, unit: str) -> ChemistryResult:
    compared = _compare_reactants(intent, unit)
    target = intent.target
    if target not in compared.products:
        raise SolveServiceError("equation could not be balanced for that product")
    product_coeff = compared.products[target]
    product_moles = compared.fewest * product_coeff
    product_molar = molar_mass(target)
    product_mass = product_moles * product_molar
    steps = [
        *compared.steps,
        f"n({target}) = {carried(compared.fewest)} mol × {product_coeff} = "
        f"{carried(product_moles)} mol",
        f"m({target}) = {carried(product_moles)} mol × {molar_mass_working(product_molar)} "
        f"g/mol = {num(product_mass)} g",
    ]
    made = "theoretical yield"
    if "yield" in intent.params:
        product_mass, step = _yielded(intent, f"m({target})", product_mass, "g")
        steps.append(step)
        made = "mass formed"
    steps += _reacted_step(compared, intent.params.get("yield"))
    for formula in compared.moles:
        # At a stated yield the limiting reagent is not all used either.
        if formula not in compared.limiting or compared.reacted < compared.fewest:
            line = _excess(compared, formula, "g" if unit == "g" else "mol")[1]
            if line is not None:
                steps.append(line)
    value = f"{num(product_mass)} g {target}"
    return verified(
        "Verified limiting reagent",
        (*compared.given, *_yield_given(intent)),
        # What the card answers: the leftover is a step of working, never part of the
        # answer, so Required promised an excess no reply gave (live chat, 2026-12-09).
        f"Limiting reagent and {made} of {target}",
        *stated(intent.chemistry_op),
        steps,
        f"Limiting reagent = {' and '.join(compared.limiting)}; {value}",
        value,
    )


def solve_limiting_mass(intent: ChemistryIntent) -> ChemistryResult:
    return solve_limiting_amounts(intent, unit="g")


def solve_limiting_solution(intent: ChemistryIntent) -> ChemistryResult:
    return solve_limiting_amounts(intent, unit="solution")


def solve_excess_left(intent: ChemistryIntent) -> ChemistryResult:
    """What is left of the reactant asked, in grams or moles: none of the limiting reagent,
    and of any other its amount less what the limiting one lets react."""
    known = intent.units.get("known", "g")
    find = intent.units.get("find", known)
    if find not in ("g", "mol"):
        raise SolveServiceError(f"unsupported result unit {find}")
    compared = _compare_reactants(intent, known)
    target = intent.target
    if target not in compared.moles:
        raise SolveServiceError("the reactant asked about needs a stated amount")
    symbol = f"{'m' if find == 'g' else 'n'}({target} left)"
    steps = [*compared.steps, *_reacted_step(compared, intent.params.get("yield"))]
    if target in compared.limiting and compared.reacted >= compared.fewest:
        value = f"0 {find}"
        steps.append(f"{target} is the limiting reagent: it is used up, so {symbol} = {value}")
    else:
        coefficient = compared.reactants[target]
        steps.append(
            f"n({target}) used = {carried(compared.reacted)} mol × {coefficient} = "
            f"{carried(compared.reacted * coefficient)} mol"
        )
        shown, line = _excess(compared, target, find)
        if shown is None or line is None:
            raise SolveServiceError("the leftover is smaller than the givens can measure")
        steps.append(line)
        value = f"{shown} {find}"
    return verified(
        "Verified excess reagent",
        (*compared.given, *_yield_given(intent)),
        f"{_required(find, target)} left over",
        *stated(intent.chemistry_op),
        steps,
        f"Limiting reagent = {' and '.join(compared.limiting)}; {symbol} = {value}",
        value,
    )


def solve_reaction_percent_yield(intent: ChemistryIntent) -> ChemistryResult:
    """% yield = actual / theoretical × 100, the theoretical mass from the reaction's ratio."""
    known, target, reactant_coeff, product_coeff, equation = _ratio(intent)
    amount = next(iter(intent.species.values()))
    actual = intent.params.get("actual")
    if actual is None or actual < 0 or amount <= 0:
        raise SolveServiceError("percent yield needs the reactant mass and the actual yield")
    moles, known_working = _to_moles(known, amount, "g", intent.params)
    product_moles = moles * product_coeff / reactant_coeff
    molar = molar_mass(target)
    theoretical = product_moles * molar
    if actual > theoretical * 1.0001:
        raise SolveServiceError("the actual yield is more than the reaction can make")
    percent = actual / theoretical * 100
    value = f"{num(percent)}%"
    return verified(
        "Verified percent yield",
        (
            f"Balanced equation: {balanced_text(equation)}",
            f"m({known}) = {inp(amount)} g",
            f"actual yield of {target} = {inp(actual)} g",
        ),
        "Percent yield",
        *stated("reaction_percent_yield"),
        (
            f"n({known}) = {known_working} = {carried(moles)} mol",
            f"n({target}) = {carried(moles)} mol × ({product_coeff} / {reactant_coeff})"
            f" = {carried(product_moles)} mol",
            f"theoretical m({target}) = {carried(product_moles)} mol × "
            f"{molar_mass_working(molar)} g/mol = {carried(theoretical)} g",
            f"% yield = ({inp(actual)} g / {carried(theoretical)} g) × 100",
        ),
        f"Percent yield = {value}",
        value,
    )
