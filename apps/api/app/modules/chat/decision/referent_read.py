"""What "it" is when a line asks to see it: a fast model reads the chat, not word rules.

"Draw it", "graph it", "show it" and "a picture of it" name nothing of their own. Live
(2026-11-09) "Draw it" after a triangle typed in pieces drew sin(x²)cos(x²) from six
messages back: the graph follow-up took the first plottable line it met. A word list that
tried to tell a new subject from a follow-up stopped at ordinary follow-ups instead ("what
is the domain?", "wow"). So one short structured call to a fast model reads the last six
exchanges, their user messages numbered, and names the one the user wants to see, or none.
The subject readers then look at that message only (``turn_reading.continued_problem``
completes it with the pieces that added to it): a curve, a shape or a physics scene is
drawn; data is the chart's; anything else is answered as before, with no older curve drawn
(a photo is looked up, or the model asks what to graph). A read that names none, and a turn
with no read (off, mocked, failed or too slow), is answered as before: the graph follow-up
reads the earlier lines back to the first curve. Nothing here raises into a turn.

A short line ("3", "the area") after a reply, outside a lesson, gets the same kind of read:
which problem does it continue, if any? Named, the problem is solved whole with it; not, or
with no read, the line is read as before.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from app.core.config import Settings
from app.core.readings import keep_for_turn, kept_for_turn
from app.models.routing_lanes import ROUTING
from app.modules.chat.picture_fences import APP_PICTURES
from app.modules.turn_reading.continued_problem import adds_to_problem, continue_problem, problem_at
from app.modules.turn_reading.lesson_flow import lesson_step
from app.modules.turn_reading.see_request import asks_to_see, asks_to_see_moving
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER, answer_heading
from app.services.stem.problem_followup import message_role_content, stated_numbers
from app.services.subjects.registry import subject_adapter
from app.services.text.md_fence_scan import iter_fences
from app.services.text.text_normalize import collapse_ws

logger = logging.getLogger(__name__)

# The last six exchanges.
_WINDOW = 12
_USER_CHARS = 300
_REPLY_CHARS = 200

_SYSTEM = (
    "The user's last message asks to see something from this conversation drawn, graphed, "
    'animated or shown as a picture ("draw it", "graph it", "animate it", "show it", "a '
    'picture of it"). Which numbered user message states that thing itself: the function '
    "or equation, the shape and its sizes, the problem, the data, or the person, place or "
    "object? Pick the message that states it, never a later question or remark about it "
    '("what is the domain?", "wow"); when it was given in pieces, the message that started '
    "it. A problem is still the thing after the assistant solved it: animating or drawing "
    "a worked problem asks for a picture of it. When several problems could be drawn and "
    "the last message names none of them, pick the newest. Answer null when they want the "
    "working, the steps or an explanation rather than a picture, or when no message states "
    "it. last is the number of the latest numbered user message that still belongs to "
    "that problem: the message itself, or a later follow-up that changes it or asks more "
    "of it; never one that starts another problem. Set motion true when they want to see "
    "the physical motion play, even if they ask for explanation too. A graph or a static "
    "diagram alone has motion false. Set replay true only for showing the "
    "same physical motion or chemical process with the same givens and result, and nothing "
    "else. False if they also want explanation or other work. False for "
    "changed conditions, a different quantity, a graph or a molecular structure. JSON only: "
    '{"message": 3, "last": 4, "motion": true, "replay": true} or {"message": null}.'
)


# "3" or "the area": does it continue a problem the user stated, and which? A rule on the
# reply's last line refused "the area" after "What would you like to find: the area or the
# perimeter?" and joined a quiz answer (a local review, 2026-11-10).
_CONTINUES_SYSTEM = (
    "The conversation's user messages are numbered. The user's last message is short: a "
    'number, or a quantity such as "the area". Say what it is, as kind:\n'
    '- "missing_value": a value of a problem the user stated, which the user had not given '
    "yet (a side length, a number the problem lacked);\n"
    '- "quantity": the user asks for a quantity of a problem they stated ("the area");\n'
    '- "answer": it answers a question the assistant asked to test the user, a quiz or a '
    "check of understanding whose answer the assistant already knows;\n"
    '- "other": anything else.\n'
    "For missing_value and quantity, message is the number of the user message that states "
    "the problem (when it was given in pieces, the message that started it); otherwise null. "
    'Reply with JSON only, for example {"kind": "missing_value", "message": 2}.'
)


class ContinuationPick(BaseModel):
    kind: Literal["missing_value", "quantity", "answer", "other"]
    message: int | None = None


class ReferentPick(BaseModel):
    message: int | None = None
    last: int | None = None
    replay: bool = False
    motion: bool = False


@dataclass(frozen=True)
class Referent:
    """What the read found: the problem "it" is, whole, or None when it named none; and the
    latest user message of it (``last``), before the chat moved on to another problem: "draw
    the decay curve for that 80 g sample" read the sample with two new problems after it,
    whose values the curve could not use (physics round, 2026-12-17, T16 #8)."""

    problem: str | None
    last: str | None = None
    replay: bool = False
    motion: bool = False


def asks_for_a_referent(line: str) -> bool:
    """A request to see "it": "draw it", "graph this", "Plot", "show it", "a picture of it"."""
    return asks_to_see(line) or subject_adapter("math").followups.continues_alone(line)


def chat_before(recent: Sequence[Any], line: str) -> list[tuple[str, str]]:
    """The chat before ``line``, oldest first: the turn's own saved line is left out."""
    pairs = [message_role_content(message) for message in recent]
    out = [(role, text) for role, text in pairs if role in {"user", "assistant"} and text]
    if out and out[-1][0] == "user" and collapse_ws(out[-1][1]) == collapse_ws(line):
        out.pop()
    return out[-_WINDOW:]


def _same_picture(source: str, prior: str, request: str, reply: str) -> bool:
    """Recognise only the same verified result and the complete set of its pictures."""
    picture = reply.strip()
    fences = list(iter_fences(picture))
    if not fences or any(not f.closed for f in fences) or fences[-1].end != len(picture):
        return False
    answer, *views = fences
    previous = [f for f in iter_fences(prior) if f.closed]
    if not views:
        return (
            answer.lang in APP_PICTURES
            and not answer.start
            and asks_to_see(request)
            and any(prior[f.start : f.end].strip() == picture for f in previous)
        )
    heading = picture[: answer.start].strip()
    if (
        answer.lang != "answer"
        or not picture[answer.body_start : answer.body_end].startswith(
            VERIFIED_ANSWER_MARKER + "\n"
        )
        or any(
            picture[left.end : right.start].strip()
            for left, right in zip(fences, views, strict=False)
        )
        or any(f.lang not in APP_PICTURES for f in views)
        or not any(f.lang in {"chem_scene", "simulation"} for f in views)
    ):
        return False
    # An unchanged species name can include digits. Strip only complete identifiers
    # present in the source, never a coefficient, standalone number or changed species.
    if any(f.lang == "chem_scene" for f in views):
        identifiers = set(_IDENTIFIER.findall(source))
        request = _IDENTIFIER.sub(lambda m: "" if m[0] in identifiers else m[0], request)
    if stated_numbers(request):
        return False
    answers = [prior[f.start : f.end].strip() for f in previous if f.lang == "answer"]
    if answers != [picture[answer.start : answer.end].strip()]:
        return False
    before = [prior[f.start : f.end].strip() for f in previous if f.lang in APP_PICTURES]
    after = [picture[f.start : f.end].strip() for f in views]
    # A replay may describe the animation before showing the identical checked
    # cards. Require an explicit motion request for that narrated form.
    narrated = bool(heading and answer_heading(heading) != "")
    if sorted(before) == sorted(after):
        return not narrated or asks_to_see_moving(request)
    if narrated:
        return False
    # First playback can add motion to a numerical solve, keeping every other view.
    return (
        (asks_to_see(request) or asks_to_see_moving(request))
        and not any(f.lang in {"simulation", "chem_scene"} for f in previous)
        and sorted(before)
        == sorted(
            picture[f.start : f.end].strip()
            for f in views
            if f.lang not in {"simulation", "chem_scene"}
        )
        and len(after) == len(before) + 1
    )


_IDENTIFIER = re.compile(r"\b[A-Z][a-zA-Z0-9]*\b")


def problem_end(exchanges: Sequence[tuple[str, str]]) -> int:
    """A chain of identical replays leaves its source problem current."""
    end = len(exchanges)
    while end >= 4:
        prior, request, reply = exchanges[end - 3 : end]
        if (prior[0], request[0], reply[0]) != ("assistant", "user", "assistant"):
            break
        if not _same_picture(exchanges[end - 4][1], prior[1], request[1], reply[1]):
            break
        end -= 2
    return end


def _conversation(exchanges: Sequence[tuple[str, str]]) -> tuple[str, list[int]]:
    """The chat as the model reads it, user messages numbered, and where each number is."""
    lines: list[str] = []
    numbered: list[int] = []
    for index, (role, text) in enumerate(exchanges):
        if role == "user":
            numbered.append(index)
            lines.append(f"[{len(numbered)}] User: {collapse_ws(text)[:_USER_CHARS]}")
        else:
            lines.append(f"Assistant: {collapse_ws(text)[:_REPLY_CHARS]}")
    return "\n".join(lines), numbered


async def pick_referent(settings: Settings, line: str, conversation: str) -> ReferentPick | None:
    """The model's pick of what "it" is, or None when there is no read."""
    return await ask_read(settings, _SYSTEM, line, conversation, ReferentPick)


async def pick_continuation(
    settings: Settings, line: str, conversation: str
) -> ContinuationPick | None:
    """The model's read of the problem a short line continues, or None when there is no read."""
    return await ask_read(settings, _CONTINUES_SYSTEM, line, conversation, ContinuationPick)


async def ask_read[T: BaseModel](
    settings: Settings,
    system: str,
    line: str,
    conversation: str,
    schema: type[T],
    *,
    max_tokens: int = 40,
    line_chars: int = 300,
) -> T | None:
    """One small structured read of the chat on the fast lane; None when there is none. The
    latest message is cut to ``line_chars``."""
    from app.core.redis import get_redis_client
    from app.gateways.structured_completion import complete_structured
    from app.services import quota as quota_service

    try:
        if await quota_service.global_spend_exceeded(get_redis_client(), settings):
            return None
        return await complete_structured(
            settings=settings,
            model_alias=ROUTING.referent_read,
            messages=[
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": f"Conversation:\n{conversation}\n\nLatest message: {line[:line_chars]}",
                },
            ],
            schema=schema,
            max_tokens=max_tokens,
            timeout_seconds=settings.referent_read_timeout_seconds,
            allow_fallback=False,
            quiet_timeout=True,
        )
    except Exception as exc:  # A read is a hint: any failure leaves the turn as before.
        logger.info("chat read failed (%s)", type(exc).__name__)
        return None


