"""Server-owned relations exercised with model-supplied roles and source quotes."""

from __future__ import annotations

import json
from typing import Literal

import pytest

from app.services.formal.answer import answer_of
from app.services.formal.motion_axis import stated_positive
from app.services.formal.problem import Asked, FormalProblem, Given, PercentageChange, Unknown
from app.services.formal.solve import solve_formal

DISCOUNT_QUESTION = "A jacket costs $80 after a 20% discount. What was its original price?"


def discount_problem() -> FormalProblem:
    return FormalProblem(
        givens=[
            Given(symbol="sale", value="80", unit="currency:$", quote="$80"),
            Given(symbol="rate", value="20", unit="%", quote="20%"),
        ],
        unknowns=[Unknown(symbol="original", unit="currency:$")],
        asked=[Asked(symbol="original", unit="currency:$", answer=96)],
        relations=[
            PercentageChange(
                kind="percentage_change",
                before="original",
                after="sale",
                rate="rate",
                direction="decrease",
                quote="20% discount",
            ),
        ],
    )


def _solve(problem: FormalProblem, question: str):
    return json.loads(solve_formal(problem.model_dump_json(), question))


def test_original_price_is_recomputed_even_when_the_setup_guessed_wrong() -> None:
    result = _solve(discount_problem(), DISCOUNT_QUESTION)
    answer = answer_of(result)
    assert answer is not None and answer.from_relations
    assert answer.values[0].value == pytest.approx(100)
    assert answer.values[0].agrees is False
    assert answer.working is not None
    assert r"original = \$100.00" in answer.working.substitutions
    assert all("96" not in row for row in answer.working.substitutions)


@pytest.mark.parametrize(
    ("before", "rate", "direction", "unit", "before_quote", "change_quote", "expected"),
    [
        ("120", "25", "decrease", "currency:€", "€120", "25% de réduction", 90),
        ("40", "12.5", "increase", "currency:$", "$40", "12.5% tax", 45),
        ("250", "30", "increase", "kg", "250 kg", "30% more", 325),
        ("150", "20", "increase", "currency:ETB", "150 ETB", "20% markup", 180),
        ("12", "100", "decrease", "meter", "12 m", "100% decrease", 0),
    ],
)
def test_forward_changes_share_one_relationship(
    before: str,
    rate: str,
    direction: Literal["increase", "decrease"],
    unit: str,
    before_quote: str,
    change_quote: str,
    expected: float,
) -> None:
    question = f"Initial amount {before_quote}. Apply {change_quote}. Find the new amount."
    problem = FormalProblem(
        givens=[
            Given(symbol="prior", value=before, unit=unit, quote=before_quote),
            Given(symbol="rate", value=rate, unit="%", quote=f"{rate}%"),
        ],
        unknowns=[Unknown(symbol="result", unit=unit)],
        asked=[Asked(symbol="result", unit=unit)],
        relations=[
            PercentageChange(
                kind="percentage_change",
                before="prior",
                after="result",
                rate="rate",
                direction=direction,
                quote=change_quote,
            ),
        ],
    )
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(expected)


def test_discount_then_tax_recomputes_the_intermediate_from_its_own_base() -> None:
    question = "A shirt costs $100. Take 20% off, then add 10% tax. How much do you pay?"
    problem = FormalProblem(
        givens=[
            Given(symbol="prior", value="100", unit="currency:$", quote="$100"),
            Given(symbol="discount", value="20", unit="%", quote="20%"),
            Given(symbol="tax", value="10", unit="%", quote="10%"),
        ],
        unknowns=[Unknown(symbol=name, unit="currency:$") for name in ("sale", "result")],
        asked=[Asked(symbol="result", unit="currency:$", answer=90)],
        relations=[
            PercentageChange(
                kind="percentage_change",
                before="prior",
                after="sale",
                rate="discount",
                direction="decrease",
                quote="20% off",
            ),
            PercentageChange(
                kind="percentage_change",
                before="sale",
                after="result",
                rate="tax",
                direction="increase",
                quote="10% tax",
            ),
        ],
    )
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(88)
    assert answer.working is not None
    assert r"sale = \$80.00" in answer.working.substitutions
    assert r"result = \$88.00" in answer.working.substitutions


def test_the_percentage_can_be_the_unknown() -> None:
    problem = discount_problem()
    problem.givens.pop()
    problem.givens.append(Given(symbol="original", value="100", unit="currency:$", quote="$100"))
    problem.unknowns = [Unknown(symbol="rate", unit="%")]
    problem.asked = [Asked(symbol="rate", unit="%")]
    problem.relations[0].quote = "marked down to $80"
    question = "A jacket costs $100 and is marked down to $80. What was the percentage discount?"
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(20)


