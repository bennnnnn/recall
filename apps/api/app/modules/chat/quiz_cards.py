"""A quiz card's answer is the one its own explanation reaches; the cards a reply holds.

Live (2026-10-24): "A gas has a volume of 4.0 L at 2 atm. What is the new volume if the
pressure is increased to 8 atm?", options ["1.0 L", "2.0 L", "0.5 L", "16.0 L"], answer 2
(0.5 L). Its explanation worked it out, doubted itself ("Wait, let me re-calc … Actually,
option C is 0.5L? Let's check options …") and ended "Correct answer is 1.0 L (Option A)".
The card marked the learner's right answer wrong.

That failure is repaired here: an explanation that corrects itself ("Wait,", "let me
re-calc", "I made a mistake") and then states its answer outright ("Correct answer is
1.0 L", "The answer is (A)"). The card's answer follows that statement, and the
second-guessing is cut from what the learner reads: the working before it stays when it
reaches the same option, else the answer alone. A statement that is negated or names a
distractor ("a common wrong answer is 0.5 L", "the answer isn't C") moves nothing, nor
does a rhetorical "Hmm", and a card whose answer is not an option index is left alone. A
card's own arithmetic is held too (``quiz_arithmetic``): its explanation's last line marks
the option it works out to, and a slip in a line of numbers alone is said as that value.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.modules.chat.quiz_arithmetic import held_arithmetic
from app.modules.chat.quiz_values import reached_option
from app.services.text.md_fence_scan import Fence, block_end, iter_fences, map_fence_blocks

QUIZ_LANG = "quiz"


# A card as one line (its question, code and options): what a chat's earlier cards are listed
# as, and what a new card is matched against. Python quizzes ask "What will this Python code
# print?" of every card, so the question alone named a different card the same.
_LINE_CHARS = 240
# The mark a listed card's line ends on when it was cut to ``_LINE_CHARS``.
CUT_MARK = "…"


@dataclass(frozen=True)
class PracticeCard:
    """A ```quiz card as the learner sees it: its label, question, code, options and right
    one."""

    label: str
    question: str
    options: tuple[str, ...]
    answer: int | None
    code: str = ""
    # Its explanation: what grading holds its key to (``card_grading``); no part of the card
    # a learner answers, so no part of its equality.
    explanation: str = field(default="", compare=False)

    @property
    def right(self) -> str | None:
        """The right option's words, when the card names one."""
        if self.answer is None or not 0 <= self.answer < len(self.options):
            return None
        return self.options[self.answer]

    @property
    def text(self) -> str:
        """The whole card on one line, uncut: what tells two cards apart."""
        parts = [self.question]
        if self.code:
            parts.append(f"Code: {self.code}")
        if self.options:
            parts.append(f"Options: {'; '.join(self.options)}")
        return " ".join(" ".join(parts).split())

    @property
    def line(self) -> str:
        """The card on one line as a listing shows it: cut to ``_LINE_CHARS``, ending on
        ``CUT_MARK`` when it was."""
        text = self.text
        return text if len(text) <= _LINE_CHARS else f"{text[:_LINE_CHARS]}{CUT_MARK}"

    def option_said(self, message: str) -> int | None:
        """The option whose words are the whole message, when exactly one's are: on a card of
        blood types O, AB, A and B, "A" is the type A, not the letter A (O), which the read
        graded "Correct" (review, 2026-11-14). The phone shows a card's options unlettered."""
        said = _plain(message).rstrip(".!?")
        found = [index for index, option in enumerate(self.options) if _plain(option) == said]
        return found[0] if len(found) == 1 and said else None


def option_letter(index: int) -> str:
    """An option's letter, as a learner may name it: 0 is A. The phone's card shows none; a
    card it cannot read is shown as text, lettered."""
    return chr(ord("A") + index)


def _practice_card(body: str) -> PracticeCard | None:
    try:
        card = json.loads(body)
    except (ValueError, RecursionError):
        # A model's card nested past the parser's depth is no card, never a failed turn.
        return None
    if not isinstance(card, dict) or not isinstance(question := card.get("question"), str):
        return None
    raw = card.get("options")
    options = tuple(str(o) for o in raw) if isinstance(raw, list) else ()
    answer = card.get("answer")
    label = card.get("label")
    code = card.get("code")
    explanation = card.get("explanation")
    return PracticeCard(
        label=label.strip() if isinstance(label, str) else "",
        question=question.strip(),
        options=options,
        answer=answer if isinstance(answer, int) and not isinstance(answer, bool) else None,
        code=code.strip() if isinstance(code, str) else "",
        explanation=explanation if isinstance(explanation, str) else "",
    )


def practice_cards(text: str | None) -> list[PracticeCard]:
    """Each closed ```quiz card in ``text`` that asks a question, in order."""
    if not text or f"```{QUIZ_LANG}" not in text:
        return []
    found = (
        _practice_card(text[fence.body_start : fence.body_end])
        for fence in iter_fences(text)
        if fence.closed and fence.lang == QUIZ_LANG
    )
    return [card for card in found if card is not None and card.question]


def block_end_of_cards(text: str) -> int:
    """Where the reply's last ```quiz card ends: what follows is its closing words."""
    ends = [
        block_end(text, fence)
        for fence in iter_fences(text)
        if fence.closed and fence.lang == QUIZ_LANG
    ]
    return max(ends, default=len(text))


