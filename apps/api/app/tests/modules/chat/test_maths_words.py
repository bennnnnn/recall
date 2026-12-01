"""Words a reply sets as maths letters are set upright (``chat.maths_words``).

Free's shirt-on-sale reply (2026-12-01) wrote ``$discount_{rate} = 25\\,\\%$`` and
``$final_{price} = 30 \\times 1.08$``: italic letters read as a product. Symbols, commands,
units, word groups and code stay as written.
"""

from __future__ import annotations

import pytest

from app.modules.chat.maths_words import upright_words, upright_words_in_reply
from app.tests.behavior.latex_check import latex_problems


@pytest.mark.parametrize(
    ("tex", "shown"),
    [
        (r"discount_{rate} = 25\,\%", r"\text{discount}_{\text{rate}} = 25\,\%"),
        (r"final_{price} = 30 \times 1.08", r"\text{final}_{\text{price}} = 30 \times 1.08"),
        (r"tax_rate", r"\text{tax}_{\text{rate}}"),
        (r"cost_{total} = 5", r"\text{cost}_{\text{total}} = 5"),
        (
            r"discounted = price \times (1 - \frac{discount_{rate}}{100})",
            r"\text{discounted} = \text{price} \times (1 - \frac{\text{discount}_{\text{rate}}}{100})",
        ),
        # In a formula holding a word, a shorter run is a word too.
        (r"\frac{distance}{time}", r"\frac{\text{distance}}{\text{time}}"),
        (r"Area = length \times width", r"\text{Area} = \text{length} \times \text{width}"),
    ],
)
def test_upright_words_sets_a_word_symbol_as_text(tex: str, shown: str) -> None:
    assert upright_words(tex) == shown


@pytest.mark.parametrize(
    "tex",
    [
        r"PE = mgh",
        r"KE = \frac{1}{2}mv^2",
        r"v_{avg} = 3",
        r"vmax = 12",
        r"\sin x + sinx",
        r"max_{x} f",
        r"log_{10} 100",
        r"theta = 30",
        r"x^2 - 5x + 4",
        r"\text{white pigment} = 5",
        r"\mathrm{USD}\ 40",
        r"\operatorname{area}(x)",
        r"\begin{pmatrix}1\\2\end{pmatrix}",
        r"\ce{H2O}",
        r"KE_{max} = 3\,\mathrm{J}",
        # A symbol's subscript is its label (STEM sweep, 2026-12-01).
        r"v_{final} = v_i + at",
        r"P_{dry} = P_{total} - P_{water}",
        r"E^\circ_{cell} = E^\circ_{cathode} - E^\circ_{anode}",
    ],
)
def test_upright_words_leaves_symbols_commands_and_word_groups(tex: str) -> None:
    assert upright_words(tex) == tex


def test_upright_words_in_reply_reads_inline_maths_and_cards_only() -> None:
    reply = (
        "It costs $40 and $50 in all.\n"
        "$final_{price} = 30 \\times 1.08$\n"
        "`$price_{x}$` in code\n\n"
        "```python\nfinal_price = 32.4\n```\n\n"
        "**Answer**\n\n```answer\nverified: true\nfinal_{price} = \\$32.40\n```\n"
    )
    shown = upright_words_in_reply(reply)
    assert "It costs $40 and $50 in all." in shown
    assert "$\\text{final}_{\\text{price}} = 30 \\times 1.08$" in shown
    assert "`$price_{x}$`" in shown
    assert "final_price = 32.4" in shown
    assert "verified: true\n\\text{final}_{\\text{price}} = \\$32.40" in shown
    assert latex_problems(shown) == []


def test_a_card_in_words_is_no_formula() -> None:
    reply = "```answer\nverified: true\nnot prime\n```"
    assert upright_words_in_reply(reply) == reply


def test_a_chemistry_card_keeps_its_letters() -> None:
    reply = "```answer\nnotation: chemistry\nsodium_{chloride}\n```"
    assert upright_words_in_reply(reply) == reply