def test_a_missing_stage_cannot_take_over_the_reply() -> None:
    result = _solve(discount_problem(), DISCOUNT_QUESTION.replace("$80", "$80 with $5 tax"))
    assert not result["solved"]
    assert "omitted a source number" in result["reason"]


def test_a_plan_cannot_override_the_named_equation() -> None:
    problem = discount_problem()
    problem.equations = ["original = sale * (1 + rate)"]
    result = _solve(problem, DISCOUNT_QUESTION)
    assert not result["solved"]


def test_a_quote_cannot_turn_the_tail_of_a_percentage_into_the_rate() -> None:
    problem = discount_problem()
    question = DISCOUNT_QUESTION.replace("20%", "120%")
    result = _solve(problem, question)
    assert not result["solved"]


def test_a_plan_with_an_impossible_rate_cannot_be_used() -> None:
    problem = discount_problem()
    problem.givens[1].value = "120"
    problem.givens[1].quote = "120%"
    problem.relations[0].quote = "120% discount"
    result = _solve(problem, DISCOUNT_QUESTION.replace("20%", "120%"))
    assert not result["solved"]


TRIP_QUESTION = (
    "A runner travels 60 m east and then 60 m west in a total time of 20 s. "
    "Find the average velocity."
)


@pytest.mark.parametrize(
    ("quantity", "second_distance", "answer"),
    [("velocity", 60, 0), ("velocity", 90, -1.5), ("speed", 60, 6)],
)
def test_an_average_matches_the_path_length_or_signed_displacement(
    quantity: Literal["speed", "velocity"], second_distance: int, answer: float
) -> None:
    from app.services.formal.problem import AverageMotion, TravelLeg

    second = f"{second_distance} m west"
    question = TRIP_QUESTION.replace("60 m west", second).replace("velocity", quantity)
    problem = FormalProblem(
        givens=[
            Given(symbol="out", value="60", unit="m", quote="60 m east"),
            Given(symbol="back", value=str(second_distance), unit="m", quote=second),
            Given(symbol="time", value="20", unit="s", quote="20 s"),
        ],
        unknowns=[Unknown(symbol="v", unit="m/s")],
        asked=[Asked(symbol="v", unit="m/s", answer=6)],
        relations=[
            AverageMotion(
                kind="average_motion",
                quantity=quantity,
                legs=[TravelLeg(distance="out", sign=1), TravelLeg(distance="back", sign=-1)],
                durations=["time"],
                result="v",
                quote=f"average {quantity}",
            ),
        ],
    )
    solved = answer_of(_solve(problem, question))
    assert solved is not None and solved.from_relations
    assert solved.values[0].value == pytest.approx(answer)


def test_equal_repeated_legs_with_multiple_elapsed_intervals() -> None:
    from app.services.formal.problem import AverageMotion, TravelLeg

    problem = FormalProblem(
        givens=[
            Given(symbol="d", value="90", unit="m", quote="90 m"),
            Given(symbol="out", value="10", unit="s", quote="10 s"),
            Given(symbol="back", value="20", unit="s", quote="20 s"),
        ],
        unknowns=[Unknown(symbol="v", unit="m/s")],
        asked=[Asked(symbol="v", unit="m/s")],
        relations=[
            AverageMotion(
                kind="average_motion",
                quantity="velocity",
                legs=[TravelLeg(distance="d", sign=1), TravelLeg(distance="d", sign=-1)],
                durations=["out", "back"],
                result="v",
                quote="average velocity",
            ),
        ],
    )
    question = "A cyclist rides 90 m out in 10 s and back in 20 s. Find the average velocity."
    solved = answer_of(_solve(problem, question))
    assert solved is not None
    assert solved.values[0].value == 0

    problem.givens[1].value = problem.givens[2].value = "0"
    problem.givens[1].quote = problem.givens[2].quote = "0 s"
    zero_time = question.replace("10 s", "0 s").replace("20 s", "0 s")
    assert not _solve(problem, zero_time)["solved"]


MULTIPART_TRIP = "A runner goes 60 m east and 60 m west in 20 s. Find (a) average speed and (b) average velocity."


