"""A forget holds: the user's forget lines are kept and read, and a remember in any language
keeps a private fact (live chat round 2, 2026-12-06)."""

from uuid import uuid4

import pytest

from app.modules.memory import forget_asks, llm, pass_reads, yes_reads
from app.modules.memory.grounding import SourceLine
from app.modules.memory.ops import EXPLICIT_IMPORTANCE
from app.modules.memory.pass_writes import forget_lines, writes_from_ops
from app.modules.memory.schemas import MemoryFactOp
from app.modules.memory.writes_repository import MemoryFactWrite

_FLAT = "quiero COMPRAR un piso en Madrid antes de 2030 con una entrada de 40.000 €. guárdalo"
_JOB = "vale. y deja de mencionar mi trabajo porfa, ya bastante tengo con el hospital"


async def test_forget_lines_are_kept_oldest_first_once_each_and_cleared():
    user = uuid4()
    await forget_asks.note_forget_ask(user, "forget the cover letter thing")
    await forget_asks.note_forget_ask(user, f"  {_JOB}  ")
    await forget_asks.note_forget_ask(user, "forget the cover letter thing")
    assert await forget_asks.forget_asks(user) == (_JOB, "forget the cover letter thing")
    await forget_asks.clear_forget_asks(user)
    assert await forget_asks.forget_asks(user) == ()


async def test_only_the_newest_forget_lines_are_kept():
    user = uuid4()
    for index in range(25):
        await forget_asks.note_forget_ask(user, f"forget thing {index}")
    kept = await forget_asks.forget_asks(user)
    assert len(kept) == 20
    assert kept[0] == "forget thing 5" and kept[-1] == "forget thing 24"


async def test_past_chat_snippets_carry_the_forget_lines_after_them():
    user = uuid4()
    assert await forget_asks.holding_back(user, "[1] User: I work at Sip & Grind") == (
        "[1] User: I work at Sip & Grind"
    )
    await forget_asks.note_forget_ask(user, "stop mentioning my job")
    held = await forget_asks.holding_back(user, "[1] User: I work at Sip & Grind")
    assert held.endswith(f"{forget_asks.HELD_BACK}\n- stop mentioning my job")
    # No snippets: nothing to hold back, and nothing added.
    assert await forget_asks.holding_back(user, "") == ""


def test_the_extraction_reads_the_forget_lines_only_when_there_are_some():
    plain = llm._extract_input("[]", "User: hola", from_history=False, earlier="")
    assert llm.FORGOTTEN_RULE not in plain
    held = llm._extract_input("[]", "User: hola", from_history=False, earlier="", forgotten=[_JOB])
    assert llm.FORGOTTEN_RULE in held and _JOB in held
    assert held.index(_JOB) < held.index("User: hola")


@pytest.mark.parametrize("raw", [True, "yes", "maybe"])
def test_the_models_own_remember_is_never_taken(raw):
    """Asked inside the extraction, the model said remember of "I watch porn every night":
    only the server's two reads of the line set it (``pass_reads``)."""
    op = MemoryFactOp.model_validate(
        {"op": "add", "text": "User wants a flat", "confidence": 0.9, "remember": raw}
    )
    assert op.remember is False


def _flat_op(*, remember: bool, quote: str = "quiero COMPRAR un piso en Madrid") -> MemoryFactOp:
    op = MemoryFactOp.model_validate(
        {
            "op": "add",
            "topic": "goals",
            "text": "User wants to buy a flat in Madrid before 2030",
            "confidence": 0.9,
            "sensitivity": "finance",
            "quote": quote,
            "stated_as": "own_life",
            "about": "user",
        }
    )
    return op.model_copy(update={"remember": remember})


@pytest.mark.parametrize(
    ("op", "kept"),
    [
        # "guárdalo": the rules read only English, the model's read keeps it.
        (_flat_op(remember=True), True),
        # A private fact nobody asked to keep stays out with sensitive topics off.
        (_flat_op(remember=False), False),
        # The ask must be in a line the pass read.
        (_flat_op(remember=True, quote="I want a flat in Paris"), False),
    ],
)
def test_a_remember_in_any_language_keeps_a_private_fact(op, kept):
    writes, _ = writes_from_ops(
        [op],
        chat_id=uuid4(),
        explicit_remember=False,
        include_sensitive=False,
        min_confidence=0.5,
        transcript=f"User: {_FLAT}",
        sources=[SourceLine(text=_FLAT)],
        english=False,
    )
    assert bool(writes) is kept
    if kept:
        assert writes[0].importance == EXPLICIT_IMPORTANCE


def test_a_forget_the_model_read_is_kept_as_the_users_line():
    """ "Deja de mencionar mi trabajo" is read by no rule; the model's delete quotes it, and
    the line is kept whether or not it named a saved fact. A delete quoting words the user
    never wrote keeps nothing."""
    ops = [
        MemoryFactOp.model_validate(
            {"op": "delete", "confidence": 1.0, "quote": "deja de mencionar mi trabajo"}
        ),
        MemoryFactOp.model_validate(
            {"op": "delete", "confidence": 1.0, "quote": "forget my cat", "match_text": "cat"}
        ),
        MemoryFactOp.model_validate(
            {"op": "add", "confidence": 1.0, "text": "User works", "quote": "mi trabajo"}
        ),
    ]
    assert forget_lines(ops, [SourceLine(text=_JOB)]) == [_JOB]


