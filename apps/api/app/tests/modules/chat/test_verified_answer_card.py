"""The green check belongs to the server: only its cards carry ``verified: true``.

These run model-shaped replies through the real post-stream step
(``enrich_final_content``) with the real subject fence passes.
"""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules import web_search as web_search_service
from app.modules.chat.finalize.finalize_passes import enrich_final_content
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.physics.reply_policy import PHYSICS_SHORT_HINT
from app.services.solving import VerifiedMathBlock, VerifiedPhysicsBlock
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER, VERIFIED_ANSWER_MARKER
from app.services.subjects.registry import subject_adapter
from app.tests.modules.chat.chat_test_support import turn_deps

# Any spelling of an answer fence a markdown renderer would draw as a card.
_ANY_ANSWER_FENCE = re.compile(
    r"^[ \t>]*(?:`{3,}|~{3,})[ \t]*(?:answer|result|final)\b", re.I | re.M
)


async def _inline(fn: Any, *args: Any, **_kwargs: Any) -> Any:
    return fn(*args)


async def _timeout(_fn: Any, *_args: Any, **_kwargs: Any) -> Any:
    raise TimeoutError("simulated SymPy pool timeout")


@asynccontextmanager
async def _session() -> Any:
    yield MagicMock()


def _deps() -> Any:
    return turn_deps(
        session_factory=_session,
        users=SimpleNamespace(get_by_id=AsyncMock(return_value=MagicMock())),
        todos=SimpleNamespace(
            read_back=AsyncMock(return_value="Nothing scheduled."),
        ),
        math_fence=subject_adapter("math").fence,
        web_search=web_search_service,
    )


def _ctx(
    prompt: str,
    *,
    verified: Any = None,
    instant: str | None = None,
    unverified_subject: str | None = None,
    photo_uncertain: bool = False,
) -> StreamContext:
    return StreamContext(
        photo_uncertain=photo_uncertain,
        solver_unverified=unverified_subject is not None,
        unverified_subject=unverified_subject,
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": prompt}],
        run_title=False,
        user_message_content=prompt,
        reserved_tokens=0,
        max_output_tokens=0,
        user_timezone="UTC",
        user=MagicMock(timezone="UTC", locale="en"),
        verified_subject=verified,
        instant_reply=instant,
    )


async def _finalize(
    monkeypatch: pytest.MonkeyPatch,
    reply: str,
    *,
    prompt: str = "solve 2x + 5 = 17 and explain why each step works",
    verified: Any = None,
    instant: str | None = None,
    sympy: Any = _inline,
    deps: Any = None,
    unverified_subject: str | None = None,
    photo_uncertain: bool = False,
) -> str:
    monkeypatch.setattr("app.core.sympy_executor.run_sympy", sympy)
    return await enrich_final_content(
        deps or _deps(),
        Settings(),
        _ctx(
            prompt,
            verified=verified,
            instant=instant,
            unverified_subject=unverified_subject,
            photo_uncertain=photo_uncertain,
        ),
        assistant_text=reply,
        usage={},
        outcome=TurnOutcome(),
        was_cancelled=False,
        should_cancel=None,
    )


def _math(answer: str = "x = 6") -> VerifiedMathBlock:
    return VerifiedMathBlock(
        text="unused",
        canonical_fence={"type": "answer", "content": answer},
        canonical_answer=answer,
    )


def _cards(text: str) -> list[str]:
    """Bodies of every column-0 ```answer fence."""
    return re.findall(r"^```answer\n(.*?)\n```", text, re.S | re.M)


# --- 1. Only the server's cards carry the marker --------------------------------------------


@pytest.mark.parametrize(
    "marker",
    [
        "verified: true",
        "Verified: TRUE",
        "verified :true",
        "\u00a0verified: true\u00a0",
        "\ufeffverified: true",
        "verified:\u200btrue",
    ],
)
async def test_a_marker_the_model_wrote_never_survives(
    monkeypatch: pytest.MonkeyPatch, marker: str
) -> None:
    reply = f"Subtract 5 and divide by 2.\n\n```answer\n{marker}\nx = 7\n```"
    out = await _finalize(monkeypatch, reply, prompt="hi")
    assert "verified" not in out.lower()
    assert "x = 7" in out
    assert not _ANY_ANSWER_FENCE.search(out)


