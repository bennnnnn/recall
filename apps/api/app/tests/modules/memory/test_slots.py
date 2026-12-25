"""A slot is kept only when its fact answers it, and its answer is in the user's words.

The owner's memory (2026-11-21/22) held "User earns an annual income of 200k" filed under
name, so it replaced their name; "User's name is Binne" from "Why did you write my name in
lower case"; and "User identifies as female" from "With female", picking a voice. Test
accounts held an exam, a car and a rent rise as where they live.
"""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.modules.memory import slots
from app.modules.memory.grounding import SourceLine, ground_fact, said_of_themselves
from app.modules.memory.pass_writes import Asks, MemorySnapshot, compose_writes
from app.modules.memory.recheck import SavedFact, _Reading, judge, verdict_values
from app.modules.memory.schemas import MEMORY_SLOTS, MemoryFactOp
from app.modules.memory.slots import answered_slot, frame_words, sensitive_slots
from app.modules.memory.writes_repository import _retire_same_slot
from app.tests.fakes import fake_session

_NOW = datetime(2026, 11, 22, tzinfo=UTC)


def test_every_slot_but_the_favourites_has_its_question():
    assert set(slots._ASKS) | {"name"} == MEMORY_SLOTS


@pytest.mark.parametrize(
    ("slot", "fact"),
    [
        ("name", "User's name is Sara"),
        ("name", "User goes by Alex"),
        ("home", "User lives in Denver"),
        ("home", "User now lives in Lyon"),
        ("home", "User is in Toronto"),
        ("home", "User is vegetarian and lives in Denver"),
        ("hometown", "User is originally from Addis Ababa"),
        ("school", "User is a third-year medical student"),
        ("school", "User is in 10th grade"),
        ("job", "User works as a nurse"),
        ("job", "User is a lawyer"),
        ("job", "User is an accountant at Deloitte"),
        ("age", "User is 34 years old"),
        ("age", "User is 34"),
        ("age", "User is a business owner in his 50s"),
        ("gender", "User identifies as female"),
        ("gender", "User is a woman"),
        ("relationship_status", "User is married with two kids"),
        ("relationship_status", "User's wife is named Hana"),
        ("religion", "User is Muslim"),
        ("favorite_color", "User's favourite colour is blue"),
    ],
)
def test_a_fact_that_answers_its_slot_keeps_it(slot, fact):
    assert answered_slot(slot, fact) == slot


@pytest.mark.parametrize(
    ("slot", "fact"),
    [
        # The owner's and test accounts' rows.
        ("name", "User earns an annual income of 200k"),
        ("name", "The user does not go by the name Priya"),
        ("name", "User has a sister named Maria who lives in Lisbon"),
        ("home", "User has an exam on Monday, Nov 25, 2026"),
        ("home", "User owns a 2014 Honda Civic (FWD) that makes a clicking noise"),
        ("home", "User's rent increased by approximately $100 per month"),
        ("home", "User's boyfriend helps fix technical issues"),
        ("relationship_status", "User's grandson is visiting on Saturday"),
        # Someone else's answer to the question.
        ("home", "User's sister lives in Lisbon"),
        ("age", "User has a 7-year-old son"),
        ("age", "User is 2 months behind on rent"),
        ("gender", "User has a female cat"),
        ("religion", "User practices English every day"),
        ("favorite_color", "User's favorite food is pizza"),
        # Not a slot at all.
        ("project", "User is building an app"),
    ],
)
def test_a_fact_that_does_not_answer_its_slot_is_kept_in_none(slot, fact):
    assert answered_slot(slot, fact) is None


def _lines(*texts: str) -> list[SourceLine]:
    return [SourceLine(text=text, message_id=uuid4()) for text in texts]


def _ground(fact: str, quote: str, line: str, slot: str | None, english: bool = True):
    return ground_fact(
        quote=quote,
        fact=fact,
        stated_as="own_life",
        about="user",
        lines=_lines(line),
        explicit_remember=False,
        english=english,
        slot=answered_slot(slot, fact),
    )