# The turn's read, kept for the turn (``core.readings``): the photo intercept reads it first,
# and the subject solve asks again later in the same turn.
_KEPT = "referent"


async def referent_for_turn(
    settings: Settings, line: str, recent: Sequence[Any], *, asked: bool = False
) -> Referent | None:
    """``read_referent`` once a turn: a later ask in the same turn gets the same read. One
    asked with ``asked`` reads it even when the first ask, on the words alone, did not."""
    wants = asked or asks_for_a_referent(line)
    kept = kept_for_turn(_KEPT)
    if isinstance(kept, tuple) and kept[0] == line and (kept[1] or not wants):
        referent: Referent | None = kept[2]
        return referent
    referent = await read_referent(settings, line, recent, asked=asked)
    keep_for_turn(_KEPT, (line, wants, referent))
    return referent


def kept_referent(line: str) -> str | None:
    """The problem this turn's referent read named for ``line``, if it ran; nothing read."""
    kept = kept_for_turn(_KEPT)
    if isinstance(kept, tuple) and kept[0] == line and isinstance(kept[2], Referent):
        return kept[2].problem
    return None


async def read_referent(
    settings: Settings, line: str, recent: Sequence[Any], *, asked: bool = False
) -> Referent | None:
    """The earlier problem ``line`` asks to see, read by a model; None when there is no read
    (the line asks for none, the read is off, mocked, failed or too slow). ``asked``: the
    turn's read says the line asks to see what the chat is about (``figure_turn.
    read_shows_it``), whatever its words: "can u show me a picture" after a ball thrown up
    named nothing the words know, and no picture of the ball was drawn (QA round,
    2026-11-22)."""
    if not settings.referent_read_enabled or not (asked or asks_for_a_referent(line)):
        return None
    exchanges = chat_before(recent, line)
    # Select the source problem, never the request that just replayed its cards.
    exchanges = exchanges[: problem_end(exchanges)]
    conversation, numbered = _conversation(exchanges)
    if not numbered:
        return None
    started = time.perf_counter()
    read = await pick_referent(settings, collapse_ws(line), conversation)
    logger.info("referent read took %.0f ms", (time.perf_counter() - started) * 1000)
    if read is None:
        return None
    if read.message is None:
        return Referent(None)
    if not 1 <= read.message <= len(numbered):
        return None
    last = read.last if read.last is not None and read.message <= read.last else None
    through = exchanges[numbered[last - 1]][1] if last and last <= len(numbered) else None
    return Referent(
        problem_at(exchanges, numbered[read.message - 1]).setup, through, read.replay, read.motion
    )


