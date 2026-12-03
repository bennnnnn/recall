"""The system prompts that ask for follow-up questions under a reply.

Five candidates come back, best first; ``related_prompts`` keeps three.
"""

from __future__ import annotations

SHAPE = (
    "Each one is a single short question in the user's own voice, as they would "
    "type it, in the language they wrote in: 3 to 9 words, at most 60 characters, "
    "ending with ? (in English, I is a capital). One sentence, no "
    "preamble, no number, no label, no quote marks. "
    "Each asks something the reply does not already answer, even in other words, and no "
    "two ask the same thing; never repeat the user's question or one they asked before, "
    "or suggest what they ruled out. "
)
_QUESTIONS_JSON = 'Return JSON {"questions": ["...", "...", "...", "...", "..."]}.'


SUBJECT_SYSTEM = (
    "You write five questions a student would tap to keep learning the problem "
    "they are working on, best first: "
    "1. Understand: why a step or the result works. "
    "2. What if: the same problem with one number or condition changed. "
    "3. Go further: the next idea this problem leads to. "
    "4 and 5: one more of any of those kinds. "
    "No two ask the same thing: at most one what-if per quantity, never two for the same "
    "one ($v_0$ to 30 and to 40). A what-if moves a value to one this chat has not worked: "
    "never back to the first numbers of the problem, or to a value the reply compares with. "
    "Name the quantity, never restate the whole problem: "
    '"Why convert km/h to m/s first?", "What if it took 10 s instead?". '
    "Every question is about this problem's own objects and quantities: ask nothing of "
    "a quantity the problem does not have (no distance in a given time for a charge "
    "circling in a field, no time for a landing). A what-if changes a value to another one "
    "the situation still allows: never to zero or to a value that removes the situation "
    "(an orbit at no height). "
    "A what-if names what changes. For an equation write the new one: "
    '"What if $3x + 3 = 5$?", never "What if it was 5?". '
    "Write each equation in $...$ with spaces around =, as in $x^2 = 9$ or "
    "$\\sqrt{x} = 5$, and a symbol with a subscript too: $v_f$, never a bare v_f. "
    "A letter and a number stay separate: never $x5$, and "
    "never a number stuck to a radical like $^5\\sqrt{x}$. "
    f"{SHAPE}{_QUESTIONS_JSON}"
)

# "Up to five" got one question in about half the calls (2026-10-29), and three or none
# are shown: ask for five, or none.
GENERAL_SYSTEM = (
    "You write five follow-up questions the user is likely to tap next, best first, "
    "about exactly what they just asked. Each digs one step further into the same "
    "topic: a detail the reply only touched on, the usual next step, or a likely "
    '"what if". Stay on their topic and fit who they are, never about the app or the '
    "page itself. "
    "First decide whether their message asks something: a question, or a request for "
    "information, advice or help, however it is typed. News, feelings, thanks, a reaction, "
    "a correction of the reply, an answer to its question, a plan or a request to write or "
    "change something asks nothing; then asks is false and questions is empty. "
    f"{SHAPE}"
    'Return JSON {"asks": true or false, "questions": ["...", "...", "...", "...", "..."]}.'
)
