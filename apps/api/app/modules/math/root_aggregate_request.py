"""Read sums and products asked alongside the roots of the same equation."""

import re
from dataclasses import dataclass
from typing import Literal

RootAggregate = Literal["sum", "product"]

_ROOTS = r"(?:roots|solutions|zeros|zeroes)"
_ASK_ROOTS = re.compile(
    rf"\b(?:solve\b|(?:find|give|list|state|determine)\s+"
    rf"(?:(?:both|all|the|distinct|real|complex)\s+){{0,4}}{_ROOTS}\b)",
    re.I,
)
# From where a run of blanks opens, never again from each blank of it.
_MATH_GAP = r"(?<!\s)(?:\s*[,;.!?]\s*|\s+(?:and|then)\s+)"
_TAIL = re.compile(
    rf"{_MATH_GAP}(?:then\s+)?(?:(?:give|find|state|calculate|compute|determine)\s+)?"
    rf"(?:their\s+|the\s+)?(?P<first>sum|product)"
    rf"(?:\s+of\s+(?:the\s+|its\s+)?{_ROOTS})?"
    rf"(?:\s+and\s+(?:their\s+|the\s+)?(?P<second>sum|product)"
    rf"(?:\s+of\s+(?:the\s+|its\s+)?{_ROOTS})?)?\s*[.!?]?\s*$",
    re.I,
)
_BOTH = re.compile(rf"\bboth\s+(?:the\s+)?(?:real\s+|complex\s+)?{_ROOTS}\b", re.I)


@dataclass(frozen=True)
class RootAggregateRequest:
    equation_request: str
    operations: tuple[RootAggregate, ...]
    both: bool


def root_aggregate_request(text: str) -> RootAggregateRequest | None:
    suffix = _TAIL.search(text)
    if suffix is None:
        return None
    equation_request = text[: suffix.start()].strip()
    if "=" not in equation_request or not _ASK_ROOTS.search(equation_request):
        return None
    if not re.search(rf"\b(?:their|{_ROOTS})\b", suffix[0], re.I) and not re.search(
        rf"\b{_ROOTS}\b", equation_request, re.I
    ):
        return None
    operations: list[RootAggregate] = []
    for name in suffix.groups():
        if name is None:
            continue
        operation: RootAggregate = "sum" if name.lower() == "sum" else "product"
        if operation not in operations:
            operations.append(operation)
    return RootAggregateRequest(
        equation_request, tuple(operations), bool(_BOTH.search(equation_request))
    )