def last_reply_cards(messages: Sequence[Any] | None) -> list[PracticeCard]:
    """The cards with options the last assistant reply of an oldest-first window ends on:
    the practice the next message may answer."""
    for message in reversed(messages or []):
        if getattr(message, "role", None) != "assistant":
            continue
        content = getattr(message, "content", None)
        return [card for card in practice_cards(content) if card.options]
    return []


# Where the model corrects itself: everything from here is thinking aloud. Not "actually"
# ("it actually doubles"), a bare "wait" ("wait 2 s"), "Hmm" or "Hold on", which teach.
# "check again:" and "re-calculate" too: "≈ 0.68 V... check again: …" ended a card keyed to
# 1.84 V (live, 2026-12-03). Not advice: "plug it back in to check it again" teaches.
DOUBT = re.compile(
    r"\bwait(?=\s*[,.!\u2014\u2013-])|\blet me (?:re-?(?:calc\w*|check|do|think|compute)|"
    r"double-check)\b|\blet's (?:re-?|double-)(?:check|calc\w*)\b|\bi made an? (?:mistake|error)\b|"
    r"\bcorrection:|\b(?:let me|let's|let us) check (?:it |this |that )?again\b|"
    r"\bcheck(?:ing)? again\s*:",
    re.IGNORECASE,
)
# "Correct answer is 1.0 L", "The correct option is 13.2 g", "The answer is (A)", "Answer: 1.0 L" —
# not "isn't" / "is not".
_STATED = re.compile(
    r"\b(?:(?:correct|right) (?:answer|option)|the answer|answer)\s*"
    r"(?:is(?!n['\u2019]t)\b(?!\s+not\b)|:|=)",
    re.I,
)
# "A common wrong answer is", "a tempting answer is": a distractor, not the conclusion.
_DISTRACTOR = re.compile(r"\b(?:wrong|incorrect|common|tempting|mistaken|bad)\s+$", re.I)
_LETTER = re.compile(r"\b(?:option|answer|choice)\s*\(?([A-H])\)?(?![\w'])|\(([A-H])\)", re.I)
_TEXT_NOISE = re.compile(r"[\s$\\{}]+|\\text|\\mathrm")


def _plain(text: str) -> str:
    return _TEXT_NOISE.sub("", text).casefold()


def _named(text: str, options: list[str]) -> list[int]:
    """The options ``text`` names, by their own words or by letter, in order of mention."""
    flat = _plain(text)
    found: list[tuple[int, int]] = []
    for index, option in enumerate(options):
        word = _plain(option)
        at = flat.find(word) if word else -1
        if at >= 0:
            found.append((at, index))
    named = [index for _at, index in sorted(found)]
    for match in _LETTER.finditer(text):
        letter = (match.group(1) or match.group(2)).upper()
        index = ord(letter) - ord("A")
        if index < len(options):
            named.append(index)
    return named


def _concluded(explanation: str, options: list[str]) -> int | None:
    """The one option a self-correcting explanation states last, or None."""
    if DOUBT.search(explanation) is None:
        return None
    last = DOUBT.split(explanation)[-1]
    stated = [m for m in _STATED.finditer(last) if not _DISTRACTOR.search(last[: m.start()])]
    if not stated:
        return None
    said = last[stated[-1].start() :]
    named = set(_named(said, options))
    if not named and (reached := reached_option(said, options, first=True)) is not None:
        # By its value: "the correct option is 13.2 g" names "13.2 g FeS".
        named = {reached}
    return named.pop() if len(named) == 1 else None