@pytest.mark.parametrize("slot", ["name", None])
def test_a_quote_with_the_question_and_no_answer_states_nothing(slot):
    grounding = _ground(
        "User's name is Binne", "my name", "Why did you write my name in lower case", slot
    )
    assert grounding.line is None
    assert grounding.reason == "its quote does not give the answer"


@pytest.mark.parametrize(
    ("fact", "quote", "line"),
    [
        ("User's name is Bini Smith", "my brother Smith", "my brother Smith is visiting"),
        ("User's name is Bini Smith", "Smith", "Smith"),
    ],
)
def test_a_name_only_partly_said_names_no_one(fact, quote, line):
    """Every word of one name the fact gives is in the quote (review, #2539)."""
    assert _ground(fact, quote, line, "name").line is None


@pytest.mark.parametrize(
    ("fact", "quote", "line", "slot"),
    [
        ("User's name is Sara", "My name is Sara", "My name is Sara, by the way", "name"),
        ("User goes by Alex", "Call me Alex", "Call me Alex from now on", "name"),
        ("User's name is Biniam", "Biniam", "Biniam", "name"),
        ("User's name is Bini Smith", "I'm Bini Smith", "hey, I'm Bini Smith", "name"),
        ("User's name is Bini; also goes by Bee", "call me Bee", "just call me Bee", "name"),
        ("User's name is Sara", "ስሜ ሳራ ነው", "ስሜ ሳራ ነው", "name"),
        ("User lives in Toronto", "Toronto", "Toronto", "home"),
        ("User is in 10th grade", "grade 10", "I'm in grade 10 this year", "school"),
        ("User works as a nurse", "i work as a nurse", "also i work as a nurse lol", "job"),
        ("User is a student", "I'm a student", "I'm a student", "school"),
        ("User's favorite colour is blue", "blue", "my fav colour? blue", "favorite_colour"),
    ],
)
def test_a_quote_that_gives_the_answer_holds_its_fact(fact, quote, line, slot):
    assert _ground(fact, quote, line, slot).line is not None


def test_another_persons_name_is_held_by_its_quote_and_names_no_one():
    grounding = _ground(
        "User's friend is named Daniel",
        "My friend's name is Daniel",
        "My friend's name is Daniel",
        None,
    )
    assert grounding.line is not None
    assert not frame_words("User's friend is named Daniel", None)


@pytest.mark.parametrize("slot", ["gender", None])
def test_a_picked_option_is_no_gender(slot):
    grounding = _ground("User identifies as female", "With female", "With female", slot)
    assert grounding.line is None
    assert grounding.reason == "not said by the user about themselves"


@pytest.mark.parametrize(
    ("fact", "quote", "line", "slot"),
    [
        (
            "User is a woman",
            "I'm a 29-year-old woman",
            "I'm a 29-year-old woman, heart rate?",
            "gender",
        ),
        ("User is 34 years old", "34", "I'm 34", "age"),
        ("User is Muslim", "I'm Muslim", "I'm Muslim, so no pork recipes please", "religion"),
        ("User is married", "married", "im married with two kids", "relationship_status"),
        (
            "User's wife is named Hana",
            "wife's name is Hana",
            "Remember my wife's name is Hana",
            None,
        ),
        # Another language: the model's reading stands.
        ("User is a woman", "Je suis une femme", "Je suis une femme", "gender"),
    ],
)
def test_a_sensitive_answer_said_about_themselves_is_kept(fact, quote, line, slot):
    english = not line.startswith("Je ")
    assert _ground(fact, quote, line, slot, english=english).line is not None


def test_a_bare_age_answers_with_no_first_person_are_not_kept():
    assert _ground("User is 34 years old", "34", "34", "age").line is None
    assert sensitive_slots("User has a 7-year-old son", None) == frozenset()
    assert said_of_themselves("ስሜ ሳራ ነው")


def _snapshot(*facts: dict[str, str], include_sensitive: bool = True) -> MemorySnapshot:
    return MemorySnapshot(
        memory_enabled=True,
        include_sensitive=include_sensitive,
        existing_facts={uuid4(): fact["text"] for fact in facts},
        prompt_facts=list(facts),
    )