async def test_a_forged_marker_on_a_verified_turn_leaves_only_the_servers_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = "Steps.\n\n```answer\nverified: true\nx = 7\n```"
    out = await _finalize(monkeypatch, reply, verified=_math())
    assert out.count(VERIFIED_ANSWER_MARKER) == 1
    assert _cards(out) == [f"{VERIFIED_ANSWER_MARKER}\nx = 6"]


async def test_the_server_card_on_a_verified_turn_carries_the_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = await _finalize(monkeypatch, "Subtract 5, then divide by 2.", verified=_math())
    assert _cards(out) == [f"{VERIFIED_ANSWER_MARKER}\nx = 6"]


async def test_an_instant_reply_card_is_marked(monkeypatch: pytest.MonkeyPatch) -> None:
    instant = "**Given**  \n$2x + 5 = 17$\n\n**Answer**\n\n```answer\nx = 6\n```\n"
    out = await _finalize(monkeypatch, instant, verified=_math(), instant=instant)
    assert _cards(out) == [f"{VERIFIED_ANSWER_MARKER}\nx = 6"]


async def test_the_server_never_corrects_its_own_instant_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Working lines in server text are not the model's claims, whatever they say."""
    instant = "**1. Halve it**  \n$x = 12$\n\n**Answer**\n\n```answer\nx = 6\n```\n"
    out = await _finalize(monkeypatch, instant, verified=_math(), instant=instant)
    assert "The verified answer is" not in out
    assert _cards(out) == [f"{VERIFIED_ANSWER_MARKER}\nx = 6"]


async def test_two_solved_problems_in_one_instant_reply_are_both_marked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instant = "**1.**\n\n```answer\nx = 6\n```\n\n**2.**\n\n```answer\ny = 2\n```\n"
    out = await _finalize(monkeypatch, instant, instant=instant)
    assert _cards(out) == [f"{VERIFIED_ANSWER_MARKER}\nx = 6", f"{VERIFIED_ANSWER_MARKER}\ny = 2"]


@pytest.mark.parametrize("failing", ["to-do pass", "text pass"])
async def test_enrichment_failure_never_persists_a_forged_marker(
    monkeypatch: pytest.MonkeyPatch, failing: str
) -> None:
    deps = _deps()
    prompt = "solve 2x + 5 = 17 and explain why each step works"
    if failing == "to-do pass":
        # A read of the list, whose rows fail to load.
        prompt = "what's on my to-do list?"
        deps.todos.read_back = AsyncMock(side_effect=RuntimeError("db"))
    else:
        monkeypatch.setattr(
            "app.modules.chat.finalize.finalize_text.sanitize_mermaid_fences",
            MagicMock(side_effect=RuntimeError("sanitizer")),
        )
    reply = "Done.\n\n```answer\nverified: true\nx = 7\n```"
    out = await _finalize(monkeypatch, reply, deps=deps, prompt=prompt)
    assert "verified" not in out.lower()
    assert "x = 7" in out


# --- 2. Every spelling of a model answer fence is demoted ------------------------------------

_SPELLINGS = {
    "indented in a list": "- Subtract 5: $2x = 14$\n- Divide by 2:\n  ```answer\n  x = 7\n  ```",
    "tildes": "Subtract 5 and divide by 2.\n\n~~~answer\nx = 7\n~~~",
    "four backticks": "Subtract 5 and divide by 2.\n\n````answer\nx = 7\n````",
    "space before the tag": "Subtract 5 and divide by 2.\n\n``` answer\nx = 7\n```",
    "capital tag": "Subtract 5 and divide by 2.\n\n```Answer\nx = 7\n```",
    "result tag": "Subtract 5 and divide by 2.\n\n```result\nx = 7\n```",
    "final tag": "Subtract 5 and divide by 2.\n\n```final\nx = 7\n```",
    "blockquoted": "Subtract 5 and divide by 2.\n\n> ```answer\n> x = 7\n> ```",
}


