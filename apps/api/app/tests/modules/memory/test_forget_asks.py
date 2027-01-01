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
    none = yes_reads._Answers(items=[{"item": 1, "yes": "no"}, {"item": 2, "yes": "no"}])
    # Both yes, both no, or a disagreement (None): only a both-yes holds a label, and only
    # a both-no is a plain no (a restatement read's "news", ``pass_reads``).
    assert yes_reads._agreed(2, [both, one]) == [True, None]
    assert yes_reads._agreed(2, [none, one]) == [None, False]
    # A read that failed, or left an item out, says nothing.
    assert yes_reads._agreed(2, [both, None]) == [None, None]
    assert yes_reads._agreed(2, [both, yes_reads._Answers(items=[{"item": 1, "yes": "yes"}])]) == [
        True,
        None,
    ]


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
    calls: list[str] = []
    options: list[dict[str, object]] = []

    async def answer(_settings, rules, texts, **given):
        calls.append(rules)
        options.append(given)
        # The night shift is a restatement; the exam both reads call news.
        return [True if "night" in text else False for text in texts]

    monkeypatch.setattr(pass_reads, "both_answer", answer)
    remember = "remember I work at Sip & Grind"
    line = "turnos de noche, examen"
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
        # Its own line asks to keep it: news, never read.
        MemoryFactWrite(
            op="add",
            type="fact",
            text="User works at Sip & Grind",
            confidence=1.0,
            importance=EXPLICIT_IMPORTANCE,
            source_quote=remember,
        ),
        # Another line's "remember" in the same pass exempts nothing (review of #2876).
        MemoryFactWrite(
            op="add",
            type="fact",
            text="User works night shifts again",
            confidence=1.0,
            importance=EXPLICIT_IMPORTANCE,
            source_quote="night shift again",
        ),
    ]
    sources = [
        SourceLine(text=line),
        SourceLine(text=remember),
        SourceLine(text="night shift again tomorrow"),
    ]
    restated = await pass_reads.without_restated(
        object(), writes, forgotten=[_JOB], sources=sources
    )
    assert [write.text for write in restated.kept] == [
        "User has an exam",
        "User works at Sip & Grind",
    ]
    assert restated.gone == 2
    assert [write.text for write in restated.news] == [
        "User has an exam",
        "User works at Sip & Grind",
    ]
    assert _JOB in calls[0]
    # The rules quote the user's forget lines: never marked for the prompt cache.
    assert options[0] == {"fixed_rules": False}
    # With nothing forgotten, nothing is read.
    calls.clear()
    nothing = await pass_reads.without_restated(object(), writes, forgotten=[], sources=[])
    assert (nothing.gone, nothing.news, calls) == (0, [], [])


async def test_a_hold_ends_only_on_news_naming_its_line(monkeypatch):
    """A fact told again as news names its forget line by letter, both reads naming the
    same line; a pass that reads a forget line itself ends no hold."""
    forgotten = ["stop mentioning my job", "forget about my dog"]
    seen: list[list[str]] = []

    options: list[dict[str, object]] = []

    async def name(_settings, rules, texts, **given):
        seen.append(list(texts))
        options.append(given)
        return [frozenset({2}) if "puppy" in text else frozenset() for text in texts]

    async def notes(_settings, lines):
        return ["their job", "their dog"] if lines == forgotten else None

    monkeypatch.setattr(pass_reads, "both_name_lines", name)
    monkeypatch.setattr(pass_reads, "forget_notes", notes)
    news = [
        MemoryFactWrite(
            op="add",
            type="fact",
            text="User has a puppy named Max",
            confidence=1.0,
            source_quote="we got a puppy",
        ),
        MemoryFactWrite(
            op="add",
            type="fact",
            text="User does not want their job mentioned",
            confidence=1.0,
            source_quote="stop mentioning my job",
        ),
    ]
    puppy = [SourceLine(text="we got a puppy called Max")]
    retired = await pass_reads.retired_forgets(object(), news, forgotten=forgotten, sources=puppy)
    assert retired == ["forget about my dog"]
    # The facts alone: a message may mention a forgotten thing in passing.
    assert seen == [["User has a puppy named Max", "User does not want their job mentioned"]]
    # The rules quote the user's notes: never marked for the prompt cache.
    assert options == [{"fixed_rules": False}]
    # A pass that reads a forget line itself ends no hold, whatever else it says.
    seen.clear()
    beside = [*puppy, SourceLine(text=forgotten[0])]
    assert (
        await pass_reads.retired_forgets(object(), news, forgotten=forgotten, sources=beside) == []
    )
    assert seen == []
    # No note of what the lines forget (a failed read): no hold ends.
    other = ["forget my car"]
    assert await pass_reads.retired_forgets(object(), news, forgotten=other, sources=puppy) == []
    assert seen == []


