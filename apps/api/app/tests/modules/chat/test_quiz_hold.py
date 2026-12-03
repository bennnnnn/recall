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
