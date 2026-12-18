"""No control character but a newline reaches the phone or the saved reply
(``gateways.control_chars``): a LaTeX command a stray escape ate is its backslash again."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.gateways import litellm_gateway
from app.gateways.control_chars import ControlChars, without_control_chars
from app.gateways.think_stripper import ThinkStripper

# The lens reply as it reached the phone (STEM live QA, 2026-12-17, phys #26).
_LENS = (
    "$d_i = \x0crac{f d_o}{d_o - f}$  \n"
    "$d_i = \x0crac{10 \times 15}{15 - 10}$  \n"
    "$d_i = 30\\,\\mathrm{cm}$"
)


def test_a_lost_backslash_is_the_latex_command_again() -> None:
    assert without_control_chars(_LENS) == (
        "$d_i = \\frac{f d_o}{d_o - f}$  \n"
        "$d_i = \\frac{10 \\times 15}{15 - 10}$  \n"
        "$d_i = 30\\,\\mathrm{cm}$"
    )


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        (
            "$\x08eta = 2\\alpha$, $\rho = 1000$, $\x0bec{v}$",
            "$\\beta = 2\\alpha$, $\\rho = 1000$, $\\vec{v}$",
        ),
        ("$\theta = 30^\\circ$", "$\\theta = 30^\\circ$"),
        # A line's indent is code's own: a tab there is four spaces, never "\times".
        ("```python\nif x:\n\ttimes = 3\n```", "```python\nif x:\n    times = 3\n```"),
        ("one\r\ntwo\x00 three\x1b[0m", "one\ntwo three[0m"),
        ("a\tb", "a    b"),  # a tab before no command's letters
        ("plain text\n", "plain text\n"),
    ],
)
def test_no_control_character_but_a_newline_is_kept(text: str, kept: str) -> None:
    assert without_control_chars(text) == kept


def test_a_command_split_across_stream_pieces_is_restored() -> None:
    controls = ControlChars()
    pieces = ["$d = \x0c", "rac{1}{2} ", "\t", "imes 3$\n", "\t", "times = 1"]
    shown = "".join(controls.feed(piece) for piece in pieces) + controls.flush()
    assert shown == "$d = \\frac{1}{2} \\times 3$\n    times = 1"


def test_the_stream_sends_no_control_character() -> None:
    """Where the provider's text enters the app: every streamed token is clean."""
    controls, stripper = ControlChars(), ThinkStripper()
    shown = []
    for piece in ["$d_i = \x0c", "rac{10 \t", "imes 15}{5}$"]:
        chunk = SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content=piece), finish_reason=None)]
        )
        read = litellm_gateway._read_chunk(
            chunk, usage=None, stream_meta=None, stripper=stripper, controls=controls
        )
        shown.append(read.text)
    shown.append(stripper.feed(controls.flush()) + stripper.flush())
    assert "".join(shown) == "$d_i = \\frac{10 \\times 15}{5}$"
    assert not any(char < " " and char != "\n" for char in "".join(shown))