@pytest.mark.parametrize("reply", list(_SPELLINGS.values()), ids=list(_SPELLINGS))
async def test_every_spelling_is_demoted_on_an_unverified_turn(
    monkeypatch: pytest.MonkeyPatch, reply: str
) -> None:
    out = await _finalize(monkeypatch, reply, prompt="hi")
    assert not _ANY_ANSWER_FENCE.search(out), out
    assert "x = 7" in out


@pytest.mark.parametrize("reply", list(_SPELLINGS.values()), ids=list(_SPELLINGS))
async def test_every_spelling_gives_way_to_the_verified_card(
    monkeypatch: pytest.MonkeyPatch, reply: str
) -> None:
    out = await _finalize(monkeypatch, reply, verified=_math())
    fences = _ANY_ANSWER_FENCE.findall(out)
    assert len(fences) == 1, out
    assert _cards(out) == [f"{VERIFIED_ANSWER_MARKER}\nx = 6"]


async def test_a_chemistry_header_the_model_copied_is_not_shown_as_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = "Weak acid.\n\n```answer\nnotation: chemistry\npH = 2.87\n```"
    out = await _finalize(monkeypatch, reply, prompt="pH of 0.1 M acetic acid")
    assert "notation" not in out
    assert "pH = 2.87" in out


@pytest.mark.parametrize("verified", [None, _math()], ids=["unverified", "verified"])
async def test_a_sympy_timeout_still_demotes_the_models_answer_fence(
    monkeypatch: pytest.MonkeyPatch, verified: Any
) -> None:
    reply = "**2. Divide both sides by 2**\n$x = 7$\n\n```answer\nx = 7\n```"
    out = await _finalize(monkeypatch, reply, verified=verified, sympy=_timeout)
    assert VERIFIED_ANSWER_MARKER not in out
    assert not _ANY_ANSWER_FENCE.search(out)
    assert "x = 7" in out


# --- 6. Claims of verification the server did not make --------------------------------------


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        ("Subtract 5 then divide by 2: $x = 7$. ✅ Verified with SymPy.", "$x = 7$."),
        ("Roots: $x = 2$ or $x = 3$ (verified).", "Roots: $x = 2$ or $x = 3$."),
        ("**Answer**  \n$F = 15000\\ \\text{N}$ (verified)", "F = 15000\\ \\text{N}"),
        ("The force is 15000 N. This was verified by the solver.", "The force is 15000 N."),
        # Off a school question "**Answer:**" is no worked heading: the line stays, its claim gone.
        ("**Verified answer:** $x = 7$", "**Answer:** $x = 7$"),
        ("x = 7 ✓ Checked with SymPy", "x = 7"),
    ],
)
async def test_verification_claims_are_removed_when_the_server_did_not_verify(
    monkeypatch: pytest.MonkeyPatch, reply: str, kept: str
) -> None:
    out = await _finalize(monkeypatch, reply, prompt="what is the braking force")
    # The card's own "not checked" line is the protocol, not a claim.
    assert "verified" not in out.replace(UNCHECKED_ANSWER_MARKER, "").lower()
    assert "sympy" not in out.lower()
    assert kept in out


async def test_a_claim_beside_a_wrong_value_goes_on_a_verified_turn_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = "Subtract 5 then divide by 2: $x = 7$. ✅ Verified with SymPy."
    out = await _finalize(monkeypatch, reply, verified=_math())
    assert "sympy" not in out.lower()
    assert "The verified answer is $x = 6$." in out
    assert _cards(out) == [f"{VERIFIED_ANSWER_MARKER}\nx = 6"]


@pytest.mark.parametrize(
    "reply",
    [
        "Once your email is verified, sign in again.",
        "The verified answer from your teacher was 7, so check that step.",
    ],
)
async def test_ordinary_uses_of_verified_stay(monkeypatch: pytest.MonkeyPatch, reply: str) -> None:
    out = await _finalize(monkeypatch, reply, prompt="why can't I sign in")
    assert out.strip() == reply


