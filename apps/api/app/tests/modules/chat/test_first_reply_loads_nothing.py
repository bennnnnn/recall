"""A started server finishes its first replies without loading a module on the event loop."""

from __future__ import annotations

import subprocess
import sys

_FIRST_REPLIES = r"""
import asyncio, sys
import app.main
from app import process_bootstrap
from app.tests.modules.chat import test_finalize_speed as speed
import app.core.sympy_executor as pool

pool.run_sympy = speed._inline
process_bootstrap.load_turn_modules()
from app.modules.chat.finalize.finalize_passes import run_finalize_passes

REPLIES = (
    "Hello there. The answer is 42.",
    "Solve:\n\n$$x^2=4$$\n\nso $x=2$.",
    '```reminder\n{"title": "Dentist"}',
    '```quiz\n{"question": "2+2", "options": ["4", "5"], "answer": 0}\n```',
    "```draw\ncircle\n```",
)

async def first_replies():
    before = set(sys.modules)
    for text in REPLIES:
        assert await run_finalize_passes(speed._state(text))
    print("LOADED", sorted(name for name in set(sys.modules) - before if name.startswith("app.")))

asyncio.run(first_replies())
"""


def test_the_first_replies_of_a_started_server_load_no_module() -> None:
    # A process of its own: this one has loaded them long ago.
    run = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _FIRST_REPLIES], capture_output=True, text=True, timeout=120
    )
    assert run.returncode == 0, run.stderr[-2000:]
    assert "LOADED []" in run.stdout