def multipart_trip_problem() -> FormalProblem:
    from app.services.formal.problem import AverageMotion, TravelLeg

    return FormalProblem(
        givens=[
            Given(symbol="east", value="60", unit="m", quote="60 m east"),
            Given(symbol="west", value="60", unit="m", quote="60 m west"),
            Given(symbol="t", value="20", unit="s", quote="20 s"),
        ],
        unknowns=[Unknown(symbol=name, unit="m/s") for name in ("speed", "velocity")],
        asked=[
            Asked(part="a", symbol="speed", unit="m/s", answer=0, quote="average speed"),
            Asked(part="b", symbol="velocity", unit="m/s", answer=6, quote="average velocity"),
        ],
        relations=[
            AverageMotion(
                kind="average_motion",
                quantity=quantity,
                legs=[TravelLeg(distance="east", sign=1), TravelLeg(distance="west", sign=-1)],
                durations=["t"],
                result=quantity,
                quote=f"average {quantity}",
            )
            for quantity in ("speed", "velocity")
        ],
    )


def test_structured_work_covers_each_label_in_order() -> None:
    answer = answer_of(_solve(multipart_trip_problem(), MULTIPART_TRIP))
    assert answer is not None and answer.working is not None
    assert [(part.part, part.value) for part in answer.values] == [("a", 6), ("b", 0)]


@pytest.mark.parametrize("problem_kind", ["missing", "reversed"])
def test_a_departure_from_the_source_part_map_invalidates_the_plan(problem_kind: str) -> None:
    problem = multipart_trip_problem()
    if problem_kind == "missing":
        problem.asked.pop()
    else:
        problem.asked[0].symbol, problem.asked[1].symbol = (
            problem.asked[1].symbol,
            problem.asked[0].symbol,
        )
    result = _solve(problem, MULTIPART_TRIP)
    assert not result["solved"]
    assert "part" in result["reason"]


@pytest.mark.parametrize(
    ("phrase", "rate_quote"),
    [
        ("une remise de 20 pour cent", "20 pour cent"),
        ("un descuento del 20 por ciento", "20 por ciento"),
    ],
)
def test_a_percent_relation_can_use_the_questions_language(phrase: str, rate_quote: str) -> None:
    problem = discount_problem()
    problem.givens[1].quote = rate_quote
    problem.relations = [problem.relations[0].model_copy(update={"quote": phrase})]
    question = f"$80 after {phrase}. What was the original price?"
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(100)


@pytest.mark.parametrize("digits", ["2", "two"])
def test_rounding_precision_is_not_a_source_quantity(digits: str) -> None:
    question = f"{DISCOUNT_QUESTION} Give your answer to {digits} decimal places."
    answer = answer_of(_solve(discount_problem(), question))
    assert answer is not None and answer.values[0].value == pytest.approx(100)


WORD_EQUATION = "Seven more than three times a number is 31. What is the number?"


def linear_word_problem() -> FormalProblem:
    from app.services.formal.problem import LinearRelationship

    return FormalProblem(
        givens=[
            Given(symbol="factor", value="3", quote="three"),
            Given(symbol="offset", value="7", quote="Seven"),
            Given(symbol="total", value="31", quote="31"),
        ],
        unknowns=[Unknown(symbol="x")],
        asked=[Asked(symbol="x", answer=38 / 3)],
        relations=[
            LinearRelationship(
                kind="linear_relationship",
                base="x",
                factor="factor",
                offset="offset",
                direction="add",
                result="total",
                quote="Seven more than three times a number",
            ),
        ],
    )


@pytest.mark.parametrize(
    ("question", "factor", "offset", "quote", "direction", "answer"),
    [
        (WORD_EQUATION, "3", "7", "Seven more than three times a number", "add", 8),
        (
            "Seven less than three times a number is 31. What is the number?",
            "3",
            "7",
            "Seven less than three times a number",
            "subtract",
            38 / 3,
        ),
        (
            "Twenty-one more than twice a number is 31. What is the number?",
            "2",
            "21",
            "Twenty-one more than twice a number",
            "add",
            5,
        ),
        (
            "Seven more than negative three times a number is 31. What is the number?",
            "-3",
            "7",
            "Seven more than negative three times a number",
            "add",
            -8,
        ),
    ],
)
def test_one_linear_relationship_solves_scaled_and_shifted_quantities(
    question: str,
    factor: str,
    offset: str,
    quote: str,
    direction: Literal["add", "subtract"],
    answer: float,
) -> None:
    problem = linear_word_problem()
    problem.givens[0].value = factor
    problem.givens[0].quote = {"3": "three", "2": "twice", "-3": "negative three"}[factor]
    problem.givens[1].value = offset
    problem.givens[1].quote = "Twenty-one" if offset == "21" else "Seven"
    relation = problem.relations[0].model_copy(update={"quote": quote, "direction": direction})
    problem.relations = [relation]
    solved = answer_of(_solve(problem, question))
    assert solved is not None and solved.from_relations and solved.working is not None
    assert solved.values[0].value == pytest.approx(answer)


