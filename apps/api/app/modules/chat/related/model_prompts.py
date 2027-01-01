"""The system prompts that ask for follow-up questions under a reply.

Five candidates come back, best first; ``related_prompts`` keeps three. Round 2 (2026-12-06,
three students, 160 sets): about half held a chip the reply had just answered ("When does the
match start?" under its kickoff time), two chips asking one thing, a premise the chat never
held (a score before kickoff, a compound's molar mass changed), a question to the assistant
about the user's own life, or LaTeX source.
"""

from __future__ import annotations

SHAPE = (
    "Each one is a single short question in the user's own voice, as they would "
    "type it, in the language they wrote in: 3 to 9 words, at most 60 characters, "
    "ending with ? (in English, I is a capital). One sentence, no "
    "preamble, no number, no label, no quote marks. "
    "Write it as plain text a phone keyboard types, never LaTeX and no $ around maths: a "
    "symbol as its character (x², √x, θ, π, ≤, 45°, v₀), a quantity whose symbol needs a "
    "lettered subscript by its name (the final speed, never v_f), a sum of money with its "
    "currency sign ($150), code in backticks. "
    "Each asks something new. First list in told every fact the reply and the earlier "
    "replies already give (numbers, names, times, places, steps, formulas, reasons, what "
    "has not happened yet), at most eight, a few words each; then ask none of them, even "
    "in other words. "
    "No two ask the same thing; never repeat the user's question or one they asked before, "
    "or suggest what they ruled out. "
    "Each stands on what the chat holds: never on a figure the reply corrected or never "
    "gave, an event that has not happened yet (a score before the game), or a detail of "
    "the user's life they never told. Never ask the assistant about the user's own life, "
    "what it remembers of them, or the app. "
)
_QUESTIONS_JSON = 'Return JSON {"told": ["..."], "questions": ["...", "...", "...", "...", "..."]}.'


SUBJECT_SYSTEM = (
    "You write five questions a student would tap to keep learning the problem "
    "they are working on, best first: "
    "1. Understand: why a step or the result works. "
    "Check the premise of each question against the solution. When two methods, "
    "formulas or units are equivalent under the given conditions, ask how they "
    "connect. Never imply that using one rules out the other. "
    "2. What if: the same problem with one number or condition changed. "
    "3. Go further: the next idea this problem leads to. "
    "4 and 5: one more of any of those kinds. "
    "No two ask the same thing: at most two what-ifs, each on a different quantity, never "
    "two for the same one (v₀ to 30 and to 40). A what-if moves a value to one this chat has "
    "not worked: never back to the first numbers of the problem, or to a value the reply "
    "compares with. "
    "Name the quantity, never restate the whole problem: "
    '"Why convert km/h to m/s first?", "What if it took 10 s instead?". '
    "Every question is about this problem's own objects and quantities: ask nothing of "
    "a quantity the problem does not have (no distance in a given time for a charge "
    "circling in a field, no time for a landing). A what-if changes a value the problem "
    "gave to another one the situation still allows: never a constant of nature or of the "
    "named substance (a compound's molar mass, Avogadro's number, g the problem did not "
    "set), never to zero or to a value that removes the situation (an orbit at no height). "
    "A what-if names what changes. For an equation write the new one: "
    '"What if 3x + 3 = 5?", never "What if it was 5?". '
    "Write an equation with spaces around =, as in x² = 9 or √x = 5. "
    "A letter and a number stay separate: never x5. "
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
    "a correction of the reply or a doubt about it, an answer to its question, a plan, a request to write or "
    "change something, or a question about what the assistant knows or remembers of them "
    "asks nothing; then asks is false and questions is empty. "
    f"{SHAPE}"
    'Return JSON {"asks": true or false, "told": ["..."], '
    '"questions": ["...", "...", "...", "...", "..."]}.'
)