_KEPT_CONTINUATION = "continuation"


async def continuation_for_turn(settings: Settings, line: str, recent: Sequence[Any]) -> str | None:
    """``read_continuation`` once a turn, kept as the referent read is."""
    kept = kept_for_turn(_KEPT_CONTINUATION)
    if isinstance(kept, tuple) and kept[0] == line:
        problem: str | None = kept[1]
        return problem
    problem = await read_continuation(settings, line, recent)
    keep_for_turn(_KEPT_CONTINUATION, (line, problem))
    return problem


async def read_continuation(settings: Settings, line: str, recent: Sequence[Any]) -> str | None:
    """The problem a short line ("3", "the area") continues, whole: "Triangle are with sides
    5, 4, 3. The area". Asked only after a reply, outside a lesson; None with no read, or
    when the model names none (the turn is then read as main read it)."""
    if not settings.referent_read_enabled or not adds_to_problem(line):
        return None
    exchanges = chat_before(recent, line)
    if not exchanges or exchanges[-1][0] != "assistant":
        return None
    if lesson_step(exchanges[-1][1]) is not None:
        return None
    conversation, numbered = _conversation(exchanges)
    if not numbered:
        return None
    started = time.perf_counter()
    read = await pick_continuation(settings, collapse_ws(line), conversation)
    logger.info("continuation read took %.0f ms", (time.perf_counter() - started) * 1000)
    if read is None or read.kind not in {"missing_value", "quantity"}:
        return None
    if read.message is None or not 1 <= read.message <= len(numbered):
        return None
    continued = continue_problem(problem_at(exchanges, numbered[read.message - 1]), line)
    return None if continued is None else continued.text