def test_a_fixed_fee_plus_a_per_item_charge_uses_the_same_linear_relation() -> None:
    problem = linear_word_problem()
    problem.givens = [
        Given(symbol="factor", value="5", unit="currency:$", quote="$5"),
        Given(symbol="offset", value="10", unit="currency:$", quote="$10"),
        Given(symbol="total", value="35", unit="currency:$", quote="$35"),
    ]
    quote = "$5 per ticket plus a one-time $10 fee"
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    question = f"A show charges {quote}. I paid $35. How many tickets?"
    solved = answer_of(_solve(problem, question))
    assert solved is not None
    assert solved.values[0].value == pytest.approx(5)

    problem.relations = [problem.relations[0].model_copy(update={"direction": "subtract"})]
    assert not _solve(problem, question)["solved"]


def test_a_spelled_coefficient_cannot_be_copied_as_a_different_number() -> None:
    problem = linear_word_problem()
    problem.givens[0].value = "4"
    solved = _solve(problem, WORD_EQUATION)
    assert not solved["solved"]
    assert solved["reason"] == "factor does not match its source value"


@pytest.mark.parametrize("offset_quote", ["Seven", "Seven more than"])
def test_a_model_cannot_reverse_an_explicit_comparative_offset(offset_quote: str) -> None:
    problem = linear_word_problem()
    problem.givens[1].quote = offset_quote
    problem.relations = [problem.relations[0].model_copy(update={"direction": "subtract"})]
    result = _solve(problem, WORD_EQUATION)
    assert not result["solved"]
    assert "direction conflicts with the quoted adjustment" in result["reason"]


def test_a_source_quote_cannot_drop_the_sign_from_a_spelled_number() -> None:
    problem = linear_word_problem()
    question = WORD_EQUATION.replace("three", "negative three")
    problem.relations = [
        problem.relations[0].model_copy(
            update={"quote": "Seven more than negative three times a number"}
        )
    ]
    result = _solve(problem, question)
    assert not result["solved"]
    assert "complete source number" in result["reason"]


def test_a_hyphenated_modifier_is_not_an_extra_given_in_a_spelled_price() -> None:
    problem = linear_word_problem()
    problem.givens = [
        Given(symbol="factor", value="5", unit="currency:dollars", quote="five dollars"),
        Given(symbol="offset", value="10", unit="currency:dollars", quote="ten dollars"),
        Given(symbol="total", value="35", unit="currency:dollars", quote="thirty-five dollars"),
    ]
    relation = "five dollars per ticket plus a one-time ten dollars fee"
    problem.relations = [problem.relations[0].model_copy(update={"quote": relation})]
    question = f"A show charges {relation}. I paid thirty-five dollars. How many tickets?"
    answer = answer_of(_solve(problem, question))
    assert answer is not None
    assert answer.values[0].value == pytest.approx(5)


@pytest.mark.parametrize(("sale", "solvable"), [("80", True), ("81", False)])
def test_a_fully_stated_stage_is_checked_before_solving_later_stages(
    sale: str, solvable: bool
) -> None:
    question = f"A jacket costs $100. It is discounted 20% to ${sale}, then 10% tax is added."
    problem = FormalProblem(
        givens=[
            Given(symbol="price", value="100", unit="currency:$", quote="$100"),
            Given(symbol="discount", value="20", unit="%", quote="20%"),
            Given(symbol="sale", value=sale, unit="currency:$", quote=f"${sale}"),
            Given(symbol="tax", value="10", unit="%", quote="10%"),
        ],
        unknowns=[Unknown(symbol="total", unit="currency:$")],
        asked=[Asked(symbol="total", unit="currency:$")],
        relations=[
            PercentageChange(
                kind="percentage_change",
                before="price",
                after="sale",
                rate="discount",
                direction="decrease",
                quote="discounted 20%",
            ),
            PercentageChange(
                kind="percentage_change",
                before="sale",
                after="total",
                rate="tax",
                direction="increase",
                quote="10% tax",
            ),
        ],
    )
    result = _solve(problem, question)
    assert result["solved"] is solvable
    if solvable:
        assert result["answers"][0]["value"] == pytest.approx(88)
    else:
        assert result["reason"] == "a stated relation does not hold"


