"""The model's own drawing of a physics situation goes where the server draws the picture.

The owner's GCSE set (2026-11-16) got field patterns as rows of slashes and arrows in code
blocks; ``field_sketch_replies.json`` holds those two replies as they came.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules.physics.sketches import without_model_drawings, without_sketches

_REPLIES = json.loads((Path(__file__).parent / "field_sketch_replies.json").read_text())["replies"]


@pytest.mark.parametrize("index", range(len(_REPLIES)))
def test_the_owners_ascii_fields_are_taken_out_and_the_words_stay(index: int) -> None:
    reply = _REPLIES[index]["reply"]
    kept = without_model_drawings(reply)
    assert "```" not in kept
    assert "\\" not in kept and "( + )" not in kept
    # The words that explain the pattern stay.
    assert "positive test charge" in kept or "Arrows" in kept
    assert "strongest" in kept.lower() or "greatest strength" in kept.lower()


def test_a_table_of_slashes_is_a_drawing() -> None:
    text = (
        "The pattern:\n\n| \\ | | / |\n|---|---|---|\n| - | + | - |\n| / | | \\ |\n\nLines go out."
    )
    assert without_model_drawings(text) == "The pattern:\n\nLines go out."


def test_a_table_of_words_and_numbers_stays() -> None:
    text = "| Charge | Field |\n|---|---|\n| +2 C | outward |\n| -1 C | inward |"
    assert without_model_drawings(text) == text


@pytest.mark.parametrize(
    "block",
    [
        "```python\nprint('|---|')\nx = '/\\\\'\n```",
        "```\nF = q E\nE = k q / r^2\n```",
    ],
)
def test_code_and_formulas_in_blocks_stay(block: str) -> None:
    text = f"Working:\n\n{block}\n\nDone."
    assert without_model_drawings(text) == text


def test_a_mermaid_diagram_goes_unless_the_user_asked_for_one() -> None:
    text = "Here:\n\n```mermaid\ngraph TD\nA[+] --> B[-]\n```\n\nThat is the field."
    assert "mermaid" not in without_model_drawings(text)
    assert without_model_drawings(text, "make a flowchart of it") == text


_PIPE = (
    "Laminar flow moves in smooth layers.\n\n"
    "### Streamline Flow\n"
    "```text\n"
    "|------------------- Pipe Wall -------------------|\n"
    "|                                                 |\n"
    "|  ~~~~  ~~~~  ~~~~  ~~~~  ~~~~  ~~~~  ~~~~      |\n"
    "|  ~~~~  ~~~~  ~~~~  ~~~~  ~~~~  ~~~~  ~~~~      |\n"
    "|  Velocity profile: Parabolic (fastest in center)|\n"
    "```\n"
)


def test_a_picture_boxed_in_bars_goes_with_the_heading_over_it() -> None:
    """A textbook round (2026-11-25) drew laminar flow as rows of tildes boxed in bars, in
    ```text blocks under their own headings: on a physics turn they go, picture or none."""
    assert without_sketches(_PIPE) == "Laminar flow moves in smooth layers.\n"


@pytest.mark.parametrize(
    "rows",
    [
        ["┌─────┬───────┐", "│ t   │ v     │", "├─────┼───────┤", "│ 0   │ 0     │",
         "│ 2 s │ 4 m/s │", "└─────┴───────┘"],
        ["+-------+--------+", "| A     | 20 m/s |", "| B     | 16 m/s |", "+-------+--------+"],
        ["+-------+--------+", "| car   | v      |", "+=======+========+", "| A     | 20 m/s |",
         "| B     | 16 m/s |", "+-------+--------+"],
        ["╭─────┬───────╮", "│ t   │ v     │", "│ 2 s │ 4 m/s │", "╰─────┴───────╯"],
        ["┏━━━━━┳━━━━━━━┓", "┃ t   ┃ v     ┃", "┃ 2 s ┃ 4 m/s ┃", "┗━━━━━┻━━━━━━━┛"],
    ],
    ids=["light-box", "plain-plus", "plain-header", "rounded", "heavy"],
)  # fmt: skip
def test_a_data_table_in_characters_is_no_drawing(rows: list[str]) -> None:
    """A table whose rows hold words or numbers in two cells is data, kept on a physics
    turn, whatever its frame (review of #2603: a +---+ table of 20 m/s and 16 m/s read as a
    plot and went)."""
    table = "```text\n" + "\n".join(rows) + "\n```\n"
    assert without_sketches(table) == table
    assert without_model_drawings(table) == table


def test_a_text_table_with_borders_is_no_drawing() -> None:
    table = "```text\n+-----+------+\n| m   | 2 kg |\n| v   | 3 m/s|\n+-----+------+\n```\n"
    assert without_sketches(table) == table


_LOOSE_WAVE = """Here it is:

      Amplitude (A)
          ^
          |      /\\      /\\
          |     /  \\    /  \\
          |    /    \\  /    \\
          |   /      \\/      \\
----------+--/----------------\\--------> Direction of Propagation
   Trough                      Trough

      <------- Wavelength (λ) ------>

### Key Features

1. **Crest**: the highest point.
"""


def test_a_sketch_drawn_outside_a_fence_comes_off() -> None:
    # Physics round (2026-12-02): a transverse wave in slashes, written as prose, above the
    # app's own wave.
    out = without_model_drawings(_LOOSE_WAVE, "Draw a transverse wave.")
    assert "/\\" not in out and "Trough" not in out
    assert "### Key Features" in out and "**Crest**" in out


@pytest.mark.parametrize(
    "text",
    [
        "| t (s) | v (m/s) |\n|---|---|\n| 1 | 2 |\n| 2 / 3 | 4 |\n",
        "The ratio a/b = c/d holds, and so does x/y = 2/3.\n",
        "Steps:\n\n  1. Divide 6/2.\n  2. Then 3/1.\n  3. Then 9/3.\n",
        "- Speed:\n  - $v = f\\lambda$, so it moves faster.\n  - The period is $T = 1/f$.\n",
        "| t (s) | v (m/s) |\n|---|---|\n| 1 | 2 |\n\n| 10 | 20 |\n",
        # Formulas are working, never strokes (review of #2718).
        "**Formula:**\n\n- \\(F = ma\\)\n- \\(a = F/m\\)\n- \\(v = at\\)\n\n**Answer:** 2\n",
        "$$\\begin{aligned} a &= F/m \\\\\n v &= at \\\\\n s &= ut \\end{aligned}$$\n",
    ],
)
def test_words_and_tables_with_slashes_stay(text: str) -> None:
    assert without_model_drawings(text, "Draw it.") == text


def test_a_sketch_the_user_asked_for_stays() -> None:
    assert without_model_drawings(_LOOSE_WAVE, "Draw a wave as ASCII art.") == _LOOSE_WAVE
