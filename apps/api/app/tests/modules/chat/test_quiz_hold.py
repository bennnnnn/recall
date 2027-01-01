"""Practice cards right or gone, their options in no fixed place, numbered on (``quiz_hold``).

Every card here is a live card from the 500-turn chat of 2026-12-03, with the learner's words
that found it wrong: "wait i got x^2-2x-12=0 and it doesnt factor?? and if i plug in 4 i get
log3(5)+log3(1) which isnt 2" (maya#6), "i got 53.6 but thats not an option?? is it 54.1"
(maya#25), "1 is 20.4, 2 is 13.2, 3 is 11.0", graded "2 should be 17.6 g FeS" (maya#153),
"lmao you did the problem live in the quiz" (aisha#66).
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.modules.chat.quiz_cards import practice_cards, repair_quiz_fences
from app.modules.chat.quiz_check import server_verdicts
from app.modules.chat.quiz_hold import LEFT_OUT, held_cards, judged, shuffled
from app.modules.chat.quiz_values import Verdict, reached_option, read_value, verdict

# maya#5: no option is right; the root is 1 + √13.
_LOGS = {
    "label": "Exercise 2",
    "question": "Solve log base 3 of (x + 1) + log base 3 of (x - 3) = 2",
    "options": ["x = 4", "x = 4 and x = -2", "x = -2", "x = 2"],
    "answer": 0,
    "explanation": (
        "Combine with the product rule: log base 3 of ((x + 1)(x - 3)) = 2, so (x + 1)(x - 3) "
        "= 9. Expand: x^2 - 2x - 3 = 9, so x^2 - 2x - 12 = 0, which factors as (x - 4)(x + 3) "
        "= 0, giving x = 4 or x = -3. Check the domain: x = -3 makes x - 3 negative, so it is "
        "rejected. Only x = 4 works."
    ),
}
# maya#152, Exercise 2: keyed 17.6 g, its working reaching 13.2 g, then thinking aloud.
_IRON = {
    "label": "Exercise 2",
    "question": (
        "Iron reacts with sulfur: Fe + S → FeS. If 11.2 g Fe reacts with 4.80 g S, how many "
        "grams of FeS can form? (Fe = 56.0 g/mol; S = 32.0 g/mol; FeS = 88.0 g/mol)"
    ),
    "options": ["13.2 g FeS", "17.6 g FeS", "8.80 g FeS", "22.0 g FeS"],
    "answer": 1,
    "explanation": (
        "11.2 g Fe ÷ 56.0 = 0.200 mol Fe; 4.80 g S ÷ 32.0 = 0.150 mol S. The 1:1 ratio makes S "
        "limiting, producing 0.150 mol FeS × 88.0 = 13.2 g. Wait—the correct option is 13.2 g, "
        "so the answer index should be 0."
    ),
}
# aisha#117: two time constants, keyed to the value after one.
_DISCHARGE = {
    "label": "Exercise 2",
    "question": (
        "A 5 V capacitor discharges through a 2.2 kΩ resistor with C = 100 µF. What is the "
        "voltage after 0.44 s?"
    ),
    "options": ["1.84 V", "0.92 V", "3.16 V", "2.50 V"],
    "answer": 0,
    "explanation": (
        "τ = RC = 2200 × 100 × 10⁻⁶ = 0.22 s, so 0.44 s is 2τ. V_C = 5e⁻² ≈ 5 × 0.135 ≈ 0.68 "
        "V... check again: 0.44 s = 2τ, so V_C = 5 × 0.135 = 0.68 V, which is not in the list, "
        "so the options are built on the one-τ value: at 0.22 s, V_C = 5 × 0.368 = 1.84 V."
    ),
}
# maya#24: the working reaches 53.6 g, an option none is.
_WATER = {
    "label": "Exercise 1",
    "question": (
        "How many grams of water form when 6 grams of hydrogen gas react completely with "
        "oxygen? (2H₂ + O₂ → 2H₂O; molar mass of H₂ = 2.016 g/mol, H₂O = 18.015 g/mol)"
    ),
    "options": ["54.1 g", "27.1 g", "9.0 g", "18.0 g"],
    "answer": 0,
    "explanation": (
        "n(H₂) = 6 ÷ 2.016 = 2.976 mol; the 2:2 ratio is 1:1, so n(H₂O) = 2.976 mol; mass = "
        "2.976 × 18.015 = 53.6 g"
    ),
}
# aisha#32: keyed 3 Ω, its explanation 1.2 Ω, then talk about the options.
_THEVENIN = {
    "label": "Exercise 2",
    "question": (
        "Same circuit: 10 V source, 2 Ω in series, then 3 Ω to ground. Name the terminals "
        "across the 2 Ω resistor (so the 3 Ω is not the load). What is R_Th?"
    ),
    "options": ["5 Ω", "3 Ω", "2 Ω", "1.2 Ω"],
    "answer": 1,
    "explanation": (
        "Short the 10 V source. From across the 2 Ω you now see it in parallel with the 3 Ω to "
        "ground: 2 × 3 / (2 + 3) = 1.2 Ω. (Careful: the term across the 2 Ω makes the other "
        "branch part of R_Th — check that number against the options.)"
    ),
}
# aisha#65, the first of two cards: worked live, then another matrix.
_EIGEN_LIVE = {
    "label": "Exercise 1",
    "question": "Find the eigenvalues of the matrix B = [[2, -1], [1, 4]].",
    "options": ["3 ± i√3", "3 ± i√5", "2 ± i√2", "4 ± i"],
    "answer": 0,
    "explanation": (
        "The characteristic equation is det(B - λI) = (2-λ)(4-λ) + 1 = λ² - 6λ + 9 = 0. The "
        "roots are λ = (6 ± √(36-36))/2... wait, let's re-calculate: (2-λ)(4-λ)+1 = λ² - 6λ + "
        "9 = (λ-3)² = 0. So λ=3,3. Let me fix the options to match a complex root example."
    ),
}
# leo#10 and #11: "bro that quiz is broken, x=4 doesnt even work".
_LOGS_REDONE = {
    "label": "Exercise 1",
    "question": "Solve for x: log base 3 of (x + 5) + log base 3 of (x - 1) = 2",
    "options": ["x = -8 or x = 4", "x = 4", "x = -8", "x = 9"],
    "answer": 1,
    "explanation": (
        "Product rule: (x + 5)(x - 1) = 3² = 9, so x² + 4x - 14 = 0. That factors as (x + 6)"
        "(x - 2) = 0? No — check: x² + 4x - 5 = 9 gives x² + 4x - 14 = 0. Let me redo: "
        "(x+5)(x-1) = x² + 4x - 5, so x² + 4x - 14 = 0. Roots x = -2 ± 3√2."
    ),
}
_LOGS_FLAWED = {
    "label": "Exercise 1",
    "question": "Solve for x: log base 2 of (x + 6) + log base 2 of (x - 2) = 5",
    "options": ["x = 6", "x = -8 or x = 6", "x = -8", "x = 2"],
    "answer": 0,
    "explanation": (
        "Product rule: (x + 6)(x - 2) = 2^5 = 32, so x² + 4x - 12 = 32, giving x² + 4x - 44 "
        "= 0. That has no clean roots, so this question is flawed too."
    ),
}
_EIGEN_CLEAN = {
    "label": "Exercise 1",
    "question": "Find the eigenvalues of the matrix C = [[1, -2], [1, 3]].",
    "options": ["2 ± i", "2 ± 2i", "1 ± i", "3 ± i"],
    "answer": 0,
    "explanation": "det(C - λI) = λ² - 4λ + 5 = 0, so λ = (4 ± √(16 - 20)) / 2 = 2 ± i.",
}


def _fence(card: dict[str, Any]) -> str:
    return f"```quiz\n{json.dumps(card, ensure_ascii=False)}\n```"


def _reply(*cards: dict[str, Any], lead: str = "A fresh one, same method.") -> str:
    return "\n\n".join([lead, "### Your turn", *(_fence(card) for card in cards)]) + "\n"


def _cards(text: str) -> list[dict[str, Any]]:
    return [json.loads(part.split("\n```")[0]) for part in text.split("```quiz\n")[1:]]


def test_a_card_none_of_whose_options_the_server_reaches_goes_with_its_heading() -> None:
    server = verdict("x = 1 + \\sqrt{13}", _LOGS["options"])  # type: ignore[arg-type]
    assert server == Verdict(None)
    held = held_cards(_reply(_LOGS), [server])
    assert "```quiz" not in held
    assert "### Your turn" not in held
    assert held.startswith("A fresh one, same method.")
    assert LEFT_OUT["en"] in held


def test_a_key_moves_to_the_server_option_its_working_reaches_and_loses_its_doubt() -> None:
    server = verdict("Limiting reagent = S; 13.2 g FeS", _IRON["options"])  # type: ignore[arg-type]
    assert server == Verdict(0)
    [card] = _cards(held_cards(_reply(_IRON), [server]))
    assert card["options"][card["answer"]] == "13.2 g FeS"
    assert "Wait" not in card["explanation"]
    assert "index" not in card["explanation"]
    assert card["explanation"].endswith("× 88.0 = 13.2 g.")


def test_the_reply_repair_alone_moves_a_key_its_doubt_names_by_value() -> None:
    [card] = _cards(repair_quiz_fences(_reply(_IRON)))
    assert card["answer"] == 0
    assert card["explanation"].endswith("= 13.2 g.")


@pytest.mark.parametrize(
    "card", [_DISCHARGE, _THEVENIN, _EIGEN_LIVE, _WATER, _LOGS_REDONE, _LOGS_FLAWED]
)
def test_a_card_that_thinks_aloud_or_misses_its_own_working_goes(card: dict[str, Any]) -> None:
    assert judged(card, None) is None


def test_a_server_answer_no_option_holds_drops_the_discharge_card() -> None:
    server = verdict("0.68 V", _DISCHARGE["options"])  # type: ignore[arg-type]
    assert server == Verdict(None)


def test_the_clean_card_after_a_dropped_one_stays_and_counts_on() -> None:
    held = held_cards(
        _reply(_EIGEN_LIVE, _EIGEN_CLEAN, lead="Here is a practice problem for you to try."),
        [None, None],
    )
    [card] = _cards(held)
    assert card["question"] == _EIGEN_CLEAN["question"]
    assert card["options"][card["answer"]] == "2 ± i"
    assert LEFT_OUT["en"] not in held


def test_a_server_answer_of_another_kind_judges_nothing() -> None:
    # The stoichiometry solver read the molar mass, in g/mol: no option is of its kind.
    assert verdict("M(H2) = 2.02 g/mol", _WATER["options"]) is None  # type: ignore[arg-type]
    assert verdict("x = 4", ["DHCP", "DNS", "the gateway", "the web server"]) is None


def test_a_right_card_keeps_its_key_and_a_right_explanation() -> None:
    right = {
        "label": "Question 1",
        "question": "What is the value of $\\log_4 16$?",
        "options": ["2", "4", "8", "1"],
        "answer": 0,
        "explanation": "Since 4^2 = 16, the answer is 2.",
    }
    [card] = _cards(held_cards(_reply(right), [verdict("2", right["options"])]))  # type: ignore[arg-type]
    assert card["options"][card["answer"]] == "2"
    assert card["explanation"] == right["explanation"]


def _numbered(index: int) -> dict[str, Any]:
    return {
        "label": "Exercise 1",
        "question": f"What is {index} + {index}?",
        "options": [str(2 * index), str(2 * index + 1), str(2 * index - 1), str(3 * index)],
        "answer": 0,
        "explanation": f"{index} + {index} = {2 * index}.",
    }


def test_shuffled_options_keep_the_key_on_its_option_and_leave_first_place() -> None:
    cards = [shuffled(_numbered(n)) for n in range(2, 22)]
    for n, card in zip(range(2, 22), cards, strict=True):
        assert card["options"][card["answer"]] == str(2 * n)
        assert sorted(card["options"]) == sorted(_numbered(n)["options"])
    # The right option is no longer always first, and the order is the card's own.
    assert {card["answer"] for card in cards} != {0}
    assert shuffled(_numbered(5)) == shuffled(_numbered(5))


@pytest.mark.parametrize(
    "options",
    [
        ["True", "False"],
        ["Mitochondria", "Ribosome", "Nucleus", "All of the above"],
        ["Mitocondria", "Ribosoma", "Núcleo", "Todas las anteriores"],
    ],
)
def test_options_that_name_each_other_or_two_keep_their_order(options: list[str]) -> None:
    card = {"question": "Which?", "options": options, "answer": 0, "explanation": "Because."}
    assert shuffled(card) == card


def test_an_explanation_naming_an_option_by_letter_keeps_the_order() -> None:
    card = {**_numbered(3), "explanation": "3 + 3 = 6, option A."}
    assert shuffled(card) == card


def test_labels_count_on_from_the_chat_and_within_the_reply() -> None:
    earlier = [_reply(_numbered(2)), "No cards here."]
    held = held_cards(_reply(_numbered(3), _numbered(4)), [None, None], earlier=earlier)
    assert [card.label for card in practice_cards(held)] == ["Exercise 2", "Exercise 3"]
    # A label that does not count, and the first card of a chat, are left as written.
    warm = {**_numbered(5), "label": "Warm-up"}
    assert [c.label for c in practice_cards(held_cards(_reply(warm), [None]))] == ["Warm-up"]
    assert [c.label for c in practice_cards(held_cards(_reply(_numbered(6)), [None]))] == [
        "Exercise 1"
    ]


def test_values_read_as_written() -> None:
    assert read_value("x = 4 and x = -2") is not None
    assert read_value("3 ± i√3") is None
    assert read_value("span{[1, 1]}") is None
    found = read_value("$1.2\\,\\Omega$")
    assert found is not None and found.unit == "Ω"
    assert reached_option(str(_IRON["explanation"]).split("Wait")[0], _IRON["options"]) == 0  # type: ignore[arg-type]


async def test_the_solvers_answer_the_live_cards_questions() -> None:
    discharge = await server_verdicts([_DISCHARGE], _settings())
    iron = await server_verdicts([_IRON], _settings())
    words = await server_verdicts(
        [{**_numbered(2), "question": "Which service maps names?"}], _settings()
    )
    assert discharge == [Verdict(None)]
    assert iron == [Verdict(0)]
    assert words == [None]


async def test_a_log_equation_written_as_maths_is_checked() -> None:
    # maya#18, Question 3, as the prompt now asks it written: keyed x = 3; the root is √14 - 1.
    card = {
        "label": "Question 3",
        "question": "Solve $\\log_5(x + 4) + \\log_5(x - 2) = 1$",
        "options": ["x = 3", "x = 3 and x = -2", "x = -2", "x = 1"],
        "answer": 0,
        "explanation": "The product rule gives (x + 4)(x - 2) = 5.",
    }
    [server] = await server_verdicts([card], _settings())
    assert server == Verdict(None)
    assert "```quiz" not in held_cards(_reply(card), [server])


def _settings() -> Any:
    from app.core.config import get_settings

    return get_settings().model_copy(update={"quiz_check_wait_seconds": 30.0})


# Review of #2745: what the server's reading, the card's words and the reply around it may not
# be made to say.


async def test_a_solve_of_part_of_the_question_judges_nothing() -> None:
    two_asks = {
        "question": "Solve 2x + 1 = 7. What is x squared?",
        "options": ["9", "3", "6", "4"],
        "answer": 0,
        "explanation": "x = 3, so x squared is 9.",
    }
    falling = {
        "question": "A ball is dropped from rest. What is its velocity after 2 s? (g = 9.8 m/s^2)",
        "options": ["19.6 m/s", "9.8 m/s", "4.9 m/s", "39.2 m/s"],
        "answer": 0,
        "explanation": "v = 9.8 × 2 = 19.6 m/s",
    }
    derivative = {
        "question": "Find the derivative of $3x^2 + 2x$",
        "options": ["6x + 2", "6x - 2", "6x", "3x + 2"],
        "answer": 0,
        "explanation": "Power rule.",
    }
    assert await server_verdicts([two_asks, falling, derivative], _settings()) == [None] * 3


async def test_a_systems_values_go_name_by_name() -> None:
    card = {
        "question": "Solve the system $x + y = 7$ and $x - y = -1$",
        "options": ["x = 3, y = 4", "x = 4, y = 3", "x = 2, y = 5", "x = 5, y = 2"],
        "answer": 0,
        "explanation": "Adding gives 2x = 6.",
    }
    assert await server_verdicts([card], _settings()) == [Verdict(0)]


def test_working_that_reaches_its_own_key_stands_against_another_reading() -> None:
    # The solver read "the larger root of x² - 5x + 6 = 0" as 2; the card worked out 3.
    card = {
        "question": "What is the larger root of $x^2 - 5x + 6 = 0$?",
        "options": ["2", "3", "5", "6"],
        "answer": 1,
        "explanation": "(x - 2)(x - 3) = 0, so the roots are 2 and 3; the larger is 3.",
    }
    # No arithmetic works the key out, and a key against the server's reading stands only on
    # arithmetic that does: the card goes, the server's value stamped nowhere (review of
    # #2780). Arithmetic from the question's numbers keeps it.
    assert judged(card, Verdict(0)) is None
    worked = {**card, "explanation": f"{card['explanation']} Check: 3 × 3 - 5 × 3 + 6 = 0."}
    assert judged(worked, Verdict(0)) is None  # works out 0, no option: not the key
    summed = {**card, "options": ["2", "3", "5", "6"], "explanation": "The roots sum to 5 = 2 + 3."}
    assert judged(summed, Verdict(0)) is None


def test_a_stated_answer_that_rules_out_a_distractor_keeps_its_key() -> None:
    card = {
        **_IRON,
        "answer": 0,
        "explanation": "0.150 mol × 88.0 = 13.2 g. Wait, the correct answer is 13.2 g, not 17.6 g.",
    }
    [fixed] = _cards(repair_quiz_fences(_reply(card)))
    assert fixed["options"][fixed["answer"]] == "13.2 g FeS"


def test_advice_to_check_again_is_no_second_thought() -> None:
    card = {
        "question": "Solve $2x + 1 = 7$",
        "options": ["x = 3", "x = 4", "x = 2", "x = 6"],
        "answer": 0,
        "explanation": "2x = 6 so x = 3. Plug it back in to check it again: 2(3) + 1 = 7.",
    }
    assert judged(card, None) == card
    assert judged(card, Verdict(0)) == card


def test_options_the_working_cannot_read_whole_judge_nothing() -> None:
    card = {
        "question": "How many grams in 2 kg?",
        "options": ["1,000", "2,000", "500", "1,500"],
        "answer": 1,
        "explanation": "2 × 1000 = 2000",
    }
    assert judged(card, None) == card


@pytest.mark.parametrize(
    "explanation",
    ["The correct answer is B.", "Answer: C", "(b) is right.", "B) holds."],
)
def test_an_explanation_naming_an_option_by_letter_any_way_keeps_the_order(
    explanation: str,
) -> None:
    card = {**_numbered(3), "explanation": explanation}
    assert shuffled(card) == card


@pytest.mark.parametrize("label", ["Question 1 of 3", "Question 1/3", "Exercise 1.2", "Q1"])
def test_a_label_that_does_not_count_is_left_as_written(label: str) -> None:
    earlier = [_reply({**_numbered(2), "label": "Question 2"})]
    card = {**_numbered(4), "label": label}
    [held] = practice_cards(held_cards(_reply(card), [None], earlier=earlier))
    assert held.label == label


def test_a_dropped_card_leaves_a_code_blocks_blank_lines_alone() -> None:
    code = "```python\ndef a():\n    pass\n\n\n\ndef b():\n    pass\n```"
    held = held_cards(_reply(_WATER, lead=f"Two functions:\n\n{code}"), [None])
    assert code in held
    assert "```quiz" not in held


async def test_the_pass_holds_the_cards_in_the_reply_language() -> None:
    from types import SimpleNamespace

    from app.modules.chat.quiz_check import hold_quiz_cards

    earlier = SimpleNamespace(role="assistant", content=_reply(_numbered(2)), id="earlier")
    redone = SimpleNamespace(role="assistant", content=_reply(_numbered(5)), id="redone")

    def state(text: str, *, enabled: bool = True, cancelled: bool = False) -> Any:
        return SimpleNamespace(
            text=text,
            was_cancelled=cancelled,
            settings=_settings().model_copy(update={"quiz_check_enabled": enabled}),
            ctx=SimpleNamespace(
                user=SimpleNamespace(locale="es"),
                user_message_content="dame otro",
                recent_messages=[earlier, redone],
                regenerate_backup=SimpleNamespace(message_id="redone"),
            ),
        )

    # The regenerated reply is no earlier card: the new one counts on from the one before it.
    [card] = practice_cards(await hold_quiz_cards(state(_reply(_numbered(3)))))
    assert card.label == "Exercise 2"
    # A card that goes, and no fresh card in its place, says so in the reply's language; a
    # stopped reply is left alone.
    none = AsyncMock(return_value=None)
    assert LEFT_OUT["es"] in await hold_quiz_cards(state(_reply(_WATER), enabled=False), fresh=none)
    assert await hold_quiz_cards(state(_reply(_WATER), cancelled=True)) == _reply(_WATER)
    # Its key confirmed by the server's form, the live Simplify 18/24 card stands, though
    # its working never reaches 3/4 (review of #2831).
    [kept] = practice_cards(await hold_quiz_cards(state(_reply(_SIMPLIFY_CARD))))
    assert kept.question == _SIMPLIFY_CARD["question"]


def test_a_card_whose_only_doubt_is_check_again_goes() -> None:
    card = {**_numbered(2), "explanation": "2 + 2 = 4... check again: 2 + 2 = 5."}
    assert judged(card, None) is None


# Second review of #2745.


def test_working_that_names_each_root_moves_no_key() -> None:
    card = {
        "question": "What is the larger root of $x^2 - 7x + 12 = 0$?",
        "options": ["4", "3", "7", "12"],
        "answer": 0,
        "explanation": "(x - 4)(x - 3) = 0, so the roots are x = 4 and x = 3.",
    }
    # Not moved to the server's option, and with no arithmetic to its key, not kept either.
    assert judged(card, Verdict(1)) is None


def test_options_with_no_decimal_are_held_by_value() -> None:
    card = {
        "question": "Two fair coins: the chance of two heads?",
        "options": ["1/4", "1/2", "3/4"],
        "answer": 0,
        "explanation": "P = 1/2 × 1/2 = 0.25",
    }
    assert judged(card, None) == card


@pytest.mark.parametrize(
    ("canonical", "options"),
    [
        ("x = -2 \\text{ or } x = 3", ["x = 3", "x = -2", "x = 6", "x = 1"]),  # "where x > 0"
        ("\\frac{3}{4}", ["3/4", "4/3", "6/8", "2/3"]),  # two options are the value
        ("2450.25 J", ["2450 J", "1225 J", "4900 J", "99 J"]),  # the option to fewer figures
        ("x = \\pm \\sqrt{2}", ["x = ±1.41", "x = ±2", "x = 1.41", "x = 2"]),
    ],
)
def test_no_verdict_where_an_option_may_be_the_value(canonical: str, options: list[str]) -> None:
    found = verdict(canonical, options)
    assert found is None or found.right is not None


def test_a_sign_only_slip_in_a_pure_number_is_still_wrong() -> None:
    assert verdict("x = -3", ["x = 3", "x = 6", "x = -6", "x = 12"]) == Verdict(None)


def test_a_repair_written_answer_is_no_working() -> None:
    card = {**_IRON, "answer": 1, "explanation": "The answer is 17.6 g FeS."}
    assert judged(card, Verdict(0)) is None


def test_a_check_that_confirms_the_key_is_teaching() -> None:
    card = {
        "question": "Solve $2x + 1 = 7$",
        "options": ["x = 3", "x = 4", "x = 2", "x = 6"],
        "answer": 0,
        "explanation": "2x = 6, so x = 3. Let's double-check: 2(3) + 1 = 7.",
    }
    assert judged(card, None) == card


@pytest.mark.parametrize(
    "explanation",
    ["La respuesta correcta es la A: 2+2=4.", "La bonne réponse est B.", "Правильный вариант C."],
)
def test_a_letter_in_any_language_keeps_the_order(explanation: str) -> None:
    card = {**_numbered(2), "explanation": explanation}
    assert shuffled(card) == card


def test_an_article_a_is_no_letter() -> None:
    card = {**_numbered(2), "explanation": "A sum of two twos is 4."}
    assert shuffled(card) != card


# Live, 2026-12-04: "Simplify 18/24" offered 3/4, 2/3, 6/8 and 9/12, three of them 0.75.
_SIMPLIFY_CARD: dict[str, Any] = {
    "question": "Simplify 18/24",
    "options": ["3/4", "2/3", "6/8", "9/12"],
    "answer": 0,
    "explanation": "Divide top and bottom by 6.",
}


async def test_the_hold_confirms_a_key_written_as_the_server_writes_it() -> None:
    """The hold's reading confirms the key 3/4; grading's gives no word, for a pick of 6/8
    is as right (review of #2831)."""
    held = await server_verdicts([_SIMPLIFY_CARD], _settings(), confirm_keys=True)
    graded = await server_verdicts([_SIMPLIFY_CARD], _settings())
    assert held == [Verdict(0)]
    assert graded == [None]


def _pass_state(text: str) -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(
        text=text,
        was_cancelled=False,
        settings=_settings().model_copy(update={"quiz_check_enabled": False}),
        ctx=SimpleNamespace(
            user=SimpleNamespace(locale="en"),
            user_message_content="give me a similar one to try",
            recent_messages=[],
            regenerate_backup=None,
        ),
    )


async def test_a_practice_reply_whose_every_card_went_gets_one_fresh_card() -> None:
    """Live chat, 2026-12-07: "give me a similar one to try" got only "I left out a practice
    question here…" (19 of ~250 practice replies in two weeks). One fresh card on the first
    card's idea, held the same way, takes the line's place."""
    from app.modules.chat.lesson.lesson_calls import QuizCard
    from app.modules.chat.quiz_check import hold_quiz_cards

    fresh = QuizCard(
        question="What is 7 + 7?",
        options=["14", "15", "13", "21"],
        answer=0,
        explanation="7 + 7 = 14.",
    )
    reply = _reply(_WATER) + "\nNext we'll find percent yield.\n"
    asked = AsyncMock(return_value=fresh)
    text = await hold_quiz_cards(_pass_state(reply), fresh=asked)
    assert text.index("```quiz") < text.index("Next we'll find percent yield.")
    [card] = practice_cards(text)
    assert card.question == "What is 7 + 7?"
    assert card.label == _WATER["label"]
    assert LEFT_OUT["en"] not in text
    # Asked on the card that went, never asking it again.
    called = asked.await_args
    assert called is not None
    assert called.args[1].question == _WATER["question"]
    assert called.args[2] == [_WATER["question"]]


async def test_a_fresh_card_that_goes_too_leaves_the_line() -> None:
    from app.modules.chat.lesson.lesson_calls import QuizCard
    from app.modules.chat.quiz_check import hold_quiz_cards

    # Its working ends on a value that is none of its options: it goes as the first did.
    wrong = QuizCard(
        question="What is 7 + 7?",
        options=["15", "13", "21"],
        answer=0,
        explanation="7 + 7 = 14.",
    )
    text = await hold_quiz_cards(_pass_state(_reply(_WATER)), fresh=AsyncMock(return_value=wrong))
    assert practice_cards(text) == []
    assert text.rstrip().endswith(LEFT_OUT["en"])


def _checked_state(text: str) -> Any:
    state = _pass_state(text)
    state.settings = _settings().model_copy(update={"quiz_check_enabled": True})
    return state


async def test_the_server_s_solve_judges_the_fresh_card() -> None:
    """The production path: the server's solve holds the fresh card, as it held the one that
    went (review of #2942). The card's key is on 15 though its working writes 14: only the
    server's solve, 7 + 7 = 14, moves the key there; with no solve the card would go."""
    from app.modules.chat.lesson.lesson_calls import QuizCard
    from app.modules.chat.quiz_check import hold_quiz_cards

    keyed_wrong = QuizCard(
        question="What is 7 + 7?",
        options=["14", "15", "21"],
        answer=1,
        explanation="7 + 7 = 14",
    )
    checked = await hold_quiz_cards(
        _checked_state(_reply(_WATER)), fresh=AsyncMock(return_value=keyed_wrong)
    )
    [card] = practice_cards(checked)
    assert card.right == "14"
    unchecked = await hold_quiz_cards(
        _pass_state(_reply(_WATER)), fresh=AsyncMock(return_value=keyed_wrong)
    )
    assert practice_cards(unchecked) == []


async def test_two_cards_that_went_leave_one_fresh_card_in_the_first_ones_place() -> None:
    from app.modules.chat.lesson.lesson_calls import QuizCard
    from app.modules.chat.quiz_check import hold_quiz_cards

    second = {
        **_WATER,
        "label": "Exercise 2",
        "question": str(_WATER["question"]).replace("6 grams", "8 grams"),
    }
    fresh = QuizCard(
        question="What is 7 + 7?",
        options=["14", "15", "13", "21"],
        answer=0,
        explanation="7 + 7 = 14.",
    )
    text = await hold_quiz_cards(
        _pass_state(_reply(_WATER, second)), fresh=AsyncMock(return_value=fresh)
    )
    [card] = practice_cards(text)
    assert card.question == "What is 7 + 7?"


async def test_a_fresh_card_the_chat_asked_before_is_not_shown() -> None:
    """Never a card the chat showed before (``practice_asked``'s guarantee, review of #2942)."""
    from app.modules.chat.lesson.lesson_calls import QuizCard
    from app.modules.chat.prompt_constants.practice import PRACTICE_ASKED_OPENING
    from app.modules.chat.quiz_cards import PracticeCard
    from app.modules.chat.quiz_check import hold_quiz_cards

    again = QuizCard(
        question="What is 7 + 7?",
        options=["14", "15", "13", "21"],
        answer=0,
        explanation="7 + 7 = 14.",
    )
    shown = PracticeCard("", again.question, tuple(again.options), again.answer).text
    state = _pass_state(_reply(_WATER))
    state.ctx.prompt_messages = [
        {"role": "system", "content": f"{PRACTICE_ASKED_OPENING}\n- {shown}"},
    ]
    writer = AsyncMock(return_value=again)
    text = await hold_quiz_cards(state, fresh=writer)
    assert practice_cards(text) == []
    assert text.rstrip().endswith(LEFT_OUT["en"])
    # The writer was told every listed card, and the one that went.
    called = writer.await_args
    assert called is not None
    assert called.args[2] == [shown, _WATER["question"]]


@pytest.mark.parametrize(
    "admits",
    [
        "so none of these options is correct; the correct value is 42.6%.",
        "which is not one of these choices; the right value is 42.6%.",
    ],
)
def test_a_card_that_says_its_own_options_are_wrong_goes(admits: str) -> None:
    """Live lesson, 2026-12-08: a card keyed to 17.0% whose explanation ends "so none of
    these options is correct; the correct value is 42.6%" was shown: only "none of the
    options" was read as the card talking about itself."""
    card = {
        "label": "Harder Practice",
        "question": (
            "For N₂ + 3H₂ → 2NH₃, you start with 28.0 g of N₂ and 5.0 g of H₂. The reaction "
            "produces 12.0 g of NH₃. What is the percent yield?"
        ),
        "options": ["57.0%", "28.5%", "82.4%", "17.0%"],
        "answer": 3,
        "explanation": (
            "Theoretical yield = 1.654 × 17.031 = 28.2 g. Percent yield = 12.0/28.2 × 100 = "
            f"42.6%, {admits}"
        ),
    }
    assert judged(card, None) is None


# Live lesson, 2026-12-08: keyed 2.82 g while its working said H₂ limits (none left), and
# then argued with its own key.
_DISOWNED_KEY = {
    "label": "Lesson 5 Practice",
    "question": (
        "For N₂ + 3H₂ → 2NH₃, you start with 42.0 g of N₂ and 9.0 g of H₂ and produce 20.0 g "
        "of NH₃. How much H₂ is left over?"
    ),
    "options": ["1.71 g", "2.82 g", "6.18 g", "4.80 g"],
    "answer": 1,
    "explanation": (
        "n(N₂) = 42.0/28.02 = 1.499 mol → 2.998 mol NH₃. n(H₂) = 9.0/2.016 = 4.464 mol → "
        "2.976 mol NH₃, so H₂ limits (theoretical yield = 50.7 g, percent yield = 39.4%). H₂ "
        "is fully used — but the question's answer key treats N₂ as limiting instead: 1.499 × "
        "3 = 4.497 mol H₂ used = 9.07 g, which exceeds the 9.0 g given, so check the ratio "
        "carefully. The listed correct option, 2.82 g, comes from N₂ being limited by 9.0 − "
        "6.18."
    ),
}


@pytest.mark.parametrize(
    "admits",
    [
        "but the question's answer key treats N₂ as limiting instead",
        "The listed correct option comes from N₂ being limited",
        "the keyed answer assumes N₂ runs out first",
        "the marked answer assumes N₂ runs out first",
    ],
)
def test_a_card_that_names_its_own_key_as_another_s_goes(admits: str) -> None:
    # Working that reaches the key (9.0 - 6.18 = 2.82 g): only the rule removes the card.
    card = {**_DISOWNED_KEY, "explanation": f"9.0 − 6.18 = 2.82 g of H₂ left; {admits}."}
    assert judged(card, None) is None
    assert judged(_DISOWNED_KEY, None) is None


@pytest.mark.parametrize(
    "explanation",
    [
        # Teaching words a right card uses about the subject, not its own key.
        "A key idea: the limiting reactant is the one that runs out first, here H₂.",
        "The given mass of H₂ is 9.0 g, so n(H₂) = 9.0/2.016 = 4.464 mol.",
        # Ruling options out (review of #2952).
        "Among the given answer choices, only H₂ runs out before N₂.",
        "Of the listed answer options, only H₂ runs out first.",
        # Words about the question, not the card (review 2 of #2952).
        "Check the given answer: H₂ runs out first, so the given answer is right.",
        "Hold the Option key and press E; H₂ runs out first.",
    ],
)
def test_words_near_the_key_s_that_teach_stay(explanation: str) -> None:
    card = {
        **_DISOWNED_KEY,
        "options": ["H₂", "N₂", "NH₃", "None"],
        "answer": 0,
        "explanation": explanation,
    }
    card["question"] = (
        "For N₂ + 3H₂ → 2NH₃ with 42.0 g of N₂ and 9.0 g of H₂, which reactant limits?"
    )
    assert judged(card, None) == card


@pytest.mark.parametrize(
    "explanation",
    [
        "Among these options, only a list can be changed in place.",
        "Tuples, strings and frozensets are immutable, so those options are incorrect; a list "
        "can change after it is created.",
    ],
)
def test_a_card_that_teaches_by_ruling_options_out_stays(explanation: str) -> None:
    """A lesson card on Python has no server verdict: its explanation ruling the other
    options out is teaching, not the card disowning itself (review of #2947)."""
    card = {
        "label": "Exercise 1",
        "question": "Which type can change after it is created?",
        "options": ["tuple", "list", "str", "frozenset"],
        "answer": 1,
        "explanation": explanation,
    }
    assert judged(card, None) == card


@pytest.mark.parametrize(
    ("options", "explanation"),
    [
        (
            ["4", "6", "8", "None of these"],
            "4, 6 and 8 are even, so none of these options is prime.",
        ),
        (["N₂", "O₂", "CO₂", "None of the above"], "None of these choices is a noble gas."),
    ],
)
def test_a_keyed_none_of_these_explained_as_such_stays(
    options: list[str], explanation: str
) -> None:
    """Its key names the others: "none of these options is prime" is its reason, not the card
    disowning itself (review of #2947)."""
    card = {
        "label": "Exercise 1",
        "question": "Which of these is the answer?",
        "options": options,
        "answer": 3,
        "explanation": explanation,
    }
    assert judged(card, None) == card


@pytest.mark.parametrize("confirm", [True, False])
@pytest.mark.parametrize(
    ("choices", "expected"),
    [
        (["54.1 g", "27.1 g", "9.0 g"], Verdict(None)),
        (["54.1 g", "53.6 g", "9.0 g"], Verdict(1)),
        (["54 g", "27 g", "9 g"], Verdict(0)),
        (["54 g", "53.6 g", "9 g"], None),
    ],
)
async def test_quiz_compares_options_before_display_rounding(
    confirm: bool, choices: list[str], expected: Verdict | None
) -> None:
    # Working reaches 53.62 g. Its rounded 54 g cannot confirm the more specific 54.1 g.
    card = {**_WATER, "options": choices}
    assert await server_verdicts([card], _settings(), confirm_keys=confirm) == [expected]


@pytest.mark.parametrize("confirm", [True, False])
@pytest.mark.parametrize(
    ("question", "choices", "expected"),
    [
        (
            "What is the mass of 3.0 mol of CO2?",
            ["1.3 × 10^2 g", "2.6 × 10^2 g", "65 g", "44 g"],
            Verdict(0),
        ),
        ("What is the mass of 4.0 mol of O2?", ["64 g", "130 g", "32 g"], Verdict(1)),
        ("What is the mass of 2.5 mol of NaCl?", ["150 g", "117 g", "29 g", "73 g"], Verdict(0)),
        # The unrounded value's own option comes first, whatever the card rounds to.
        ("What is the mass of 4.0 mol of O2?", ["128 g", "130 g", "32 g"], Verdict(0)),
    ],
)
async def test_an_option_rounded_as_the_card_rounds_is_right(
    confirm: bool, question: str, choices: list[str], expected: Verdict
) -> None:
    """Review of #3384: 132 g is no "130 g", so the card went and its right pick was
    graded wrong."""
    card = {**_WATER, "question": question, "options": choices, "answer": expected.right}
    assert await server_verdicts([card], _settings(), confirm_keys=confirm) == [expected]