def test_a_scientific_literal_counts_as_a_single_given() -> None:
    from app.services.formal.problem import AverageMotion, TravelLeg

    distance = "3 " + chr(215) + " 10^3"
    question = f"A runner travels {distance} m east in 200 s. Find the average speed."
    problem = FormalProblem(
        givens=[
            Given(symbol="d", value=distance, unit="m", quote=f"{distance} m east"),
            Given(symbol="t", value="200", unit="s", quote="200 s"),
        ],
        unknowns=[Unknown(symbol="v", unit="m/s")],
        asked=[Asked(symbol="v", unit="m/s")],
        relations=[
            AverageMotion(
                kind="average_motion",
                quantity="speed",
                legs=[TravelLeg(distance="d", sign=1)],
                durations=["t"],
                result="v",
                quote="average speed",
            )
        ],
    )
    answer = answer_of(_solve(problem, question))
    assert answer is not None
    assert answer.values[0].value == pytest.approx(15)


@pytest.mark.parametrize("measure", ["100 m²", "100 m^2", "100 m**2", "100 m³"])
@pytest.mark.parametrize("quote_unit", [True, False])
def test_powered_units_do_not_add_a_source_given(measure: str, quote_unit: bool) -> None:
    problem = discount_problem()
    unit = measure.split()[1]
    problem.givens[0] = Given(
        symbol="sale", value="100", unit=unit, quote=measure if quote_unit else "100"
    )
    problem.unknowns[0].unit = unit
    problem.asked[0].unit = unit
    line = f"A measurement is {measure} after a 20% discount. Find the initial size."
    answer = answer_of(_solve(problem, line))
    assert answer is not None and answer.values[0].value == pytest.approx(125)

    problem.givens[0].value = "3" if unit.endswith("³") else "2"
    assert not _solve(problem, line)["solved"]


@pytest.mark.parametrize(("positive", "expected"), [("east", -1.5), ("west", 1.5)])
def test_signed_results_have_their_grounded_axis(positive: str, expected: float) -> None:
    from app.services.formal.problem import AverageMotion

    problem = multipart_trip_problem()
    velocity = problem.relations[1]
    assert isinstance(velocity, AverageMotion)
    problem.givens[1].value = "90"
    problem.givens[1].quote = "90 m west"
    if positive == "west":
        for leg in velocity.legs:
            leg.sign = -leg.sign

    line = MULTIPART_TRIP.replace("60 m west", "90 m west")
    answer = answer_of(_solve(problem, line))
    assert answer is not None and answer.working is not None
    assert answer.values[1].value == pytest.approx(expected)
    assert rf"+:\ \text{{{positive}}}" in answer.values[1].card_value
    assert rf"+:\ \text{{{positive}}}" in answer.working.substitutions[-1]
    opposite = "east" if positive == "west" else "west"
    assert not _solve(problem, f"{line} Take {opposite} as positive.")["solved"]

    problem.givens[1].quote = "90 m"
    assert not _solve(problem, line)["solved"]


@pytest.mark.parametrize(
    ("phrase", "value", "total"),
    [("three hundred", 300, 607), ("three thousand and five", 3005, 6017)],
)
def test_a_spelled_multiplier_binds_the_whole_quantity(phrase: str, value: int, total: int) -> None:
    problem = linear_word_problem()
    quote = f"Seven more than {phrase} times a number"
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    question = f"{quote} is {total}. What is the number?"
    problem.givens[2].quote = problem.givens[2].value = str(total)

    assert not _solve(problem, question)["solved"]
    problem.givens[0].quote = phrase
    assert not _solve(problem, question)["solved"]
    problem.givens[0].value = str(value)
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(2)


@pytest.mark.parametrize("factor", ["three and a half", "three quarters", "three point five"])
def test_an_unsupported_compound_cannot_bind_its_cardinal_prefix(factor: str) -> None:
    problem = linear_word_problem()
    quote = f"Seven more than {factor} times a number"
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    assert not _solve(problem, f"{quote} is 31. What is the number?")["solved"]
    problem.givens[0].quote = factor
    assert not _solve(problem, f"{quote} is 31. What is the number?")["solved"]