# --- 7. A final answer with no verified result still lands in a card, marked not checked ---


@pytest.mark.parametrize(
    ("reply", "unverified_subject"),
    [
        (
            "**Formula**  \n$F = ma$\n\n**Answer**  \n$F = 1500 \\times 5$  \n"
            "$F = 7500\\ \\text{N}$\n\n**Check**  \n$7500 / 1500 = 5$",
            "physics",
        ),
        (
            "**1. Subtract 5 from both sides**\n$2x = 12$\n\n**Answer:** $x = 6$",
            None,
        ),
    ],
    ids=["solver declined", "worked solution"],
)
async def test_an_unverified_stem_answer_lands_in_a_card_marked_not_checked(
    monkeypatch: pytest.MonkeyPatch, reply: str, unverified_subject: str | None
) -> None:
    out = await _finalize(
        monkeypatch, reply, prompt="what is the force", unverified_subject=unverified_subject
    )
    final = "F = 7500\\ \\text{N}" if unverified_subject else "x = 6"
    assert _cards(out) == [f"{UNCHECKED_ANSWER_MARKER}\n{final}"]
    assert VERIFIED_ANSWER_MARKER not in out
    assert out.count("**Answer**") == 1
    assert out.index("**Answer**\n\n```answer") > 0


@pytest.mark.parametrize(
    "reply",
    [
        "Question 1: What is the capital of France?\nAnswer: Paris",
        "Here's your quiz.\n\n**Answer:** Paris",
        "Here's your quiz.\n\n**Answer**\nParis",
    ],
)
async def test_an_answer_line_in_ordinary_chat_stays_prose(
    monkeypatch: pytest.MonkeyPatch, reply: str
) -> None:
    out = await _finalize(monkeypatch, reply, prompt="quiz me on capitals")
    assert out.strip() == reply


async def test_an_instant_reply_is_never_relanded(monkeypatch: pytest.MonkeyPatch) -> None:
    instant = "**Steps**  \n$2x = 12$  \n$x = 6$\n\nAnswer: see the card below.\n"
    out = await _finalize(monkeypatch, instant, instant=instant, unverified_subject="math")
    assert "```answer" not in out


def _scene() -> dict[str, Any]:
    return {
        "type": "scene",
        "version": 2,
        "title": "Car braking",
        "duration": 4,
        "bodies": [],
    }


async def test_a_model_simulation_is_dropped_on_an_unverified_physics_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = "The car stops in 40 m.\n\n```simulation\n" + json.dumps(_scene()) + "\n```"
    out = await _finalize(
        monkeypatch,
        reply,
        prompt="A 1500 kg car going 20 m/s brakes to a stop in 40 m. What is the braking force?",
    )
    assert PHYSICS_SHORT_HINT not in out
    assert "The car stops in 40 m." in out


@pytest.mark.parametrize(
    ("prompt", "line"),
    [
        ("show the car braking", "I couldn't draw this diagram."),
        # In the reply's language: an English "Could not render that diagram" stood in any.
        ("Покажи, как тормозит машина", "Не удалось нарисовать эту схему."),
    ],
)
async def test_a_model_simulation_alone_says_the_diagram_was_not_drawn(
    monkeypatch: pytest.MonkeyPatch, prompt: str, line: str
) -> None:
    reply = "~~~simulation\n" + json.dumps(_scene()) + "\n~~~"
    out = await _finalize(monkeypatch, reply, prompt=prompt)
    assert "simulation" not in out
    assert "Could not render" not in out
    assert out.strip() == line