def test_the_retire_read_matches_facts_to_what_each_line_forgets_not_its_other_words():
    rules = yes_reads.retires_forget_rules(["their job", "their dog"])
    assert "A: their job\nB: their dog" in rules


def test_the_retire_read_names_lines_by_letter_and_both_must_agree():
    assert [yes_reads._line_number(x) for x in ("A", "b", "none", "", "AB", "1")] == [
        1,
        2,
        0,
        0,
        0,
        0,
    ]
    a = yes_reads._Picks(items=[{"item": 1, "lines": ["A", "C"]}, {"item": 2, "lines": ["B"]}])
    b = yes_reads._Picks(items=[{"item": 1, "lines": ["c", "a"]}, {"item": 2, "lines": []}])
    c = yes_reads._Picks(items=[{"item": 1, "lines": ["A"]}])
    # Only the lines both reads named; a read that failed names none.
    assert yes_reads._same_lines(2, [a, b]) == [frozenset({1, 3}), frozenset()]
    assert yes_reads._same_lines(2, [a, c]) == [frozenset({1}), frozenset()]
    assert yes_reads._same_lines(2, [a, None]) == [frozenset(), frozenset()]


def test_a_private_forget_line_is_never_shown_to_a_reply():
    assert forget_asks._private("forget that I have depression")
    assert not forget_asks._private("stop mentioning my job")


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


@pytest.mark.parametrize("fixed", [True, False])
async def test_both_reads_pass_on_whether_their_rules_are_fixed(monkeypatch, fixed):
    """``both_answer`` and ``both_name_lines`` hand ``fixed_rules`` to every read's call:
    False keeps rules that quote the user's own lines unmarked for the prompt cache."""
    from app.core.config import Settings
    from app.gateways import litellm_gateway
    from app.modules.memory import yes_reads

    seen: list[bool] = []

    async def complete(**kwargs):
        seen.append(kwargs["fixed_instructions"])
        return None

    monkeypatch.setattr(litellm_gateway, "complete_structured", complete)
    settings = Settings(_env_file=None, mock_llm_enabled=False)
    await yes_reads.both_answer(settings, "rules", ["a fact"], fixed_rules=fixed)
    await yes_reads.both_name_lines(settings, "rules", ["a fact"], fixed_rules=fixed)
    assert seen and set(seen) == {fixed}


@pytest.mark.parametrize("second", [True, False, None])
async def test_only_agreed_local_preferences_drop_from_a_mixed_line(monkeypatch, second):
    line = "For this chat no questions. In general I like short replies. I work at a cafe."
    ops = [
        MemoryFactOp.model_validate({"confidence": 1.0, **fields})
        for fields in [
            {
                "op": "update",
                "type": "preference",
                "text": "Avoid questions",
                "quote": "no questions",
            },
            {
                "op": "add",
                "topic": "preferences",
                "text": "Use short replies",
                "quote": "I like short replies",
            },
            {"op": "add", "text": "User works at a cafe", "quote": "I work at a cafe"},
        ]
    ]
    seen = []

    async def read(settings, rules, schema, texts, *, fixed_rules=True):
        seen.append((rules, list(texts)))
        answer = True if len(seen) == 1 else second
        if answer is None:
            return None
        return schema.model_validate(
            {"items": [{"item": 1, "yes": answer}, {"item": 2, "yes": False}]}
        )

    monkeypatch.setattr(yes_reads, "_read", read)
    monkeypatch.setattr(yes_reads.mock_llm, "should_mock_llm", lambda _: False)
    kept = await pass_reads.settled_ops(
        object(),
        ops,
        sources=[SourceLine(text=line), SourceLine(text="Remember my dog's birthday.")],
        include_sensitive=False,
        explicit_remember=False,
    )
    assert (
        seen
        == [(yes_reads.LOCAL_PREFERENCE, [f"fact: {op.text} | message: {line}" for op in ops[:2]])]
        * 2
    )
    assert kept == (ops[1:] if second else ops)