def _compose(said: list[str], ops: list[dict], *existing: dict[str, str], history=False):
    lines = "\n".join(f"User: {text}" for text in said)
    writes, _ = compose_writes(
        _snapshot(*existing),
        lines,
        Asks.of(lines),
        [
            MemoryFactOp.model_validate(
                {"op": "add", "confidence": 0.9, "stated_as": "own_life", "about": "user", **op}
            )
            for op in ops
        ],
        chat_id=uuid4(),
        from_history=history,
        min_confidence=0.5,
        sources=_lines(*said),
    )
    return writes


_NAME = {"type": "profile", "topic": "profile", "text": "User's name is Bini", "slot": "name"}


def test_an_income_filed_under_name_is_saved_in_no_slot():
    writes = _compose(
        ["0 debt, 200k a year"],
        [{"text": "User earns an annual income of 200k", "quote": "200k a year", "slot": "name"}],
        _NAME,
    )
    assert [(w.text, w.slot) for w in writes] == [("User earns an annual income of 200k", None)]


def test_the_owners_name_and_gender_rows_are_not_written():
    writes = _compose(
        ["Why did you write my name in lower case", "With female"],
        [
            {"text": "User's name is Binne", "quote": "my name", "slot": "name"},
            {"text": "User identifies as female", "quote": "With female", "slot": "gender"},
        ],
    )
    assert writes == []


def test_a_wrong_slot_saved_earlier_holds_no_question_for_an_earlier_chat():
    """The history scan only fills gaps: an income filed under name is no name."""
    income = {"type": "fact", "topic": "notes", "text": "User earns 200k a year", "slot": "name"}
    op = {"text": "User's name is Bini", "quote": "my name is Bini", "slot": "name"}
    writes = _compose(["hi, my name is Bini"], [op], income, history=True)
    assert [(w.text, w.slot) for w in writes] == [("User's name is Bini", "name")]
    assert _compose(["hi, my name is Bini"], [op], _NAME, history=True) == []


def _fact(text: str, slot: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(), text=text, slot=slot, status="active", superseded_at=None, superseded_by_id=None
    )


def test_a_fact_filed_in_a_slot_it_does_not_answer_neither_replaces_nor_is_replaced():
    name = _fact("User's name is Bini", "name")
    income = _fact("User earns an annual income of 200k", "name")
    _retire_same_slot([name, income], income)
    assert name.status == "active"
    _retire_same_slot([name, income], name)
    assert income.status == "active"
    newer = _fact("User goes by Bee", "name")
    _retire_same_slot([name, income, newer], newer)
    assert (name.status, income.status) == ("superseded", "active")


def _saved(text: str, slot: str | None = None) -> SavedFact:
    return SavedFact(
        id=uuid4(),
        text=text,
        created_at=_NOW,
        confirmed_at=_NOW,
        source_chat_id=uuid4(),
        slot=slot,
    )


def test_recheck_mutes_the_owners_name_and_gender_rows_and_clears_the_income_slot():
    lines = _lines("Why did you write my name in lower case", "With female", "0 debt, 200k a year")

    def read(fact: SavedFact, quote: str, slot: str | None):
        reading = _Reading(fact=1, quote=quote, stated_as="own_life", about="user", slot=slot)
        return judge(fact, reading, story=False, lines=lines, english=True)

    name = read(_saved("User's name is Binne", "name"), "my name", "name")
    gender = read(_saved("User identifies as female", "gender"), "With female", "gender")
    income_fact = _saved("User earns an annual income of 200k", "name")
    income = read(income_fact, "200k a year", "name")
    assert (name.keep, gender.keep, income.keep) == (False, False, True)
    assert income.slot is None
    assert verdict_values(income) == {
        "source_message_id": lines[2].message_id,
        "slot": None,
    }
    assert verdict_values(name) == {"status": "muted"}


def test_recheck_keeps_a_saved_slot_the_reading_left_out():
    lines = _lines("I live in Denver")
    fact = _saved("User lives in Denver", "home")
    verdict = judge(
        fact,
        _Reading(fact=1, quote="I live in Denver", stated_as="own_life", about="user"),
        story=False,
        lines=lines,
        english=True,
    )
    assert verdict.slot == "home"
    assert verdict_values(verdict) == {"source_message_id": lines[0].message_id}