@pytest.mark.parametrize("offset", ["seven", "7"])
@pytest.mark.parametrize(
    "operand", ["a number", "the unknown", "a quantity", "the number of tickets"]
)
def test_a_binary_minus_sets_the_operation_not_the_offset_sign(offset: str, operand: str) -> None:
    problem = linear_word_problem()
    quote = f"three times {operand} minus {offset}"
    question = f"{quote} is 31. What is the number?"
    problem.givens[1].quote = offset
    problem.relations = [
        problem.relations[0].model_copy(update={"quote": quote, "direction": "subtract"})
    ]
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(38 / 3)

    problem.relations = [problem.relations[0].model_copy(update={"direction": "add"})]
    assert not _solve(problem, question)["solved"]


@pytest.mark.parametrize("discount", ["10%", "ten percent", "twenty-five percent"])
def test_omitted_quantities_are_rejected_regardless_of_how_other_values_are_written(
    discount: str,
) -> None:
    problem = linear_word_problem()
    problem.givens = [
        Given(symbol="factor", value="5", unit="currency:$", quote="$5"),
        Given(symbol="offset", value="10", unit="currency:$", quote="$10"),
        Given(symbol="total", value="27", unit="currency:$", quote="$27"),
    ]
    quote = "$5 per ticket plus a one-time $10 fee"
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    question = f"A show charges {quote}, then takes {discount} off the total. I paid $27. How many tickets?"
    assert _solve(problem, question)["reason"] == "equation: the plan omitted a source number"


@pytest.mark.parametrize("space", [" ", "\u00a0", "\u202f"])
def test_grouping_spaces_are_bound_as_part_of_one_given(space: str) -> None:
    problem = discount_problem()
    given = problem.givens[0]
    given.quote, given.value = f"$1{space}200", "1200"
    question = DISCOUNT_QUESTION.replace("$80", given.quote)
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(1500)
    given.quote, given.value = "200", "200"
    assert not _solve(problem, question)["solved"]


@pytest.mark.parametrize(
    ("out", "back", "target"),
    [
        ("vers l’est", "vers l’ouest", "la vitesse moyenne vectorielle"),
        ("hacia el este", "hacia el oeste", "la velocidad media"),
    ],
)
def test_motion_preserves_source_language_direction(out: str, back: str, target: str) -> None:
    from app.services.formal.problem import AverageMotion, TravelLeg

    question = f"60 m {out}, 90 m {back}, 20 s. {target}?"
    problem = FormalProblem(
        givens=[
            Given(symbol="d1", value="60", unit="m", quote=f"60 m {out}"),
            Given(symbol="d2", value="90", unit="m", quote=f"90 m {back}"),
            Given(symbol="t", value="20", unit="s", quote="20 s"),
        ],
        unknowns=[Unknown(symbol="v", unit="m/s")],
        asked=[Asked(symbol="v", unit="m/s")],
        relations=[
            AverageMotion(
                kind="average_motion",
                quantity="velocity",
                legs=[
                    TravelLeg(distance="d1", sign=1, direction_quote=out),
                    TravelLeg(distance="d2", sign=-1, direction_quote=back),
                ],
                durations=["t"],
                result="v",
                quote=target,
            )
        ],
    )
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(-1.5)
    assert out in answer.values[0].card_value
    motion = problem.relations[0]
    assert isinstance(motion, AverageMotion)
    motion.legs[0].direction_quote = back
    assert not _solve(problem, question)["solved"]


@pytest.mark.parametrize("negative", ["negative", "minus"])
def test_a_numeric_coefficient_keeps_the_word_sign(negative: str) -> None:
    problem = linear_word_problem()
    quote = f"Seven more than {negative} 3 times a number"
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    question = f"{quote} is 31. What is the number?"
    problem.givens[0].quote = "3"
    assert not _solve(problem, question)["solved"]

    problem.givens[0].quote, problem.givens[0].value = f"{negative} 3", "-3"
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(-8)


@pytest.mark.parametrize("direction", ["add", "subtract"])
@pytest.mark.parametrize("offset", ["seven", "7"])
def test_a_relation_cannot_quote_away_the_offsets_source_sign(direction: str, offset: str) -> None:
    problem = linear_word_problem()
    quote = f"{offset} plus three times a number"
    problem.relations = [
        problem.relations[0].model_copy(update={"quote": quote, "direction": direction})
    ]
    problem.givens[1].quote = offset
    assert not _solve(problem, f"Minus {quote} is 31. What is the number?")["solved"]


