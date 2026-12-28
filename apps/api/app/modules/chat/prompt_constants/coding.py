"""Code the user pasted: explain it line by line, or say why it fails and fix it.

"Explain this code line by line" used to get a loose bullet list that mixed
`$2$` maths into the code's values, so the phone showed raw dollar signs. A
request to explain, trace or debug a pasted snippet now gets one scannable
shape: the code reformatted in a tagged fence, a bold ``Line N`` label per line
with short bullets, a trace when one is asked for, and the output.
"""

from __future__ import annotations

from app.modules.turn_reading.coding import code_question_kind

# Shared by every shape. A programming answer writes values in code ink; the
# general maths rule (inline `$...$`) does not apply to it.
_CODE_INK = """\
- Code style: identifiers, values, keywords and expressions in `inline code`; short bullets, no \
paragraphs; never `$...$` or LaTeX, even for arithmetic."""

CODE_EXPLAIN_HINT = f"""\
Explain the pasted code:
- One lead sentence on what follows.
- `### 1. The code`: their code unchanged in a language-tagged fence, with real line breaks and \
indentation.
- `### 2. Explain each line`: **Line 1:** `total = 0` on its own line, then 1-3 short bullets, for \
every line.
- Only when they ask for a trace, values per iteration or a loop's result: `### 3. <what they \
asked>` as a ```steps card, one numbered line per iteration (1. **Iteration 1: `n = 2`**) with the \
new state under it (`total = 0 + 2 = 2`), or a small table.
- End with `**Output:**` and what it prints in a ```text block.
{_CODE_INK}"""

CODE_DEBUG_HINT = f"""\
Say what is wrong with the pasted code:
- One sentence naming the error and its line (`IndexError` on line 2).
- `### Why it fails`: 2-4 short bullets on the cause, with the real values from their code.
- `### The fix`: the corrected code in a language-tagged fence, a short comment on the changed line.
- `**Output:**` and what the fixed code prints in a ```text block, when it prints.
{_CODE_INK}"""

# "Run this python code: print(1+1)" got a bare "2", as if Recall ran it. Recall
# never executes code (CLAUDE.md golden rule 5); it says so, then reads the code.
CODE_RUN_HINT = f"""\
You cannot run code, and nothing ran. Say so first in one short sentence ("I can't run code, but \
here's what it would print:"), then give the output in a ```text block, worked out by reading it; \
never word it as if it ran. If it depends on input, files, the network, time or randomness, say on \
what instead of inventing it. Explain line by line only if they ask.
{_CODE_INK}"""

# Repeated next to the user's message: small models drift back to `$2$`.
CODE_INK_REMINDER = (
    "Programming answer: code names, values and expressions go in `inline code` and the code "
    "in a language-tagged fence; no `$...$` math anywhere in this reply."
)


def code_question_hint(text: str) -> str | None:
    """The layout for a pasted-code question, or None."""
    kind = code_question_kind(text)
    if kind == "debug":
        return CODE_DEBUG_HINT
    if kind == "explain":
        return CODE_EXPLAIN_HINT
    if kind == "run":
        return CODE_RUN_HINT
    return None
