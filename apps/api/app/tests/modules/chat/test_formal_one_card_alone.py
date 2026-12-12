"""One server value pairs with one card by elimination only when the reply has one card."""

from __future__ import annotations

from app.modules.chat.worked.formal_cards import held_to_server
from app.services.formal.answer import FormalValue

_REPLY = """**(a) Mean of the scores**

$\\bar{x} = \\frac{399}{5}$  
$\\bar{x} = 79.8$

**Answer (a)**

```answer
verified: false
\\bar{x} = 79.80
```

**(b) Median of the scores**

$64, 72, \\mathbf{85}, 88, 90$

**Answer (b)**

```answer
verified: false
M = 85
```
"""
_LINE = "Worked out again from the values in the question:"


def _value(value: float, uses: tuple[float, ...] = (72.0, 85.0)) -> FormalValue:
    return FormalValue(part="", symbol="x", value=value, unit="", low=value, high=value, uses=uses)


def test_the_servers_one_value_never_overwrites_another_parts_card() -> None:
    """The mean and median of 72, 85, 90, 64 and 88: the server worked out the mean alone,
    and the median's card, the only one the reader parsed, got it, "M = 79.80" under
    working that reaches 85 (QA chat, 2026-12-12)."""
    out = held_to_server(_REPLY, [_value(79.8)], _LINE, check=True)
    assert "M = 85" in out and "M = 79.80" not in out and _LINE not in out


def test_a_reply_of_one_card_is_still_held_to_the_servers_value() -> None:
    reply = "Add 6 and 7.\n\n**Answer**\n\n```answer\nverified: false\nx = 12\n```\n"
    out = held_to_server(reply, [_value(13.0, (6.0, 7.0))], _LINE, check=True)
    assert _LINE in out and "13" in out
