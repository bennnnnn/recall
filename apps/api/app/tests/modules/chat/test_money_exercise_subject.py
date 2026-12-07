"""A money exercise set out as homework is maths in the Decider's subject question.

STEM round, 2026-12-06 (lena n88): "€5000 is invested at 4% per year compounded monthly. How
much after 3 years?" was read money: the savings card, emoji, no A = P(1 + r/n)^(nt) working
and a false note that monthly compounding was assumed. The criteria are measured on
``tests/behavior/money_corpus.json`` (``money_eval``), whose ``ex-`` rows are such exercises:
over 3 runs the turn's money went from 204/222 to 212/222, the eight exercises (English,
Spanish, after a maths chat) read maths every time, and the user's own money as before. The
text read (``turn_decision_prompt``) is left as it was: told the same, it read "72 months" and
"The interest is 6" after a car loan as maths.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.modules.chat.decision.decider_read import QUESTIONS

_CORPUS = Path(__file__).parents[2] / "behavior" / "money_corpus.json"


def test_the_subject_question_calls_a_money_exercise_maths() -> None:
    criteria = QUESTIONS["subject"]["criteria"]
    assert "money exercise set out as homework" in criteria["maths"]
    assert criteria["money"].startswith("the user's own money")


def test_the_corpus_holds_the_real_turn_as_no_money_card() -> None:
    rows = {row["id"]: row for row in json.loads(_CORPUS.read_text())}
    n88 = "€5000 is invested at 4% per year compounded monthly. How much after 3 years?"
    assert rows["ex-01"]["prompt"] == n88 and rows["ex-01"]["expect"] == "none"
    # The same line after lena's discount question, as it came.
    assert rows["ex-08"]["prompt"] == n88 and rows["ex-08"]["history"]
    # The user's own money stays the card's.
    assert rows["own-ex-01"]["expect"] == "request"