@pytest.mark.asyncio
async def test_the_extraction_prompt_shows_only_a_slot_its_fact_answers():
    from app.modules.memory.extraction_workflow import load_memory_snapshot

    rows = [
        SimpleNamespace(
            id=uuid4(), type="fact", topic="notes", text=text, last_confirmed_at=None, slot=slot
        )
        for text, slot in (
            ("User earns an annual income of 200k", "name"),
            ("User lives in Denver", "home"),
        )
    ]
    with (
        patch(
            "app.modules.memory.extraction_workflow.users_repo.get_by_id",
            AsyncMock(
                return_value=MagicMock(
                    memory_enabled=True,
                    memory_include_sensitive=True,
                    memory_edited_at=None,
                    memory_on_since=None,
                )
            ),
        ),
        patch(
            "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
            AsyncMock(return_value=rows),
        ),
    ):
        snapshot = await load_memory_snapshot(fake_session(), uuid4())
    assert [fact.get("slot") for fact in snapshot.prompt_facts] == [None, "home"]


def test_a_fact_that_names_the_user_is_held_by_the_name_itself():
    """Live eval: "User's name is Bini; User is a 29-year-old woman" from "I'm a 29-year-old
    woman" shares the age with its quote and names the user from saved memory."""
    fact = "User's name is Bini; User is a 29-year-old woman"
    line = "I'm a 29-year-old woman, what's a healthy resting heart rate for me?"
    assert _ground(fact, "I'm a 29-year-old woman", line, "name").line is None


def test_a_quote_that_says_more_than_the_question_keeps_the_models_expansion():
    """Review: "I live in NYC" says more than "live"; the model's expansion stands."""
    fact = "User lives in New York City"
    assert _ground(fact, "I live in NYC", "I live in NYC", "home").line is not None
    assert _ground(fact, "I live", "I live", "home").line is None


def test_remember_stands_for_the_first_person_on_its_line():
    grounding = ground_fact(
        quote="married, two kids",
        fact="User is married with two kids",
        stated_as="own_life",
        about="user",
        lines=_lines("Please remember: married, two kids"),
        explicit_remember=True,
        slot="relationship_status",
    )
    assert grounding.line is not None


def test_a_new_nickname_beside_the_saved_name_is_held_by_the_nickname():
    """Live eval: "call me Bee" on an account whose memory names them Bini."""
    fact = "User's name is Bini; also goes by Bee."
    line = "Just call me Bee from now on"
    assert _ground(fact, line, line, "name").line is not None


@pytest.mark.parametrize(
    ("fact", "said", "asked", "kept"),
    [
        ("User is 34 years old", "34", "Happy to tailor it. How old are you?", True),
        ("User is married", "married", "Are you married, or single?", True),
        ("User is Muslim", "Muslim", "What religion do you follow, if any?", True),
        (
            "User identifies as female",
            "With female",
            "Would you like a male or a female voice?",
            False,
        ),
        ("User is 34 years old", "34", "How many slices should I plan for?", False),
        # A long line is no short answer: it must speak in the first person.
        (
            "User is 34 years old",
            "34 but that is not the point here really",
            "How old are you?",
            False,
        ),
    ],
)
def test_a_short_answer_to_their_own_question_is_said_about_themselves(fact, said, asked, kept):
    """Review: a bare "34" to "How old are you?" was saved before the first-person check."""
    grounding = ground_fact(
        quote=said,
        fact=fact,
        stated_as="own_life",
        about="user",
        lines=[SourceLine(text=said, message_id=uuid4(), asked=asked)],
        explicit_remember=False,
    )
    assert (grounding.line is not None) is kept


