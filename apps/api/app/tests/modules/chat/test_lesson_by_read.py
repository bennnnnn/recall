"""A lesson is what the message asks for, not what its words look like.

Round 2 (sofia, 2026-12-06): "enséñame una foto de la plaza mayor de chinchón" (Spanish
"show me", also "teach me") got "### Lesson 1" and a quiz in place of the photo (#37), while
"my textbook is in english so lets do this in english. teach me osmolarity vs osmolality"
got a two-sentence answer and no lesson: its opening read as a disclosure only (#44).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.lesson.lesson_layout import (
    prompt_lesson_layout,
    reconcile_lesson_layout,
    without_lesson,
)
from app.modules.chat.prompt.prompt_format import _style_format_hints
from app.modules.chat.prompt_constants import PERSONAL_DISCLOSURE_HINT, TEACHING_HINT
from app.modules.chat.prompt_constants.teaching import TEACH_CONTRACT
from app.modules.chat.turn_prep.context import StreamContext

_PHOTO_ASK = "enséñame una foto de la plaza mayor de chinchón"
_TEACH_44 = (
    "my textbook is in english so lets do this in english. teach me osmolarity vs osmolality"
)


def _ctx(line: str) -> SimpleNamespace:
    prompt = [
        {"role": "system", "content": f"Rules.\n\n{TEACHING_HINT}\n\nMore rules."},
        {"role": "system", "content": TEACH_CONTRACT},
        {"role": "user", "content": line},
    ]
    return SimpleNamespace(prompt_messages=prompt, user_message_content=line)


def _read(picture: str) -> TurnDecision:
    return TurnDecision.model_validate({"live": False, "subject": "everyday", "picture": picture})


def _apply(ctx: SimpleNamespace, read: TurnDecision | None) -> None:
    reconcile_lesson_layout(cast(StreamContext, ctx), read)


@pytest.mark.parametrize("picture", ["photo", "image"])
@pytest.mark.parametrize(
    "line",
    [
        _PHOTO_ASK,
        # Review of #2874: "algunos" and a count before the picture.
        "enséñame algunos dibujos de dinosaurios",
        "enséñame 3 fotos de perros",
    ],
)
def test_a_picture_the_read_asks_for_is_no_lesson(picture: str, line: str) -> None:
    ctx = _ctx(line)
    assert prompt_lesson_layout(ctx.prompt_messages) == "teaching"
    _apply(ctx, _read(picture))
    assert prompt_lesson_layout(ctx.prompt_messages) is None
    system = " ".join(m["content"] for m in ctx.prompt_messages if m["role"] == "system")
    assert TEACHING_HINT not in system and "Rules." in system and "More rules." in system
    assert ctx.prompt_messages[-1] == {"role": "user", "content": line}


@pytest.mark.asyncio
async def test_the_turns_read_takes_the_lesson_away() -> None:
    """``decide_from_the_read`` runs the check, before anything else reads the layout."""
    from app.modules.chat.decision.decided_turn import decide_from_the_read
    from app.tests.fakes import isolated_settings
    from app.tests.modules.chat.test_decided_photo_and_draft import _read as _settled
    from app.tests.modules.chat.test_decided_photo_and_draft import _turn

    system = f"Rules.\n\n{TEACHING_HINT}\n\n{TEACH_CONTRACT}\n\nMore rules."
    ctx = _turn(_PHOTO_ASK, _settled(picture="photo", seen=True), system, [])
    assert prompt_lesson_layout(ctx.prompt_messages) == "teaching"
    await decide_from_the_read(ctx, isolated_settings(image_search_enabled=True))
    assert prompt_lesson_layout(ctx.prompt_messages) is None


@pytest.mark.parametrize("read", [None, _read("none"), _read("diagram")])
def test_a_teach_me_keeps_its_lesson_unless_the_read_says_picture(
    read: TurnDecision | None,
) -> None:
    ctx = _ctx("enséñame la ósmosis")
    _apply(ctx, read)
    assert prompt_lesson_layout(ctx.prompt_messages) == "teaching"


def test_a_lesson_beside_a_photo_keeps_its_lesson() -> None:
    """Two requests: the lesson is one of them."""
    ctx = _ctx("teach me about ancient Rome and also show me a photo of the Colosseum")
    _apply(ctx, _read("photo"))
    assert prompt_lesson_layout(ctx.prompt_messages) == "teaching"


def test_without_lesson_drops_a_note_it_empties() -> None:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": TEACH_CONTRACT},
        {"role": "user", "content": "hi"},
    ]
    assert without_lesson(messages) == [{"role": "user", "content": "hi"}]


def test_a_teach_me_after_a_disclosure_is_a_lesson() -> None:
    line = _TEACH_44
    hints = _style_format_hints(query_text=line, is_day_plan=False, minimal_personal_context=False)
    assert TEACHING_HINT in hints
    assert PERSONAL_DISCLOSURE_HINT not in hints


def test_a_disclosure_alone_keeps_its_pack() -> None:
    hints = _style_format_hints(
        query_text="my textbook is in english", is_day_plan=False, minimal_personal_context=False
    )
    assert PERSONAL_DISCLOSURE_HINT in hints


@pytest.mark.parametrize(
    "line",
    [
        "teach me about volcanoes with pictures",
        "teach me about different dog breeds, show me photos",
        "enséñame la ósmosis y quiero aprender con fotos",
        # "enséñame" teaching, not showing a picture (review of #2874).
        "enséñame sobre los volcanes con fotos",
        "enséñame la historia de Roma y también una foto del Coliseo",
        "enséñame una foto del Coliseo y también enséñame la historia de Roma",
    ],
)
def test_a_teach_verb_that_only_teaches_keeps_its_lesson_beside_a_photo(line: str) -> None:
    """Only a verb that also means "show" ("enséñame") can ask for the photo alone (review
    of #2874)."""
    ctx = _ctx(line)
    _apply(ctx, _read("photo"))
    assert prompt_lesson_layout(ctx.prompt_messages) == "teaching"


def test_a_programming_lesson_s_contract_goes_with_it() -> None:
    from app.modules.chat.prompt_constants.teaching import programming_lesson_contract

    line = "enséñame una foto del logo de python"
    contract = programming_lesson_contract(line)
    assert contract
    ctx = _ctx(line)
    ctx.prompt_messages.insert(-1, {"role": "system", "content": f"Rules.\n\n{contract}"})
    _apply(ctx, _read("photo"))
    system = " ".join(m["content"] for m in ctx.prompt_messages if m["role"] == "system")
    assert contract not in system and "Rules." in system


def test_the_disclosure_section_leaves_a_teach_me_alone() -> None:
    """#44's opening is a disclosure, and the context section that repeats the disclosure
    hint beside the message held it too (review of #2874)."""
    from app.modules.chat.prompt.prompt_sections import CONTEXT_SECTIONS

    section = next(rule for rule in CONTEXT_SECTIONS if rule.name == "personal_disclosure")
    turn = SimpleNamespace(query=_TEACH_44, play=False)
    assert not section.applies(cast(Any, turn))
    turn.query = "my textbook is in english so lets do this in english"
    assert section.applies(cast(Any, turn))


@pytest.mark.parametrize(
    "line",
    [
        "my brother keeps trying to teach me poker but i hate it",
        "my boss wants to teach me excel this weekend",
        # Someone else's "teach me", in a sentence of its own (review of #2874).
        "My grandma is from Mexico! She wants to teach me Spanish this summer.",
        "My dad is a chess coach. He keeps offering to teach me but I'm not interested.",
    ],
)
def test_a_disclosure_that_mentions_teaching_keeps_its_pack(line: str) -> None:
    """A teach-me inside the telling asks for nothing (review of #2874): only a sentence of
    its own after the disclosure (#44) is a request."""
    from app.modules.chat.prompt.prompt_sections import CONTEXT_SECTIONS

    section = next(rule for rule in CONTEXT_SECTIONS if rule.name == "personal_disclosure")
    assert section.applies(cast(Any, SimpleNamespace(query=line, play=False)))
    hints = _style_format_hints(query_text=line, is_day_plan=False, minimal_personal_context=False)
    assert PERSONAL_DISCLOSURE_HINT in hints


@pytest.mark.parametrize(
    "line",
    [
        "I failed my chemistry test. Can you teach me moles?",
        "Suspendí el examen. Enséñame la ósmosis",
        "मैं परीक्षा में फेल हो गया। मुझे पायथन सिखाओ",
        "Sınavdan kaldım. Bana kimya öğret.",
    ],
)
def test_the_users_own_ask_after_a_disclosure_is_a_lesson(line: str) -> None:
    from app.modules.turn_reading.personal import teach_me_after_a_disclosure

    assert teach_me_after_a_disclosure(line)


@pytest.mark.parametrize(
    ("line", "subject", "follow", "expected"),
    [
        ("i don't get b. why didn't you divide the voltage?", "physics", "explain", None),
        ("Walk me through the substitution", "maths", "explain", None),
        ("I'm confused about the coefficients", "chemistry", "more", None),
        ("I don't understand recursion", "code", "none", "walkthrough"),
        ("Teach me about circuits", "physics", "explain", "teaching"),
    ],
)
async def test_clarifying_previous_work_does_not_start_a_lesson(
    line: str, subject: str, follow: str, expected: str | None
) -> None:
    from app.modules.chat.decision.decided_turn import decide_from_the_read
    from app.modules.chat.lesson.lesson_layout import lesson_contract
    from app.modules.chat.prompt_constants.teaching import LESSON_CONTRACT, WALKTHROUGH_HINT
    from app.tests.fakes import isolated_settings
    from app.tests.modules.chat.test_decided_photo_and_draft import _read as settled
    from app.tests.modules.chat.test_decided_photo_and_draft import _turn

    hints = _style_format_hints(query_text=line, is_day_plan=False, minimal_personal_context=False)
    system = "\n\n".join(["Keep units.", *hints, *lesson_contract(hints)])
    recent = [SimpleNamespace(role="assistant", content="(a) 2 ohms. (b) 2 A and 4 A.")]
    ctx = _turn(line, settled(subject=subject, follow=follow), system, recent)
    assert prompt_lesson_layout(ctx.prompt_messages) == (
        "teaching" if expected == "teaching" else "walkthrough"
    )
    await decide_from_the_read(ctx, isolated_settings())
    assert prompt_lesson_layout(ctx.prompt_messages) == expected
    rules = "\n".join(m["content"] for m in ctx.prompt_messages if m["role"] == "system")
    assert "Keep units." in rules
    if expected is None:
        assert LESSON_CONTRACT not in rules and WALKTHROUGH_HINT not in rules
    assert [m["content"] for m in ctx.prompt_messages if m["role"] == "user"] == [line]


def test_walkthrough_without_an_earlier_reply_keeps_its_lesson() -> None:
    from app.modules.chat.prompt_constants.teaching import LESSON_CONTRACT

    ctx = _ctx("I'm confused about the first step")
    ctx.prompt_messages[0:2] = [{"role": "system", "content": LESSON_CONTRACT}]
    _apply(ctx, _read("none").model_copy(update={"follow": "explain"}))
    assert prompt_lesson_layout(ctx.prompt_messages) == "walkthrough"
