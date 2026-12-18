"""No control character but a newline or a tab reaches the phone or the saved reply
(``gateways.control_chars``): a LaTeX command a stray escape ate is its backslash again."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.gateways import litellm_gateway, provider_call
from app.gateways.control_chars import ControlChars, without_control_chars
from app.tests.behavior.finalize_probe import finalize_reply
from app.tests.fakes import isolated_settings

_SETTINGS = isolated_settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
_MESSAGES = [{"role": "user", "content": "lens"}]


def _chunk(*, content: str | None = None, finish: str | None = None) -> SimpleNamespace:
    delta = SimpleNamespace(content=content, tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=finish)], usage=None)


async def _chunks(*items: SimpleNamespace) -> AsyncIterator[Any]:
    for item in items:
        yield item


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
        # A line's indent is code's own: a tab there stays, never "\times".
        ("```python\nif x:\n\ttimes = 3\n```", "```python\nif x:\n\ttimes = 3\n```"),
        ("all:\n\t@echo hello\n", "all:\n\t@echo hello\n"),  # a Makefile's recipe
        ("one\r\ntwo\x00 three\x1b[0m", "one\ntwo three[0m"),
        ("a\tb", "a\tb"),  # a tab before no command's letters
        # The other escapes are a command at a line's or a reply's start too.
        ("$$\n\x08egin{aligned}", "$$\n\\begin{aligned}"),
        ("$$\n\x0crac{a}{b}\n$$", "$$\n\\frac{a}{b}\n$$"),
        ("\x0crac{1}{2} is half", "\\frac{1}{2} is half"),
        ("plain text\n", "plain text\n"),
    ],
)
def test_no_control_character_but_a_newline_is_kept(text: str, kept: str) -> None:
    assert without_control_chars(text) == kept


@pytest.mark.parametrize(
    ("pieces", "shown"),
    [
        (["\t\t", "return", "\n", "\t}"], "\t\treturn\n\t}"),
        (["a\tb", "\n", "c\td\n"], "a\tb\nc\td\n"),
        (["line one\r", "\n", "line two"], "line one\nline two"),
        (["line one\r\n", "line two"], "line one\nline two"),
    ],
)
def test_a_newline_after_held_text_is_kept(pieces: list[str], shown: str) -> None:
    """Code and a table's rows keep their line breaks through the stream (review of #3116)."""
    controls = ControlChars()
    assert "".join(controls.feed(piece) for piece in pieces) + controls.flush() == shown


def test_a_command_split_across_stream_pieces_is_restored() -> None:
    controls = ControlChars()
    pieces = ["$d = \x0c", "rac{1}{2} ", "\t", "imes 3$\n", "\t", "times = 1"]
    shown = "".join(controls.feed(piece) for piece in pieces) + controls.flush()
    assert shown == "$d = \\frac{1}{2} \\times 3$\n\ttimes = 1"


@pytest.mark.asyncio
async def test_the_stream_sends_no_control_character() -> None:
    """Where the provider's text enters the app (``_stream_chat_once``): every token is clean,
    and a command still held when the stream ends comes out whole."""
    pieces = ["$d_i = \x0c", "rac{10 \t", "imes 15}{5} \t", "imes 2$"]
    stream = _chunks(*(_chunk(content=piece) for piece in pieces), _chunk(finish="stop"))
    with patch.object(provider_call, "acompletion", AsyncMock(return_value=stream)):
        tokens = [
            token
            async for token in litellm_gateway._stream_chat_once(
                settings=_SETTINGS, model_alias="free-chat", messages=_MESSAGES, max_tokens=100
            )
        ]
    shown = "".join(tokens)
    assert shown == "$d_i = \\frac{10 \\times 15}{5} \\times 2$"
    assert not any(char < " " and char not in "\n\t" for char in shown)


@pytest.mark.asyncio
async def test_a_saved_reply_holds_no_control_character() -> None:
    """The ``control_chars`` finalize pass, on the lens reply as it reached the phone."""
    _route, saved = await finalize_reply("a lens of focal length 10 cm, object at 15 cm", _LENS)
    assert "\\frac{f d_o}{d_o - f}" in saved
    assert "\x0c" not in saved