@pytest.mark.parametrize(
    ("context", "said", "asked"),
    [
        # The reply before the first unread line asks it.
        ([("user", "plan my week"), ("assistant", "Happy to tailor it. How old are you?")],
         ["34"], ["Happy to tailor it. How old are you?"]),
        # A reply over several lines keeps its closing question (review, #2539).
        ([("assistant", "Happy to tailor it.\n\nHow old are you?")], ["34"],
         ["Happy to tailor it.\n\nHow old are you?"]),
        # A line that gives none ("6pm") still answers the question before it: the "42"
        # after it answers nothing (Gemini review, #2539).
        ([("assistant", "How old are you?")], ["6pm", "42"], [""]),
        # The context ends on the user: no question.
        ([("user", "hi")], ["34"], [""]),
    ],
)  # fmt: skip
@pytest.mark.asyncio
async def test_a_pass_reads_its_first_line_with_the_question_before_it(context, said, asked):
    from app.modules.memory import extract_backlog

    rows = [
        SimpleNamespace(id=uuid4(), role="user", created_at=_NOW.replace(minute=i), content=text)
        for i, text in enumerate(said)
    ]
    with (
        patch.object(
            extract_backlog.chat_history, "user_lines_since", AsyncMock(return_value=rows)
        ),
        patch.object(
            extract_backlog.chat_history,
            "messages_before",
            # The messages before the last unread row: the context, then the rows before it.
            AsyncMock(
                return_value=[
                    SimpleNamespace(
                        id=uuid4(), role=r, content=c, created_at=_NOW.replace(hour=1, minute=i)
                    )
                    for i, (r, c) in enumerate(context)
                ]
                + rows[:-1]
            ),
        ),
        patch.object(extract_backlog, "get_redis_client", MagicMock(return_value=_no_cursor())),
    ):
        read = await extract_backlog.expand_memory_extract_transcript(
            AsyncMock(), user_id=uuid4(), chat_id=uuid4(), fallback_transcript=""
        )
    assert [line.asked for line in read.sources] == asked


def _no_cursor() -> MagicMock:
    redis = MagicMock()
    redis.get = AsyncMock(return_value=None)
    return redis


def test_a_lagging_pass_reads_its_second_line_with_the_question_before_it():
    """A pass that reads "Hi" and "34" together keeps the question asked between them
    (``extract_backlog`` fills each line's ``asked``), so the bare answer stands (#2539)."""
    lines = "User: Hi\nUser: 34"
    op = MemoryFactOp.model_validate(
        {"op": "add", "confidence": 0.9, "stated_as": "own_life", "about": "user", "slot": "age",
         "text": "User is 34 years old", "quote": "34"}
    )  # fmt: skip
    hi, answer = _lines("Hi", "34")
    for asked, kept in (("Hi! How old are you?", True), ("", False)):
        writes, _ = compose_writes(
            _snapshot(), lines, Asks.of(lines), [op], chat_id=uuid4(), from_history=False,
            min_confidence=0.5, sources=[hi, replace(answer, asked=asked)], earlier="",
        )  # fmt: skip
        assert [(w.text, w.slot) for w in writes] == (
            [("User is 34 years old", "age")] if kept else []
        )


def _update(slot: str | None, text: str, new_slot: str | None) -> str | None:
    from typing import Any, cast

    from app.modules.memory.writes_repository import _apply_update

    fact = SimpleNamespace(text="old", topic="profile", slot=slot, sensitivity="normal")
    write = SimpleNamespace(
        topic="profile", type="profile", confidence=0.9, sensitivity="normal", importance=3,
        source_chat_id=None, source_message_id=None, slot=new_slot,
    )  # fmt: skip
    _apply_update(cast(Any, fact), cast(Any, write), text)
    return fact.slot


def test_a_reworded_fact_keeps_only_a_slot_its_new_text_answers() -> None:
    """A slot filed before the check ("User earns 180k" under name) is cleared once the
    fact is reworded; one the new text answers stays (review, #2539)."""
    assert _update("name", "User earns 200k a year", None) is None
    assert _update("name", "User's name is Bini", None) == "name"
    assert _update(None, "User lives in Toronto", "home") == "home"


@pytest.mark.parametrize(
    ("fact", "slot"),
    [
        ("User is a computer science major", "school"),
        ("User is a 10th grader", "school"),
        ("User is a high schooler", "school"),
        ("User is a nurse who works at Denver Health", "job"),
    ],
)
def test_common_ways_to_say_a_school_or_job_keep_their_slot(fact, slot) -> None:
    """Phrasings the memory model writes (review, #2539)."""
    assert answered_slot(slot, fact) == slot