def _settled(explanation: str, options: list[str], answer: int, moved: bool) -> str:
    """The explanation without its second-guessing: the working before the first doubt
    when it reaches ``answer``, else the answer alone when the answer ``moved`` (an
    explanation that never settles stays, rather than asserting the card's own pick)."""
    if not DOUBT.search(explanation):
        return explanation
    before = DOUBT.split(explanation, maxsplit=1)[0].strip().rstrip(",;:")
    if before and (answer in _named(before, options) or reached_option(before, options) == answer):
        return before
    return f"The answer is {options[answer]}." if moved else explanation


def _repaired(card: dict[str, Any]) -> dict[str, Any] | None:
    options, explanation, given = card.get("options"), card.get("explanation"), card.get("answer")
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options):
        return None
    if not isinstance(explanation, str) or not explanation.strip():
        return None
    if not isinstance(given, int) or isinstance(given, bool) or not 0 <= given < len(options):
        return None
    concluded = _concluded(explanation, options)
    answer = given if concluded is None else concluded
    settled = _settled(explanation, options, answer, answer != given)
    if answer == given and settled == explanation:
        return None
    return {**card, "answer": answer, "explanation": settled}


# A backslash in a card's JSON that is no JSON escape: LaTeX the model wrote single ("\\frac",
# "\\,"). "\\f", "\\t", "\\b", "\\n" and "\\r" before a letter decode as control characters
# ("\\frac" is a form feed and "rac"), which no explanation means.
_LONE_BACKSLASH = re.compile(r'(?<!\\)((?:\\\\)*)\\(?!["\\/n]|u[0-9a-fA-F]{4})')
# A "\\n" is always a line break: one before "u = 0 m/s" in a list of givens is no "\\nu"
# (review of #2723), so "\\nu" or "\\notin" written single stays a break.
_CONTROL = re.compile(r"[\x08\x0c]|\t(?=[a-z])|\r(?=[a-z])")


def _card_texts(card: dict[str, Any]) -> list[str]:
    """The card's words: its top-level strings and its options'."""
    texts = [value for value in card.values() if isinstance(value, str)]
    options = card.get("options")
    return (
        texts + [o for o in options if isinstance(o, str)] if isinstance(options, list) else texts
    )


def card_json(body: str) -> tuple[dict[str, Any] | None, bool]:
    """A card's JSON, and whether it had to be mended to read: LaTeX written with single
    backslashes makes the JSON invalid ("\\,", "\\mathrm") or reads as control characters
    ("\\frac" as a form feed), and the phone then shows the card as text with no Check button
    (physics rerun of #2715). Each such backslash is read as itself."""
    try:
        card = json.loads(body)
    except (ValueError, RecursionError):
        card = None
    if isinstance(card, dict) and not any(_CONTROL.search(text) for text in _card_texts(card)):
        return card, False
    try:
        mended = json.loads(_LONE_BACKSLASH.sub(lambda m: m[1] + "\\\\", body))
    except (ValueError, RecursionError):
        return (card if isinstance(card, dict) else None), False
    return (mended, True) if isinstance(mended, dict) else (None, False)


def repair_quiz_fences(text: str) -> str:
    """Each quiz card with its answer set to the one its explanation reaches, and to the
    value its arithmetic reaches (``quiz_arithmetic``)."""
    if f"```{QUIZ_LANG}" not in text:
        return text

    def replace(fence: Fence, body: str) -> str:
        original = text[fence.start : block_end(text, fence)]
        card, mended = card_json(body)
        if card is None:
            return original
        settled = _repaired(card) or card
        # Its arithmetic held too: the option its own working reaches (``quiz_arithmetic``).
        fixed = held_arithmetic(settled) or (settled if settled is not card or mended else None)
        if fixed is None:
            return original
        closer = text[fence.body_end : block_end(text, fence)]
        opener = text[fence.start : fence.body_start]
        return f"{opener}{fence.opener.prefix}{json.dumps(fixed, ensure_ascii=False)}\n{closer}"

    return map_fence_blocks(text, replace, lang=QUIZ_LANG)
