"""The order above a list, said over each of its items: "Solve these over the reals:" and
"x^2+1=0" is "Solve x^2+1=0 over the reals"."""

from __future__ import annotations

import re

from app.modules.chat.turn_prep.clauses import Cut, is_request, request_body
from app.services.text.text_normalize import collapse_ws

# Words that open how to answer, after the items an order names.
_HOW = (
    r"(?:over|in|on|for|to|as|at|from|within|giving|using|by|with|without|where|when|if|assuming|"
    r"correct|and|that|which)"
)
# What an order names its items by: "the following equations", "each of these", "each sequence".
_ITEMS = re.compile(
    r"\b(?:(?:each|all|every one)(?: of)? )?(?:the following|these|those|each|all)\b"
    rf"(?: (?!{_HOW}\b|\w+ly\b)[\w-]+){{0,3}}",
    re.IGNORECASE,
)
SAYS_HOW = re.compile(rf"\b{_HOW}\b", re.IGNORECASE)
_ASKED_KINDLY = re.compile(r"(?:\s*(?:\?|\bfor (?:me|us)\b|\bplease\b))+$", re.IGNORECASE)
_OPENS_ON_A_WORD = re.compile(r"[^\W\d_]{4,} ")
_FOR_WHAT = re.compile(r"(?P<order>\w+)(?P<how> for .*)", re.IGNORECASE)
ANSWER_THEM = re.compile(
    r"(?:please )?(answer|solve|do|complete|work (?:out|through))\b", re.IGNORECASE
)
# Euler's e in "e^x = 5" is a number.
UNKNOWN = re.compile(r"(?<![^\W\d_])(?!e\s*\^)[a-z](?:_?\d+)?(?![^\W\d_])")
EXPRESSION = re.compile(
    r"[=<>^+*/\u221a\u2192]|\s-\s|\b(?:sin|cos|tan|log|ln|sqrt|exp)\b", re.IGNORECASE
)
SENTENCES = re.compile(r"(?<=[.?!])\s+|\n+")
# "Can you help me with these?", "how do I solve these?": the question asks for the answers.
ASKS_FOR_ANSWERS = re.compile(r"\b(?:help|answer|solve|do|work)\b[^?]*\?\s*$", re.IGNORECASE)


def ordered_item(instruction: str, words: str) -> str:
    """``words`` where the order names its items: "Answer these:" is said over a sum, but
    "2x + 1 = 7" is solved and "Integrate 2x" is an order already."""
    if instruction == "Work out {}":
        if _OPENS_ON_A_WORD.match(words):
            return words
        if "=" in words and UNKNOWN.search(words):
            return f"Solve {words}"
    return instruction.replace("{}", words)


def under_order(instruction: str, words: str) -> str:
    """An order said over an item that is one itself keeps its condition: "Solve {} over the
    reals" and "Solve x^2+1=0" is "Solve x^2+1=0 over the reals"."""
    how = instruction.partition("{}")[2].strip()
    if not how or how.lower() in words.lower():
        return words
    if how.lower().startswith("for ") and not EXPRESSION.search(how):
        return words  # "… for homework"
    return f"{words.rstrip(' .?')} {how}{'?' if words.rstrip().endswith('?') else ''}"


def instruction_of(context: str) -> str:
    """The order before the first label, "{}" where each item goes: "Solve the following
    equations over the reals:" is "Solve {} over the reals", "Find x in each of these:" is
    "Find x in {}". "" for a title or an intro, and when a sentence stands above the order
    ("Work over the reals.")."""
    *above, line = [collapse_ws(line) for line in context.splitlines()] or [""]
    if any(before.endswith((".", ";", ",")) for before in above):
        return ""
    body = request_body(line).rstrip(" .:").replace("{", "").replace("}", "")
    if "?" in body and ASKS_FOR_ANSWERS.search(body) is None:
        return ""
    answers = ANSWER_THEM.match(body)
    if not body or len(SENTENCES.split(body)) > 1 or not (answers or is_request(body, Cut.START)):
        return ""
    if answers and answers.group(1).lower() in ("answer", "do"):
        # "Can you do these for me?": a bare "5 + 7" is worked out.
        body = f"Work out{body[answers.end() :]}"
    body = _ASKED_KINDLY.sub("", body)
    if (items := _ITEMS.search(body)) is not None:
        return f"{body[: items.start()]}{{}}{body[items.end() :]}"
    if (named := _FOR_WHAT.fullmatch(body)) is not None:
        return f"{named['order']} {{}}{named['how']}"
    return f"{body} {{}}" if " " not in body or body == "Work out" else f"{body}: {{}}"
