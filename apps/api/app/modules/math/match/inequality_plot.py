"""Closed presentations of a solution set. Keep every constraint in the request."""

from __future__ import annotations

import re

from app.core.readings import reading
from app.modules.math.function_names import GREEK_NAMES, MATH_FUNCTION_NAMES
from app.services.stem.symbolic_text import strip_inline_math_delimiters
from app.services.text.glyphs import OPERATORS
from app.services.text.script_runs import fold_superscript_runs

_GRAPH = r"(?:graph|plot|sketch|draw)"
_LINE = r"on\s+(?:a|the)\s+number\s+line"
_TARGET = r"(?:it|(?:the\s+)?(?:answer|solution(?:\s+set)?))"
# A polite opener says nothing of the inequality: "Can you please solve …".
_POLITE = r"(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
_NUMBER_LINE = re.compile(
    rf"{_POLITE}(?:solve\s+(?P<before>and\s+{_GRAPH}\s+)?)?(?:the\s+inequality\s+)?"
    r"(?P<math>[-+*/^().\d\s|\u2212a-zπ²³<>≤≥=]+?)"
    rf"(?P<after>(?:\s+and\s+|[.,;]\s*)(?:{_GRAPH}\s+{_TARGET}(?:\s+{_LINE})?"
    rf"|show\s+{_TARGET}\s+{_LINE})|\s+{_LINE})?[.?]*",
    re.I,
)
_COMPARISON = re.compile(r"<=|>=|[<>≤≥]")
# The keypad normalizer emits Abs(...) for bars. Keep function calls
# distinct from prose, including unsupported function names.
_ABSOLUTE = re.compile(r"\bAbs(?=\s*\()")
_WORD = re.compile(r"[a-z]{2,}", re.I)
# The names an endpoint is written with ("2x < sqrt(2)", "x < pi") and the Greek keys' ("2theta
# + 3 < 7"). Any other word is prose.
_MATHS_WORDS = MATH_FUNCTION_NAMES | {"pi", *GREEK_NAMES}
_REGION = re.compile(
    rf"{_POLITE}{_GRAPH}\s+(?P<body>.+?)"
    r"(?:(?:[.;,]\s*|\s+and\s+)shade\s+(?:the\s+)?(?:overlap|intersection|common region))?[.?]*",
    re.I | re.S,
)
_SEPARATOR = re.compile(r"\s*(?:[,;]\s*(?:and\s+)?|\band\b|\n)\s*", re.I)


def _notation(text: str) -> str:
    """Use the same keypad spelling for turn planning, extraction and direct replies."""
    if "\\" in text or "{" in text:  # the keypad's power is "x^{2}", with no command
        from app.modules.math.tools.keyboard_notation import keyboard_math_to_plain

        # A worksheet's "\\( … \\)" is the keypad's "$ … $".
        text = keyboard_math_to_plain(text.replace("\\(", "$").replace("\\)", "$"))
    text = fold_superscript_runs(text)
    text = text.translate(OPERATORS)
    return strip_inline_math_delimiters(text).strip()


@reading()
def number_line_request(text: str) -> str | None:
    """A single inequality or chain with a coordinated graph instruction."""
    if len(text) > 1000:
        return None
    text = _notation(text)
    if not _COMPARISON.search(text):
        return None
    match = _NUMBER_LINE.fullmatch(text)
    if not match or not (match["before"] or match["after"]):
        return None
    core = match["math"].strip().rstrip(".?")
    words = _WORD.findall(_ABSOLUTE.sub("", core))
    if any(word.lower() not in _MATHS_WORDS for word in words):
        return None
    if not 1 <= len(_COMPARISON.findall(core)) <= 2:
        return None
    return core


def region_request(text: str) -> tuple[str, ...]:
    """All the written constraints, never just the first boundary."""
    if len(text) > 1000:
        return ()
    text = _notation(text)
    if len(_COMPARISON.findall(text)) < 2:
        return ()
    match = _REGION.fullmatch(text)
    if not match:
        return ()
    parts = tuple(_SEPARATOR.split(match["body"].strip()))
    if not 2 <= len(parts) <= 4 or not {"x", "y"}.issubset(match["body"]):
        return ()
    if any(
        len(_COMPARISON.findall(part)) != 1
        or not re.fullmatch(r"[-+*/^().\d\s\u2212xy<>≤≥=]+", part)
        for part in parts
    ):
        return ()
    return parts