def test_the_repository_keeps_only_a_slot_the_text_answers() -> None:
    """A write built outside the pass (an instruction, a stated fact) is held too."""
    assert _update(None, "User earns 200k a year", "name") is None


@pytest.mark.parametrize(
    ("fact", "slot"),
    [
        ("User is a nurse", "job"),
        ("User is an accountant at Deloitte", "job"),
        ("User is a nurse and is 30", "job"),
        ("User is a director of engineering at Stripe", "job"),
        ("User is a senior software engineer at Google.", "job"),
        ("User is a junior developer", "job"),
        # A word another question claims only describes the noun (Claude review, #2539).
        ("User is a male nurse", "job"),
        ("User is a female software engineer at Google", "job"),
        ("User is a Christian counselor", "job"),
        ("User is a 30-year-old nurse", "job"),
        ("User is a senior at NYU", "school"),
        ("User is a high school senior", "school"),
        ("User's wife is named Hana", "relationship_status"),
        ("The user's partner is Sam", "relationship_status"),
    ],
)
def test_a_job_named_outright_keeps_its_slot(fact, slot) -> None:
    assert answered_slot(slot, fact) == slot


@pytest.mark.parametrize(
    ("fact", "slot"),
    [
        # A noun tied to something else names no job (Claude and Gemini review, #2539).
        ("User is a fan of jazz", "job"),
        ("User is a big fan of jazz", "job"),
        ("User is a member of the choir", "job"),
        ("User is a mother of two", "job"),
        ("User is an expert on wine", "job"),
        ("User is a mentor to new hires", "job"),
        # A noun another question claims.
        ("User is a student at MIT", "job"),
        ("User is a teenager", "job"),
        ("User is a woman", "job"),
        ("User is a Christian", "job"),
        ("User is a widow", "job"),
        ("User is a junior developer", "school"),
        # "User's" is followed by its own noun: someone else's home or marriage.
        ("User's family lives in Lisbon", "home"),
        ("User's newly married sister lives in Lisbon", "relationship_status"),
        # A partner word answers only of the user's own partner.
        ("User is friendly and wife of the manager", "relationship_status"),
        ("User's brother's wife is a doctor", "relationship_status"),
    ],
)
def test_a_noun_that_names_no_job_is_kept_in_none(fact, slot) -> None:
    assert answered_slot(slot, fact) is None


@pytest.mark.parametrize(
    ("quote", "fact", "slot", "gives"),
    [
        ("I live in the US", "User lives in the United States", "home", True),
        ("I live in L.A.", "User lives in Los Angeles", "home", True),
        ("I work in IT", "User works in information technology", "job", True),
        ("I live", "User lives in Denver", "home", False),
    ],
)
def test_initials_the_model_writes_out_give_the_answer(quote, fact, slot, gives) -> None:
    """ "the US" folds to the filler "us" and "L.A." to single letters (Gemini, #2539)."""
    from app.modules.memory.grounding import quote_gives_answer

    assert quote_gives_answer(quote, fact, slot=slot) is gives


def test_the_eval_reads_each_line_with_the_question_before_it() -> None:
    """``memory_extract_eval`` builds its lines the way a live pass does (Gemini, #2539)."""
    from app.modules.memory.extract_backlog import lines_after

    (line,) = lines_after([("user", "plan my week"), ("assistant", "How old are you?")],
                          [(uuid4(), "user", "34")])  # fmt: skip
    assert line.asked == "How old are you?"


@pytest.mark.parametrize(
    ("slot", "fact", "kept"),
    [
        ("job", "User has a new job at Stripe", True),
        ("job", "User started a role at Shopify", True),
        ("job", "User has been working at Google", True),
        ("home", "User has lived in Denver for 3 years", True),
        ("home", "User has been living in Denver", True),
        ("relationship_status", "User has been married for 10 years", True),
        # A past home, an errand and a visit answer nothing now.
        ("home", "User had lived in Paris", False),
        ("job", "User has a job interview on Monday", False),
        ("home", "User has been to Paris", False),
        ("age", "User has a 7-year-old son", False),
    ],
)
def test_the_perfect_and_a_new_job_answer_their_slot(slot, fact, kept) -> None:
    """ "has lived", "has a new job" (Claude review, #2539)."""
    assert (answered_slot(slot, fact) == slot) is kept


