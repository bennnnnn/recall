"""A picture of objects to count for a small whole-number fact.

``3 - 3`` drawn as three apples with three crossed out says more to a young
learner than a one-column subtraction. Addition and subtraction use numbers up
to 10; multiplication and division use a few rows or groups, up to 30 objects.
Larger numbers keep the written method, which is the right tool there.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from typing import Literal

from app.modules.math.match.spoken import spoken_math_to_plain
from app.modules.math.match.written import requests_written_method, written_arithmetic_request
from app.modules.math.response_intent import (
    MathResponseMode,
    classify_math_response_intent,
)
from app.modules.math.schemas import ArithmeticWorkSpec
from app.modules.math.schemas.teaching import CountingSpec
from app.modules.math.tools.work_specs import arithmetic_work_spec
from app.services.solving import VerifiedMathBlock
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER, answer_header_and_value
from app.services.text.md_fence_scan import iter_fences

# (emoji, one, many). The object is picked from the numbers, so the same
# question always shows the same picture.
_OBJECTS = (
    ("🍎", "apple", "apples"),
    ("⭐", "star", "stars"),
    ("⚽", "ball", "balls"),
    ("🍓", "strawberry", "strawberries"),
    ("🐟", "fish", "fish"),
)
_Operation = Literal["add", "subtract", "multiply", "divide"]
_OPERATIONS: dict[str, _Operation] = {
    "addition": "add",
    "subtraction": "subtract",
    "multiplication": "multiply",
    "division": "divide",
}
_MAX_ADD_SUBTRACT = 10
_MAX_OBJECTS = 30


def counting_picture(spec: ArithmeticWorkSpec, *, token: str | None = None) -> CountingSpec | None:
    """The counting picture for a two-number whole fact, or None when it is too big."""
    operation = _OPERATIONS.get(spec.operation)
    if operation is None or len(spec.operands) != 2:
        return None
    try:
        first, second = (int(operand) for operand in spec.operands)
        result = int(spec.answer)
    except ValueError:
        return None
    if min(first, second, result) < 0 or not _fits(operation, first, second):
        return None
    return _objects(operation, first, second, result, token)


def _objects(
    operation: _Operation, first: int, second: int, result: int, token: str | None = None
) -> CountingSpec | None:
    emoji, one, many = next(
        (item for item in _OBJECTS if item[0] == token), _OBJECTS[(first + second) % len(_OBJECTS)]
    )

    def count(n: int) -> str:
        return f"{n} {one if n == 1 else many}"

    speech = {
        "add": f"{count(first)} and {second} more make {count(result)}.",
        "subtract": f"Start with {count(first)}. Take away {second}. {_left(result, count)}",
        "multiply": f"{first} rows of {count(second)} make {count(result)}.",
        "divide": f"{count(first)} shared into {second} equal groups is {result} in each group.",
    }[operation]
    try:
        return CountingSpec(
            operation=operation,
            first=first,
            second=second,
            result=result,
            object=emoji,
            answer=str(result),
            speech=speech,
        )
    except ValueError:
        return None


def _fits(operation: str, first: int, second: int) -> bool:
    if operation in {"add", "subtract"}:
        return (
            first <= _MAX_ADD_SUBTRACT
            and second <= _MAX_ADD_SUBTRACT
            and (operation == "add" or first >= second)
        )
    if operation == "multiply":
        return 1 <= first <= 10 and 1 <= second <= 10 and first * second <= _MAX_OBJECTS
    return 1 <= second <= 10 and first <= _MAX_OBJECTS and first % second == 0


def _left(result: int, count: Callable[[int], str]) -> str:
    if result == 0:
        return "None are left."
    return f"{count(result)} {'is' if result == 1 else 'are'} left."


def verified_counting_fence(body: str, verified: VerifiedMathBlock | None) -> str | None:
    """Keep a counting picture only when it is the one the verified working draws, on a
    turn that asked how.

    The fence rewriter otherwise drops an arithmetic fence it did not produce. A plain
    sum gets no picture (2026-10-29), so one copied from an explained turn earlier in
    the chat is dropped too. A model-written or altered picture still does not pass.
    """
    if verified is None or verified.response_intent is None:
        return None
    if not verified.response_intent.wants_explanation:
        return None
    try:
        data = json.loads(body.strip())
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or data.get("type") != "counting":
        return None
    spec = arithmetic_work_spec(verified)
    picture = counting_picture(spec, token=verified.counting_token) if spec is not None else None
    # Playback is a presentation choice. Every mathematical field must still match.
    expected = picture.model_dump() if picture else {}
    if data.get("manual") is True:
        expected["manual"] = True
    if picture is None or expected != data:
        return None
    return f"```arithmetic\n{json.dumps(data, separators=(',', ':'), ensure_ascii=False)}\n```"


_SIGNS: dict[_Operation, str] = {"add": "+", "subtract": "-", "multiply": "*", "divide": "÷"}


# A single fact embedded in prose may be a request to animate it. The subject
# reader must consume both numbers and everything between them. Never silently
# drop a sign, decimal, unit exponent, equality, third operand or second task.
_EMBEDDED = re.compile(r"([^\d]*?)(?<![\w.])(\d{1,2}\s*[xX+*/÷\u00d7\u2212-]\s*\d{1,2})(?!\w)")


def _prose(s: str) -> bool:
    """Only words, spaces and prose punctuation may surround the entire fact."""
    return all(c.isalpha() or c.isspace() or c in ".,?':\u2019" for c in s)


_COUNT = re.compile(r"(?<!\S)\d{1,2}(?=\s+[^\W\d_])")


def _restates(suffix: str, first: str, second: str) -> bool:
    """A demonstration can repeat the inputs as counts before nouns. Every other
    digit or operator still rules it out. The turn read decides the teaching intent."""
    counts = _COUNT.findall(suffix)
    return counts == [first, second][: len(counts)] and _prose(_COUNT.sub("", suffix))


def counting_problem(chat: Sequence[tuple[str, str]], line: str) -> str | None:
    """The only fact a presentation request may draw. A fresh input owns its turn."""
    if not line or len(line) > 500:
        return None
    plain = spoken_math_to_plain(line)
    fresh = any(c.isdigit() for c in plain)
    if not fresh and (not chat or VERIFIED_ANSWER_MARKER not in chat[-1][1]):
        return None
    if requests_written_method(line):
        return None
    intent = classify_math_response_intent(line)
    if (
        intent.mode
        not in {
            MathResponseMode.SOLVE,
            MathResponseMode.HINT,
            MathResponseMode.STEPS,
            MathResponseMode.EXPLAIN,
            MathResponseMode.DETAILED,
        }
        or intent.requested_method
    ):
        return None
    if not fresh:
        previous = _last_picture(chat)
        return _fact(previous) if previous else None
    fact = _written_fact(chat, line, plain)
    if fact is None:
        return None
    # A named representation owns the whole request, even when the
    # student also writes a fact that can be counted. Asked last, of a line that holds a
    # small fact: this runs on the event loop, and reading "divide (x+1)^10000 by x-1"
    # for its lesson expanded it there, 2.7 seconds.
    from app.modules.math.tools.extractors.teaching import extract_teaching_intent

    return None if extract_teaching_intent(line) is not None else fact


def _written_fact(chat: Sequence[tuple[str, str]], line: str, plain: str) -> str | None:
    """The one small fact a line of its own numbers asks to see, by its words alone."""
    # Ordinary closed sums already have their own answer and teaching paths.
    if written_arithmetic_request(line) is not None:
        return None
    match = _EMBEDDED.match(plain)
    if not match:
        return _recount(chat, plain)
    if not _prose(match[1]):
        return None
    expression = re.sub(r"(?<=\d)[xX](?=\d)", "*", match[2])
    parsed = written_arithmetic_request(f"calculate {expression}")
    if parsed is None:
        return None
    left, right, sign, _ = parsed
    if (
        not left.isdecimal()
        or not right.isdecimal()
        or not _restates(plain[match.end() :], left, right)
    ):
        return None
    first, second = int(left), int(right)
    op = _operation(sign)
    if op is None or not _fits(op, first, second):
        return None
    return f"{first}{_SIGNS[op]}{second}"


def _operation(sign: str) -> _Operation | None:
    return next((op for op, symbol in _SIGNS.items() if symbol == sign.replace("/", "÷")), None)


def _fact(picture: CountingSpec) -> str:
    return f"{picture.first}{_SIGNS[picture.operation]}{picture.second}"


def _recount(chat: Sequence[tuple[str, str]], plain: str) -> str | None:
    """Offer a single candidate to the intent read. Only an actual board carries
    operand roles across prose. A lone count must fit just one position."""
    counts = [int(n) for n in _COUNT.findall(plain)]
    if len(counts) not in (1, 2) or not _prose(_COUNT.sub("", plain)):
        return None
    prior = _last_picture(chat, board_only=True)
    if prior is None:
        return None
    first, second, op = prior.first, prior.second, prior.operation
    pairs = {(counts[0], second), (first, counts[-1])}
    if len(counts) == 2:
        pairs &= {(counts[0], counts[1])}
    valid = [(a, b) for a, b in pairs if _fits(op, a, b)]
    if len(valid) != 1:
        return None
    a, b = valid[0]
    return f"{a}{_SIGNS[op]}{b}"


def counting_token(chat: Sequence[tuple[str, str]], line: str) -> str | None:
    """A continuation keeps the saved counters. A fresh expression chooses its own."""
    if _EMBEDDED.match(spoken_math_to_plain(line)):
        return None
    prior = _last_picture(chat, board_only=True)
    return prior.object if prior else None


def _last_picture(
    chat: Sequence[tuple[str, str]], *, board_only: bool = False
) -> CountingSpec | None:
    """Only the adjacent checked fact can start or continue a counting lesson.

    Re-read a saved picture as data, never as instructions. The schema proves
    the operation against the answer before we ask about a continuation.
    """
    if len(chat) < 2 or chat[-2][0] != "user" or chat[-1][0] != "assistant":
        return None
    question, reply = chat[-2][1], chat[-1][1]
    if VERIFIED_ANSWER_MARKER not in reply:
        return None
    values: list[str] = []
    picture = None
    work = None
    for fence in iter_fences(reply):
        if not fence.closed:
            return None
        body = reply[fence.body_start : fence.body_end]
        if fence.lang == "answer":
            headers, value = answer_header_and_value(body)
            if VERIFIED_ANSWER_MARKER not in headers:
                return None
            values.append(value)
        elif fence.lang == "arithmetic" and picture is None and work is None:
            try:
                data = json.loads(body)
                if not isinstance(data, dict):
                    return None
                if data.get("type") == "arithmetic":
                    work = ArithmeticWorkSpec.model_validate(data)
                elif data.get("type") == "counting":
                    picture = CountingSpec.model_validate(data)
                else:
                    return None
            except ValueError:
                return None
        else:
            return None
    if len(values) != 1 or not values[0].isdecimal() or len(values[0]) > 2:
        return None
    result = int(values[0])
    if picture is None:
        if board_only:
            return None
        parsed = written_arithmetic_request(spoken_math_to_plain(question))
        if parsed is None or requests_written_method(question):
            return None
        left, right, sign, _ = parsed
        if not all(n.isdecimal() and len(n) <= 2 for n in (left, right)):
            return None
        operation = _operation(sign)
        if operation is None:
            return None
        picture = _objects(operation, int(left), int(right), result)
        # A worked reply carries column data in this same fence. It must
        # agree with the user's own normalized inputs and the checked result.
        if work is not None and counting_picture(work) != picture:
            return None
    if picture is None or picture.result != result:
        return None
    return picture if any(item[0] == picture.object for item in _OBJECTS) else None


def counting_hint(picture: CountingSpec) -> str:
    """Give just a starting action. A partial animation or answer card would spoil it."""
    return {
        "add": f"Start at {picture.first}. Count forward {picture.second} steps, "
        "raising a finger for each step. Where do you land?",
        "subtract": f"Draw {picture.first} dots and cross out {picture.second}. "
        "Which dots still count?",
        "multiply": f"Draw {picture.first} rows of {picture.second} dots. "
        "Count one row at a time, picking up where you left off.",
        "divide": f"Draw {picture.second} circles. Share {picture.first} dots among them, "
        "one dot per circle each round. Then look inside just one circle.",
    }[picture.operation]


def counting_reply(picture: CountingSpec, *, manual: bool = False) -> str:
    # A completed zero-step board has no controls to invite the learner to tap.
    if (picture.operation == "subtract" and picture.second == 0) or (
        picture.operation != "subtract" and picture.first == picture.result == 0
    ):
        manual = False
    data = picture.model_dump()
    if manual:
        data["manual"] = True
    body = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    lead = picture.speech
    if manual:
        lead = {
            "add": "Let's count together. Tap once for each object. Watch the number grow.",
            "subtract": f"Tap to take away {picture.second}. Watch how many are left.",
            "multiply": f"Count one row at a time. Each row has {picture.second}.",
            "divide": "Give one to each group in turn. Look at how many each gets.",
        }[picture.operation]
    offer = "\nWant to watch me do it?\n" if manual else ""
    return f"```arithmetic\n{body}\n```\n\n{lead}\n\n```answer\n{picture.answer}\n```\n{offer}"
