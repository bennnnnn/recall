"""Inline code and inline maths stay apart before a reply is saved.

The phone reads code spans the same way (apps/mobile/lib/markdown/inlineCode.ts).
How presentation treats code beside maths is in docs/fixtures/presentation_cases.json
(area inline_code), which both sides run.
"""

from __future__ import annotations

import pytest

from app.services.text.inline_code import code_span_opens_within, read_inline_code_span


def test_a_code_span_is_read_like_markdown_it() -> None:
    text = "a `b` c ``d ` e`` f `g"
    assert read_inline_code_span(text, 2) == 5
    assert read_inline_code_span(text, 8) == 17
    assert read_inline_code_span(text, text.rindex("`")) is None
    assert code_span_opens_within(text, 0, 4)
    assert not code_span_opens_within("no code here", 0, 12)


def _spans(text: str) -> list[str]:
    found: list[str] = []
    index = 0
    while index < len(text):
        end = read_inline_code_span(text, index)
        if end is not None:
            found.append(text[index:end])
            index = end
        else:
            index += 1
    return found


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Press `a\nb` now", ["`a\nb`"]),
        ("- Press the ` key\n- Type `y` next", ["`y`"]),
        ("1. Press the ` key\n2. Type `y` next", ["`y`"]),
        ("Press the ` key\n## Type `y` next", ["`y`"]),
        ("## Press the ` key\nType `y` next", ["`y`"]),
        ("| ` | tick |\n| `y` | code |", ["`y`"]),
        ("Press the ` key\n\nType `y` next", ["`y`"]),
    ],
)
def test_a_code_span_stops_where_markdown_it_ends_inline_content(
    text: str, expected: list[str]
) -> None:
    # The same cases as the phone's inlineCodeMath.test.ts, which checks them against markdown-it.
    assert _spans(text) == expected