@pytest.mark.parametrize(
    ("unit", "delta", "written"), [("degC", "delta_degC", "°C"), ("degF", "delta_degF", "°F")]
)
def test_linear_relations_decline_affine_scales(unit: str, delta: str, written: str) -> None:
    problem = linear_word_problem()
    quote = f"3 times the actual temperature plus 7 {written}"
    line = f"A sensor reports {quote}. It reports 31 {written}. What is the actual temperature?"
    problem.givens[0].quote = "3"
    problem.givens[1].quote, problem.givens[1].unit = f"7 {written}", delta
    problem.givens[2].quote, problem.givens[2].unit = f"31 {written}", unit
    problem.unknowns[0].unit = problem.asked[0].unit = unit
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    assert "units with an absolute zero" in _solve(problem, line)["reason"]


@pytest.mark.parametrize(
    ("quantity", "comparison", "direction", "expected"),
    [
        ("Seven cm", "more than", "add", 8),
        ("Seven centimetres", "less than", "subtract", 38 / 3),
        ("7 cm", "more than", "add", 8),
    ],
)
def test_linear_comparisons_ground_the_operator_separately_from_the_quantity(
    quantity: str,
    comparison: str,
    direction: str,
    expected: float,
) -> None:
    problem = linear_word_problem()
    quote = f"{quantity} {comparison} three times a length"
    question = f"{quote} is 31 cm. What is the length?"
    problem.givens[1].quote, problem.givens[1].unit = quantity.split()[0], "cm"
    problem.givens[2].unit = problem.unknowns[0].unit = problem.asked[0].unit = "cm"
    problem.relations = [
        problem.relations[0].model_copy(update={"quote": quote, "direction": direction})
    ]
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(expected)

    reverse = "subtract" if direction == "add" else "add"
    problem.relations = [problem.relations[0].model_copy(update={"direction": reverse})]
    assert not _solve(problem, question)["solved"]


def test_a_formula_needs_source_evidence_for_the_adjustment() -> None:
    problem = linear_word_problem()
    quote = "Seven and three times a number are related"
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    assert not _solve(problem, f"{quote}. The result is 31. What is the number?")["solved"]


@pytest.mark.parametrize(
    ("clause", "solvable"),
    [
        ("Seven subtracted from three times a number", True),
        ("Three times a number subtracted from seven", False),
        ("Seven minus three times a number", False),
        ("Three times a number minus seven", True),
        ("Three times a number decreased by seven", True),
        ("Three times a number less than seven", False),
    ],
)
def test_asymmetric_operators_apply_the_adjustment_to_the_scaled_quantity(
    clause: str,
    solvable: bool,
) -> None:
    problem = linear_word_problem()
    problem.relations = [
        problem.relations[0].model_copy(update={"quote": clause, "direction": "subtract"})
    ]
    result = _solve(problem, f"{clause} is 31. What is the number?")
    assert result["solved"] is solvable
    if solvable:
        assert result["answers"][0]["value"] == pytest.approx(38 / 3)


@pytest.mark.parametrize("seven", ["seven", "7"])
@pytest.mark.parametrize(
    ("clause", "direction", "expected"),
    [
        ("{n} more than {n} times a number", "add", 4),
        ("{n} times a number plus {n}", "add", 4),
        ("{n} times a number minus {n}", "subtract", 6),
        ("{n} subtracted from {n} times a number", "subtract", 6),
    ],
)
def test_equal_multiplier_and_offset_bind_distinct_source_occurrences(
    seven: str,
    clause: str,
    direction: str,
    expected: int,
) -> None:
    problem = linear_word_problem()
    problem.givens[0].value = "7"
    problem.givens[0].quote = problem.givens[1].quote = seven
    problem.givens[2].quote = problem.givens[2].value = "35"
    quote = clause.format(n=seven)
    problem.relations = [
        problem.relations[0].model_copy(update={"quote": quote, "direction": direction})
    ]
    answer = answer_of(_solve(problem, f"{quote} is 35. What is the number?"))
    assert answer is not None and answer.values[0].value == pytest.approx(expected)


@pytest.mark.parametrize(
    "clause",
    [
        "three times the sum of a number plus seven",
        "three times (a number plus seven)",
        "three times (a number + seven)",
        "three times the total of a number plus seven",
    ],
)
def test_a_grouped_input_is_not_an_adjustment_to_the_scaled_amount(clause: str) -> None:
    problem = linear_word_problem()
    problem.relations = [problem.relations[0].model_copy(update={"quote": clause})]
    assert not _solve(problem, f"{clause} is 31. What is the number?")["solved"]


