# ruff: noqa: RUF002 -- the questions quoted write the times and minus signs.
"""The form a question asks its answer in, read beside the precision it asks
(``rounding_rule.asked_precision``): scientific notation, interval notation, or a verdict.

Maths QA round (2026-12-02): "Calculate (3.2 × 10^5)(4 × 10^-2) and write the answer in
scientific notation" worked to 1.28 × 10^4 and carded "P = 12800"; "Solve 5 − 2x > 11 and
write the solution in interval notation" said "In interval notation, this is written as:"
over a card of "x < -3". Like a precision, the form is the card's to show, whoever wrote it
(``chat.worked.card_numbers``, ``chat.worked.card_intervals``).
"""

from __future__ import annotations

import re

# "in scientific notation", "as standard index form", "into scientific form", "using
# exponential notation": the form the answer is to be in. "From scientific notation" names the
# form it starts in, and "what is scientific notation?" asks about the form; "standard form"
# alone names ax + by = c in the US, and "exponential form" a power (log_3 x = 4 as 3^4 = x)
# or re^{iθ} (review of #2716).
_POWER_FORM = re.compile(
    r"\b(?:in|into|as|to|using)\s+(?:proper\s+|normalized\s+)?(?:scientific\s+(?:notation|form)"
    r"|exponential\s+notation|standard\s+index\s+form)\b",
    re.IGNORECASE,
)
_INTERVAL = re.compile(r"\b(?:in|into|as|to|using)\s+interval\s+(?:notation|form)\b", re.IGNORECASE)
_ANSWER_ONLY = re.compile(
    r"(?:^|[.!?,;:\n])\s*(?:please\s+)?(?:"
    r"(?:(?:give\s+(?:me\s+)?)?(?:just|only)|(?:just|only)\s+give(?:\s+me)?)"
    r"\s+the\s+(?:final\s+)?answers?(?:\s+(?:and|with)\s+(?:(?:its|the)\s+)?units?)?"
    r"|(?:the\s+)?(?:final\s+)?answers?\s+only|no\s+(?:steps|working))"
    r"(?:\s+please)?\s*(?:$|[.!?,;:\n])",
    re.IGNORECASE,
)


def asks_power_form(text: str) -> bool:
    """The question asks its answer in scientific notation."""
    return _POWER_FORM.search(text) is not None


def asks_interval(text: str) -> bool:
    """The question asks its answer in interval notation."""
    return _INTERVAL.search(text) is not None


def asks_answer_only(text: str) -> bool:
    """The question uses a separate instruction to display only its results."""
    return _ANSWER_ONLY.search(text) is not None


_HINT_NEGATIONS = frozenset({"no", "not", "without", "don't", "dont", "never"})
_HINT_ANSWER_NOUNS = frozenset(
    {"answer", "answers", "solution", "solutions", "root", "roots", "number", "value"}
)


def asks_for_hint(text: str) -> bool:
    """Whether the learner requests guidance without the solution."""
    if len(text) > 1000:
        return False
    tokens = re.findall(r"[a-z0-9']+", text.lower().translate({0x2019: "'"}))
    joined = " ".join(tokens)
    if any(word in tokens for word in ("hint", "nudge", "clue")):
        return True
    if "give it away" in joined or "giving it away" in joined:
        return True
    # "do not tell me either root", "without giving the solution", etc.
    for index, token in enumerate(tokens):
        if token not in _HINT_NEGATIONS:
            continue
        tail = tokens[index + 1 : index + 7]
        if any(noun in tail for noun in _HINT_ANSWER_NOUNS) and any(
            verb in tail
            for verb in ("give", "giving", "tell", "telling", "reveal", "show", "solve")
        ):
            return True
    return False


# A verdict asked: a choice between two ("constructive or destructive?", in the app's
# languages' "or"), a yes or no, "whether", "which is larger", or a question opening on its
# verb ("Does the block float?", "Is the ladder safe?"); never a request ("Can you find").
_CHOICE = re.compile(r"\b\w+\s+(?:or|o|ou|или|या|ወይስ)\s+(?:\w+\s+){0,2}\w+\s*[?؟]", re.IGNORECASE)
_VERDICT = re.compile(
    r"\byes\s*(?:or|/)\s*no\b|\bwhether\b"
    r"|\bwhich\b[^.?!\n]{0,40}\b(?:larger|greater|bigger|smaller|less|more|faster|slower"
    r"|heavier|lighter|higher|lower|longer|shorter|stronger|weaker|first|safer|better)\b"
    r"|(?:^|[.?!\n]\s*)(?:is|are|was|were|does|do|did|will|would|can|could|should|has|have)"
    r"\b(?!\s+(?:you|u|we|someone|anyone)\b)[^.?!\n]{0,120}\?",
    re.IGNORECASE,
)


def asks_a_verdict(text: str) -> bool:
    """The question asks a verdict a number alone does not state: which of two, yes or no,
    whether, which is larger (``chat.worked.formal_workout``: a rebuilt working states only
    numbers, so it never replaces a reply that answers one)."""
    return _CHOICE.search(text) is not None or _VERDICT.search(text) is not None
