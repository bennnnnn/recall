"""One server value pairs with one card by elimination only when the reply has one card."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.formal_cards import held_to_server
from app.modules.chat.worked.formal_pairs import names_another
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


def test_a_card_left_after_the_lettered_ones_is_still_held() -> None:
    """(a) and (b) paired by letter, then an unlettered total card: it is the one card left,
    so the server's third value still corrects it (review of #3029)."""
    reply = (
        "Add 7 and 5, then 6 and 4.\n\n**Answer (a)**\n\n```answer\nverified: false\n12\n```\n\n"
        "**Answer (b)**\n\n```answer\nverified: false\n10\n```\n\n**Total fruit**\n\n"
        "```answer\nverified: false\n21\n```\n"
    )
    uses = (7.0, 5.0, 6.0, 4.0)
    values = [
        FormalValue(part="a", symbol="a", value=12, unit="", low=12, high=12, uses=uses),
        FormalValue(part="b", symbol="b", value=10, unit="", low=10, high=10, uses=uses),
        FormalValue(part="c", symbol="c", value=22, unit="", low=22, high=22, uses=uses),
    ]
    out = held_to_server(reply, values, _LINE, check=True)
    assert "21" not in out.split("**Total fruit**")[1] and "22" in out.split("**Total fruit**")[1]


def test_a_card_named_by_a_formula_in_the_servers_symbol_is_left_alone() -> None:
    """Three consecutive integers summing to 72: the server solved n = 23, and the reply's one
    card, "n+2 = 25", the largest, was "corrected" to "n+2 = 23" (live STEM check,
    2026-12-18). A card named by a formula in the value's symbol answers another quantity."""
    reply = (
        "$3n + 3 = 72$  \n$n = 23$  \n$n+1 = 24$\n\n**Answer**\n\n"
        "```answer\nverified: false\nn+2 = 25\n```\n"
    )
    value = FormalValue(part="", symbol="n", value=23.0, unit="", low=23.0, high=23.0, uses=(72.0,))
    out = held_to_server(reply, [value], _LINE, check=True)
    assert out == reply


@pytest.mark.parametrize(
    ("label", "symbol", "another"),
    [
        ("n+2", "n", True),
        # A digit before a letter is a subscript, never a product: "v_{2f}" reaches here as
        # "v2f" and names v_2's value (review of #3131); "2n" is no card label.
        ("v2f", "v_2", False),
        ("T1a", "T_1", False),
        ("n^2", "n", True),
        ("2\\cdot n", "n", True),
        ("\\frac{n}{2}", "n", True),
        ("\\theta+1", "\\theta", True),
        ("v_0+2", "v_0", True),
        ("n", "n", False),
        ("T_2", "T", False),
        ("A", "x", False),
        ("x+y", "n", False),
        ("n+1", "n_1", False),
        ("n-2", "n", True),
        ("x - 2", "x", True),
        ("v(max)", "v", False),
        ("P(A)", "P", False),
        ("f(2)", "f", False),
        ("x-coordinate", "x", False),
        ("Total(A+B)", "total", False),
    ],
)
def test_names_another_reads_a_formula_in_the_symbol(
    label: str, symbol: str, another: bool
) -> None:
    assert names_another(label, symbol) is another