@pytest.mark.parametrize("offset_quote", ["7", "+7"])
def test_an_attached_plus_can_be_the_binary_adjustment(offset_quote: str) -> None:
    problem = linear_word_problem()
    quote = "three times a number +7"
    problem.givens[1].quote = offset_quote
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    answer = answer_of(_solve(problem, f"{quote} is 31. What is the number?"))
    assert answer is not None and answer.values[0].value == pytest.approx(8)

    problem.relations = [
        problem.relations[0].model_copy(update={"quote": quote, "direction": "subtract"})
    ]
    assert not _solve(problem, f"{quote} is 31. What is the number?")["solved"]


@pytest.mark.parametrize(
    "clause",
    [
        "seven more than a number divided by three",
        "seven more than a number / three",
        "seven more than three times a number squared",
        "seven more than three times a number divided by itself",
    ],
)
def test_a_scaled_amount_requires_a_single_source_multiplication(clause: str) -> None:
    problem = linear_word_problem()
    problem.relations = [problem.relations[0].model_copy(update={"quote": clause})]
    assert not _solve(problem, f"{clause} is 31. What is the number?")["solved"]


@pytest.mark.parametrize(
    "clause",
    [
        "three plus seven times a number",
        "seven times a number plus three",
        "three plus a number multiplied by seven",
        "a number times seven +3",
    ],
)
def test_the_multiplier_must_belong_to_the_scaled_operand(clause: str) -> None:
    problem = linear_word_problem()
    problem.relations = [problem.relations[0].model_copy(update={"quote": clause})]
    question = f"{clause} is 31. What is the number?"
    assert not _solve(problem, question)["solved"]

    problem.givens[0].value, problem.givens[0].quote = "7", "seven"
    problem.givens[1].value = "3"
    problem.givens[1].quote = "3" if "+3" in clause else "three"
    solved = answer_of(_solve(problem, question))
    assert solved is not None and solved.values[0].value == pytest.approx(4)


@pytest.mark.parametrize("base", ["31", "thirty-one"])
@pytest.mark.parametrize("quote_result", [False, True])
def test_the_scaled_input_and_the_stated_result_have_distinct_roles(
    base: str, quote_result: bool
) -> None:
    problem = linear_word_problem()
    clause = f"Seven more than three times {base}"
    stated = f"{clause} is a number"
    question = f"{stated}. What is the number?"
    quote = stated if quote_result else clause
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    problem.givens[2].quote = base
    assert not _solve(problem, question)["solved"]

    problem.givens[2].symbol = "base"
    problem.relations = [problem.relations[0].model_copy(update={"base": "base", "result": "x"})]
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(100)


@pytest.mark.parametrize(
    "written,unit", [("m²", "m^2"), ("m**2", "m^2"), ("m/s", "m/s"), ("metres per second", "m/s")]
)
def test_measurement_notation_is_not_an_operation_on_the_scaled_amount(
    written: str, unit: str
) -> None:
    problem = linear_word_problem()
    quote = f"three times a measurement plus seven {written}"
    question = f"{quote} is 31 {written}. What is the measurement?"
    problem.givens[1].quote, problem.givens[1].unit = f"seven {written}", unit
    problem.givens[2].quote, problem.givens[2].unit = f"31 {written}", unit
    problem.unknowns[0].unit = problem.asked[0].unit = unit
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    answer = answer_of(_solve(problem, question))
    assert answer is not None and answer.values[0].value == pytest.approx(8)


@pytest.mark.parametrize("full_quote", [True, False])
@pytest.mark.parametrize(
    ("calculation", "result"),
    [
        ("Three times a number plus seven", "the square root of 31"),
        ("Three times a number plus seven", "31 squared"),
        ("Three times a number plus that number plus seven", "31"),
    ],
)
def test_linear_plan_needs_the_complete_equation(
    calculation: str, result: str, full_quote: bool
) -> None:
    problem = linear_word_problem()
    equation = f"{calculation} is {result}"
    quote = equation if full_quote else calculation
    problem.relations = [problem.relations[0].model_copy(update={"quote": quote})]
    assert not _solve(problem, f"{equation}. What is the number?")["solved"]


@pytest.mark.parametrize(
    ("text", "positive"),
    [
        ("Take up positive and g = 10 m/s².", {"up"}),
        ("With east positive, what is its momentum?", {"east"}),
        ("Take downward as positive.", {"down"}),
        ("the downward direction is taken as positive", {"down"}),
        ("The positive direction is to the right.", {"right"}),
        ("Take down as negative.", {"up"}),
        ("an east-positive axis", {"east"}),
        ("A positive charge moves west at 4 m/s.", set()),
    ],
)
def test_stated_positive_reads_the_questions_sign_convention(text: str, positive: set[str]) -> None:
    assert stated_positive(text) == positive