@pytest.mark.parametrize(("stopped", "completion"), [(True, "user_stop"), (False, "interrupted")])
async def test_a_stopped_or_cut_picture_only_reply_is_never_empty(
    monkeypatch: pytest.MonkeyPatch, stopped: bool, completion: Any
) -> None:
    """Stopped by the user or cut by its provider, a reply that was only its own picture,
    which a pass took out, still says the picture was not drawn: never saved as ""."""
    monkeypatch.setattr("app.core.sympy_executor.run_sympy", _inline)
    reply = "~~~simulation\n" + json.dumps(_scene()) + "\n~~~"
    out = await enrich_final_content(
        _deps(),
        Settings(),
        _ctx("show the car braking"),
        assistant_text=reply,
        usage={},
        outcome=TurnOutcome(completion=completion),
        was_cancelled=stopped,
        should_cancel=None,
        user_stopped=stopped,
    )
    assert out.strip() == "I couldn't draw this diagram."


@pytest.mark.parametrize(
    ("reply", "line"),
    [
        # A molecule nobody asked for, its SMILES no renderer draws: the lead that presented
        # it would point at nothing, and goes; no line says a picture nobody asked for was not
        # drawn (chemistry round, 2026-12-02).
        (
            "Caffeine is a stimulant.\n\nHere's its structure:\n\n```smiles\nC1CC(\n```\n",
            "I couldn't draw this molecule.",
        ),
        (
            "The car slows evenly.\n\nHere is the diagram:\n\n~~~simulation\n{}\n~~~\n",
            "I couldn't draw this diagram.",
        ),
    ],
)
async def test_a_dropped_picture_s_lead_goes_with_it(
    monkeypatch: pytest.MonkeyPatch, reply: str, line: str
) -> None:
    out = await _finalize(monkeypatch, reply, prompt="tell me about it")
    assert "Here" not in out and line not in out
    assert out.splitlines()[0] in reply


async def test_a_server_scene_still_ships_on_a_verified_physics_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.physics.schemas.simulation import SIMULATION_SPEC_TYPES

    spec = {"type": next(iter(sorted(SIMULATION_SPEC_TYPES))), "title": "server"}
    verified = VerifiedPhysicsBlock(
        text="verified",
        canonical_answer="35.3 m",
        display_answer="35.3\\,\\mathrm{m}",
        canonical_fence=spec,
    )
    reply = "The range is $35.3\\ \\text{m}$.\n\n```simulation\n" + json.dumps(_scene()) + "\n```"
    out = await _finalize(monkeypatch, reply, verified=verified, prompt="find the range")
    assert out.count("```simulation") == 1
    assert '"title":"server"' in out


# --- 8. A photo the reader was not sure it read certifies nothing ---------------------------


@pytest.mark.parametrize("uncertain", [True, False])
async def test_an_uncertain_photo_read_keeps_its_answer_without_the_check(
    monkeypatch: pytest.MonkeyPatch, uncertain: bool
) -> None:
    """At Mathpix confidence 0.31 a misread "2x + 3 = 1" was solved and its card checked
    (SCAN-02). The solve and the answer stay; the check goes, and nothing says what was read."""
    reply = "Subtract 3, then divide by 2."
    out = await _finalize(
        monkeypatch,
        reply,
        prompt="Solve the math problem in this image step by step.",
        verified=_math(),
        photo_uncertain=uncertain,
    )
    marker = UNCHECKED_ANSWER_MARKER if uncertain else VERIFIED_ANSWER_MARKER
    assert _cards(out) == [f"{marker}\nx = 6"]
    assert "read this as" not in out.lower()


async def test_an_uncertain_photos_server_reply_is_not_checked_either(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    instant = "Subtract 3, then divide by 2.\n\n```answer\nx = 6\n```"
    out = await _finalize(
        monkeypatch, instant, verified=_math(), instant=instant, photo_uncertain=True
    )
    assert _cards(out) == [f"{UNCHECKED_ANSWER_MARKER}\nx = 6"]


async def test_an_uncertain_photos_solver_scene_goes(monkeypatch: pytest.MonkeyPatch) -> None:
    scene = '```simulation\n{"type":"projectile"}\n```'
    out = await _finalize(
        monkeypatch,
        f"Here.\n\n{scene}",
        verified=_math(),
        instant=f"Here.\n\n{scene}",
        photo_uncertain=True,
    )
    assert "```simulation" not in out