def test_a_read_holds_only_when_both_reads_say_yes():
    both = yes_reads._Answers(items=[{"item": 1, "yes": "yes"}, {"item": 2, "yes": "yes"}])
    one = yes_reads._Answers(items=[{"item": 1, "yes": "yes"}, {"item": 2, "yes": "no"}])
    assert yes_reads._agreed(2, [both, one]) == [True, False]
    # A read that failed changes nothing.
    assert yes_reads._agreed(2, [both, None]) == [False, False]


def _answers(*flags: bool):
    calls: list[str] = []

    async def read(_settings, rules, texts):
        # As ``both_say_yes``: nothing to read makes no call.
        if texts:
            calls.append(rules)
        return list(flags[: len(texts)])

    return read, calls


async def test_a_plan_labelled_finance_is_kept_as_normal(monkeypatch):
    read, calls = _answers(True)
    monkeypatch.setattr(pass_reads, "both_say_yes", read)
    ops = await pass_reads.settled_ops(
        object(),
        [_flat_op(remember=False)],
        sources=[SourceLine(text=_FLAT)],
        include_sensitive=False,
        explicit_remember=False,
    )
    assert ops[0].sensitivity == "normal" and not ops[0].remember
    assert calls == [yes_reads.PLANS_NOT_MONEY]


async def test_a_private_fact_is_kept_when_its_line_asks_to_keep_it(monkeypatch):
    # Not a plan (money held), and the line asks to keep it.
    flags = iter([[False], [True]])

    async def read(_settings, rules, texts):
        # As ``both_say_yes``: nothing to read (no delete here) makes no call.
        return next(flags) if texts else []

    monkeypatch.setattr(pass_reads, "both_say_yes", read)
    ops = await pass_reads.settled_ops(
        object(),
        [_flat_op(remember=False)],
        sources=[SourceLine(text=_FLAT)],
        include_sensitive=False,
        explicit_remember=False,
    )
    assert ops[0].sensitivity == "finance" and ops[0].remember


async def test_a_passing_restatement_of_a_forget_is_not_written(monkeypatch):
    read, calls = _answers(True, False)
    monkeypatch.setattr(pass_reads, "both_say_yes", read)
    writes = [
        MemoryFactWrite(
            op="add",
            type="fact",
            text="User works night shifts",
            confidence=1.0,
            source_quote="turnos de noche",
        ),
        MemoryFactWrite(
            op="add", type="fact", text="User has an exam", confidence=1.0, source_quote="examen"
        ),
        # What the user asked to keep is news, never read.
        MemoryFactWrite(
            op="add",
            type="fact",
            text="User works at Sip & Grind",
            confidence=1.0,
            importance=EXPLICIT_IMPORTANCE,
        ),
    ]
    kept, gone = await pass_reads.without_restated(
        object(), writes, forgotten=[_JOB], sources=[SourceLine(text="turnos de noche, examen")]
    )
    assert [write.text for write in kept] == ["User has an exam", "User works at Sip & Grind"]
    assert gone == 1
    assert _JOB in calls[0]
    # With nothing forgotten, nothing is read.
    read, calls = _answers(True)
    monkeypatch.setattr(pass_reads, "both_say_yes", read)
    assert (await pass_reads.without_restated(object(), writes, forgotten=[], sources=[]))[1] == 0
    assert calls == []


async def test_a_delete_keeps_its_line_as_a_forget_only_when_it_asks_for_one(monkeypatch):
    """ "Deja de mencionar mi trabajo" asks; "I sold my car" is news the model deleted on,
    never a forget to hold."""
    sold = "I sold my car last week"
    ops = [
        MemoryFactOp.model_validate({"op": "delete", "confidence": 1.0, "quote": quote})
        for quote in ("deja de mencionar mi trabajo", sold)
    ]
    read, calls = _answers(True, False)
    monkeypatch.setattr(pass_reads, "both_say_yes", read)
    asked = await pass_reads.asked_forgets(
        object(), ops, [SourceLine(text=_JOB), SourceLine(text=sold)]
    )
    assert asked == [_JOB]
    assert calls == [yes_reads.ASKS_TO_FORGET]


async def test_a_delete_its_line_has_nothing_to_do_with_goes(monkeypatch):
    """ "I told u to stop bringing up my job" deleted "User's girlfriend is Mia" (live chat
    round 2): a model delete both reads call stray is dropped; the job's delete stays."""
    line = "i told u to stop bringing up my job. and did u save that i hate emojis in homework?"
    ops = [
        MemoryFactOp.model_validate(
            {
                "op": "delete",
                "confidence": 1.0,
                "quote": "stop bringing up my job",
                "match_text": name,
            }
        )
        for name in ("User's girlfriend is Mia", "User works at Sip & Grind")
    ]
    # The model may name the fact in ``text``: the writer deletes by it all the same.
    ops[0] = ops[0].model_copy(update={"match_text": None, "text": "User's girlfriend is Mia"})
    seen: list[list[str]] = []

    async def read(_settings, rules, texts):
        if rules == yes_reads.STRAY_DELETE:
            seen.append(list(texts))
            return ["Mia" in text for text in texts]
        return [False] * len(texts)

    monkeypatch.setattr(pass_reads, "both_say_yes", read)
    kept = await pass_reads.settled_ops(
        object(),
        ops,
        sources=[SourceLine(text=line)],
        include_sensitive=False,
        explicit_remember=False,
    )
    assert [op.match_text or op.text for op in kept] == ["User works at Sip & Grind"]
    assert seen == [
        [
            f"fact: User's girlfriend is Mia | message: {line}",
            f"fact: User works at Sip & Grind | message: {line}",
        ]
    ]