@pytest.mark.parametrize(
    ("slot", "fact", "kept"),
    [
        # "User's" then the question's own noun and what it is.
        ("home", "User's home is in Denver", True),
        ("age", "User's age is 34", True),
        ("job", "User's current job is at Stripe", True),
        ("religion", "User's religion is Islam", True),
        ("gender", "User's pronouns are she/her", True),
        ("school", "User's major is biology", True),
        # Someone or something else of theirs (Gemini review, #2539).
        ("relationship_status", "User's married sister lives in Lisbon", False),
        ("job", "User's work hours are 9 to 5", False),
        ("job", "User's retired father lives in Florida", False),
        ("home", "User's home office has a standing desk", False),
        # Going somewhere is no school; going to one is.
        ("school", "User goes to the gym every morning", False),
        ("school", "User goes to church", False),
        ("school", "User goes to Lincoln High School", True),
        # A verb before the noun is no gender.
        ("gender", "User is dating a woman", False),
        ("gender", "User is adopting a female cat", False),
        ("gender", "User is a trans woman", True),
    ],
)
def test_what_a_possessive_or_a_verb_says_is_held_to_the_user(slot, fact, kept) -> None:
    assert (answered_slot(slot, fact) == slot) is kept


def test_dating_a_woman_answers_only_whether_they_are_seeing_someone() -> None:
    """ "Dating a woman" to "Are you seeing anyone?" is no gender (Gemini review, #2539)."""
    assert sensitive_slots("User is dating a woman", "relationship_status") == {
        "relationship_status"
    }


@pytest.mark.parametrize(
    ("quote", "fact", "named"),
    [
        ("call me", "User is called Binne", "name"),
        ("where I live", "User lives in Denver", None),
        ("my job", "User has a job at Uber", "job"),
    ],
)
def test_the_question_the_model_or_the_fact_asks_answers_nothing(quote, fact, named) -> None:
    """The words of the slot the model named, kept or not, and of every question the fact
    answers, give no answer (Gemini review, #2539)."""
    from app.modules.memory.grounding import quote_gives_answer

    assert not quote_gives_answer(quote, fact, slot=answered_slot(named, fact), named=named)


@pytest.mark.parametrize(
    ("slot", "fact", "kept"),
    [
        # What was so is no answer now (Gemini review, #2539).
        ("home", "User previously lived in Paris", False),
        ("home", "User lived in Paris in 2020", False),
        ("home", "User's home was in Paris", False),
        ("job", "User formerly worked at Google", False),
        ("job", "User worked at Google", False),
        ("job", "User has worked as a nurse", True),
        # A project, a workout, a run or a car is no job.
        ("job", "User is working on a budgeting app", False),
        ("job", "User works out daily", False),
        ("job", "User runs every morning before work", False),
        ("job", "User owns a 2014 Honda Civic", False),
        ("job", "User is working at Google", True),
        # A job named with its place or its field.
        ("job", "User is a history teacher in Madrid", True),
        ("job", "User is a nurse in the ICU", True),
        ("job", "User is a lawyer specializing in contract law", True),
        ("job", "User is an expert in wine", False),
    ],
)
def test_a_slot_is_answered_now_and_for_a_living(slot, fact, kept) -> None:
    assert (answered_slot(slot, fact) == slot) is kept


def test_a_line_of_a_user_whose_app_is_not_in_english_is_the_models_to_read() -> None:
    """ "Soy musulmán, no como cerdo" holds an English "no" and no English "I" (#2539)."""
    assert said_of_themselves("Soy musulmán, no como cerdo", english=False)
    assert said_of_themselves("34", english=False)
    assert not said_of_themselves("With female")


@pytest.mark.parametrize(
    ("line", "theirs"),
    [
        ("Estoy casado", True),
        ("Ich bin verheiratet", True),
        ("I'm married", True),
        ("With female", False),
        ("female", False),
    ],
)
def test_an_english_app_reads_a_foreign_line_as_the_models(line, theirs) -> None:
    """Several words, none English: the model's to read (Claude review, #2539)."""
    assert said_of_themselves(line) is theirs
