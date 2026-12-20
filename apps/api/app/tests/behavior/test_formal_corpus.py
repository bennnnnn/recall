"""The translated questions the formal reader is measured on (``formal_corpus/translated``).

600 STEM corpus questions in Amharic, Arabic, Spanish, French and Hindi, kept from the model
reader experiment for the formal reader's next subjects. Each names its corpus entry, whose
answer the eval uses, so an id that no longer exists in the corpus would be measured against
nothing: every one must still be there.
"""

from __future__ import annotations

import json

import pytest

from app.tests.behavior.formal_eval import TRANSLATED_DIR, translated_questions
from app.tests.behavior.stem_sweep import load
from app.tests.fakes import isolated_settings

_SUBJECTS = {"math": "math", "physics": "physics", "chemistry": "chemistry"}


@pytest.mark.parametrize("path", sorted(TRANSLATED_DIR.glob("*.json")), ids=lambda p: p.stem)
def test_every_translated_question_names_a_corpus_entry(path) -> None:
    items = json.loads(path.read_text(encoding="utf-8"))
    assert items
    for item in items:
        ids = {entry.id for entry in load(_SUBJECTS[item["subject"]])}
        assert item["id"] in ids, f"{path.stem}: {item['id']}"
        assert item["prompt"].strip()


def test_the_physics_questions_carry_their_corpus_answers() -> None:
    questions = translated_questions("physics")
    assert {q.set for q in questions} == {
        f"{lang}-reader" for lang in ("am", "ar", "es", "fr", "hi")
    }
    assert len(questions) >= 150


def test_every_casual_rewording_keeps_its_corpus_entry_and_numbers() -> None:
    """The casual rewordings the cross-check is measured on (``cross_check_eval``): each
    names its corpus entry, carries its answer, and keeps every number of its question."""
    from app.tests.behavior.cross_check_eval import QA_CASES, numbers_kept
    from app.tests.behavior.cross_check_eval import load as casual

    entries = {entry.id: entry for entry in load("physics")}
    items = casual()
    assert len(items) >= 300
    assert {item["id"] for item in items} >= {case["id"] for case in QA_CASES}
    for item in items:
        if item["source"].startswith("qa-"):
            continue
        entry = entries[item["source"]]
        assert tuple(item["answer"]) == entry.answers[0], item["id"]
        assert numbers_kept(entry.prompt, item["prompt"]), item["id"]


def test_formal_eval_uses_a_relation_result_with_no_model_answer() -> None:
    import json

    from app.services.formal.solve import solve_formal
    from app.tests.behavior.formal_eval import READERS, Question, Row, choose
    from app.tests.services.test_formal_relations import DISCOUNT_QUESTION, discount_problem

    setup = discount_problem()
    setup.asked[0].answer = None
    server = json.loads(solve_formal(setup.model_dump_json(), DISCOUNT_QUESTION))
    assert server["from_relations"] and server["answers"][0]["agrees"] is None
    server["right"] = True
    row = Row(Question("discount", "regression", DISCOUNT_QUESTION, (100, "currency:$")))
    row.model["draft"] = False
    row.formal[READERS[0]] = server
    assert choose(row, "draft", READERS[0], escalate=False) is True

    row.formal[READERS[0]] = {**server, "from_relations": False}
    row.formal[READERS[-1]] = server
    assert choose(row, "draft", READERS[0], escalate=True) is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reported", "cost"),
    [
        # The provider said what it charged: that is the read's cost, as live counts it.
        ({"input": 1000, "output": 100, "cost_nano_usd": 2_500_000}, 0.0025),
        # It said nothing: ``charge_response`` priced the tokens at the catalog.
        ({"input": 1_000_000, "output": 0, "cost_nano_usd": 150_000_000}, 0.15),
        # No response at all (a timeout): nothing was charged.
        ({}, 0.0),
    ],
)
async def test_a_reads_cost_is_its_charge_when_the_provider_reported_one(
    monkeypatch, reported, cost
) -> None:
    """#3146 review: the eval priced every read at the catalog's list price, which put a
    DeepSeek read at about a quarter of what live now counts."""
    from app.modules.physics import formal_read
    from app.tests.behavior import formal_eval

    async def read(_settings, _prompt, *, model_alias, usage: dict[str, int]):
        usage.update(reported)
        return None

    monkeypatch.setattr(formal_read, "read_physics_setup", read)
    question = formal_eval.Question(id="q", set="s", prompt="A ball falls", answer=(1.0, "m"))
    result = await formal_eval.formal(isolated_settings(), "smart-chat", question)
    assert result["solved"] is False
    assert result["cost"] == pytest.approx(cost)
