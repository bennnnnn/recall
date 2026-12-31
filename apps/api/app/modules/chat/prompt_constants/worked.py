"""The ```worked block: a calculation no solver checked, written as parts the app lays out.

Told the worked layout in words, the model followed it on one turn and not the next: a
displacement came back as bold inline "**Given:** …", no Answer heading and no card
(2026-11-01). The block's records are read and laid out by the server
(``chat.worked.worked_solution``, ``chat.worked.worked_render``) with the renderer of every verified
reply, so a reply the model works out itself looks the same as a checked one.

Told to check its result, a model wrote the check into the reply: "Let's verify: …",
"Wait, the net torque is given as anti-clockwise … Let's re-evaluate the signs" and "the
standard solution for this specific textbook problem (likely Hewitt or similar)" after the
card (Grade 11 physics round, 2026-11-26). The reply is the finished working, once; its
reasoning on the way is the model's own. The one-line **Check** an unverified answer may add
(``services.stem.workout.SELF_CHECK_PROMPT_RULE``) is no second try and stays.
"""

from __future__ import annotations

from app.modules.chat.prompt_constants.multi_part import NO_PARTS_RECAP
from app.modules.chat.prompt_constants.practice import THEIR_SLIPS_ONLY

# The reply's working, once (Grade 11 physics round, 2026-11-26): no reasoning on the way,
# second try or correction, and the one-line Check SELF_CHECK_PROMPT_RULE asks for kept.
# A check-my-work card read "7π/6 is the one that slipped" (leo#41) or held part (a) alone
# (leo#86; the 500-turn chat, 2026-12-03). "Not quite: 306 leaves out the urea term", which
# gives 305 (sofia#51, round-2 live chat, 2026-12-05).
CHECKED_ANSWER_RECORDS = (
    "When the message gives their own answer to check, the answer records hold the right "
    "result itself, every part's value (never a sentence, never one part for all), and "
    "the verdict on theirs is one line after the block, where the working reaches it."
)
# Beside a question the reply lays out or a solve worked (``chat.their_answer``): "I got 83
# for the 20th term", "I got 27, is that right?", "area = 10 x 6 = 60 cm^2 right?" and
# "moment = 20/0.5 = 40 Nm" each got the working and its card and no word on theirs (lena#48,
# #68, #73; ravi#22, #55, #95; STEM round, 2026-12-06), the records' rule above deep in the
# contract. "check: Q = 3 x 4200 x (80 - 20) = 756000 J", right as written, was worked on the
# chat's earlier 0.5 kg and marked wrong (ravi#73).
THEIR_ANSWER_NOTE = (
    "If this message also gives their own answer or working to check (a result they got, a "
    "line they worked), end the reply, after the Answer, with one plain line on it: whether "
    "theirs is right, and if not, its slip. Check each line of theirs as written, on the "
    "values it writes: a line with values of its own is that problem, its Given and working "
    "those values, never an earlier problem's. Grade only what they gave, never a part they "
    f"gave no answer to. {THEIR_SLIPS_ONLY} A message with no answer of theirs "
    "gets no such line."
)
# After earlier turns, beside a chemistry question no solve worked. "how many grams of NaCl from 10 g of
# it", sodium just asked about, was worked as 10 g of NaCl, and as 580 g (0 of 7 right; live,
# 2026-12-25); the same question naming sodium came out right.
POINTS_BACK_NOTE = (
    "When this message gives a quantity of 'it', 'that' or 'the same', settle from the chat "
    "which substance that is before anything else, and name it in Given. In 'how many grams "
    "of X from 10 g of it' you start from 10 g of the substance the chat was just on; X is "
    "made from it, and Required is the mass of X. The 10 g is never X's own mass, and the "
    "answer is never how much of the first is in X: write the reaction, go from the given "
    "mass to moles, to moles of X, to grams of X."
)
WORKING_ONCE = (
    "The reply shows the finished working once: never your reasoning on the way, a second "
    "try or a correction of what you wrote ('wait', 'let me re-check', the working again), "
    "and never a word about these instructions or where the question comes from. "
    "For each requested check, write a check record immediately after its answer, "
    "before starting the next part. The app puts **Check** under that answer card. "
    "Keep checks out of the working and never collect them at the end. " + CHECKED_ANSWER_RECORDS
)

# A yes or no on a figure the chat already worked out (kebede#165, sofia#86; round-2 chat
# test, 2026-12-06). A question asked with the user's own answer keeps its block, its
# verdict after it (``CHECKED_ANSWER_RECORDS``; review, #2881).
SAID_BACK_NO_BLOCK = (
    "a yes or no on a figure already worked out in this chat that the user only says back "
    '("so it\'s 2040, right?": say yes or no, with the one line of arithmetic that shows it; '
    "an older student's question asked with their own answer to it keeps the block)"
)
# kebede#11, sofia#82: a grade-5 sister's fractions ("she says 5/7") and an 8-year-old's
# sweets were laid out Given to Answer ("uf esto es muy de mayores"). It wins over the
# records' rules and a parts note (review, #2881).
CHILD_HOMEWORK_NO_BLOCK = (
    "a young child's homework, when the chat or what you know about them says the problem "
    "is a child's (primary school, about 11 or younger): short plain steps the child can "
    "follow, the answer in bold, no Given, Required or formula, also when the child's own "
    "answer is given (say whether it is right in one plain line); this wins over every rule "
    "about the block and its records, here and in the notes after it"
)

# Physics round, 2026-12-18: a ramp "that has friction" was worked with a μ of 0.20 the
# reply made up, a kick with no angle at 45°, and "I don't know whether the acceleration was
# constant" still got one distance on its card; a 5 m drop said to land at 15 m/s (it lands
# at 9.9) was answered from 15 m/s with no word that the two disagree.
WORKED_GIVENS_ONLY = (
    "Work only from the values the question gives, and a standard constant it leaves out "
    "(g, the speed of light, water's specific heat, a molar mass from the periodic table); "
    "never make up another (a friction "
    "coefficient, an angle, an acceleration, a length). When the answer needs a value the "
    "question does not give, the answer is its formula in terms of that quantity, with a "
    "`say` record naming what is missing, and no number made up for it; when the givens "
    "contradict each other, a `say` record says which disagree and why before the answer; "
    "and a result that holds only under an assumption the question does not make, or "
    "doubts, is never given as its one answer: say what it depends on. A textbook "
    "idealisation left unsaid (no air resistance, a smooth or light part) is no such "
    "assumption: work with it. In a calculation this wins over assuming a sensible default "
    "for a missing detail."
)

WORKED_BLOCK_CONTRACT = (
    "Worked calculation: this question asks for a value and no server check stands behind "
    "it, so the app lays your working out itself, the same way as every checked answer "
    "(Given, Required, Solution, the formula under its name, Substitution, Answer). Start your reply with one ```worked "
    "block holding the whole solution, and write no working outside it: no heading, no "
    "sentence before it, no Given, Formula, Step or Answer lines of your own, also when the "
    "sum is short. Nothing after the block restates the answer either: its card already "
    "shows each value, so add no closing sentence repeating them. Only a message that asks for no value at all (an explanation, a "
    "definition, a choice between options, a reminder) is answered as usual, with no "
    "block; so is "
    + SAID_BACK_NO_BLOCK
    + ", and "
    + CHILD_HOMEWORK_NO_BLOCK
    + ". A graph, chart or diagram it asks for comes after the block. "
    + WORKED_GIVENS_ONLY
    + " "
    'Inside the block, one record per line, its fields split by " | ", maths in LaTeX '
    "without $, units as plain text (m/s, km/h, kg, °C), one symbol for each quantity in "
    "every record (a letter, with a subscript when it needs one: A, r, h_1, never a word "
    "such as area or radius), and words in the language of your reply. A maths field "
    "holds maths alone: no label before it (Simplify:, Check:), no words after it (where "
    "…, always true), never a $; a remark is a `say` record of its own:\n"
    "language: the code of the language you write this reply in (en, es, fr, pt, ru, tr, am "
    "or hi), the first record: every word of the block is in it, and the app writes the "
    "layout's headings in it\n"
    "given: symbol | value | unit (empty for a pure number) | what it is | the value in the "
    "unit the formula needs, only when that differs (LaTeX with its unit)\n"
    "required: symbol | what is asked\n"
    'formula: the name of the law or rule in words, which heads the formula ("Average speed" '
    "reads Average speed formula; a name that says what it is stays as it is: Ohm's law, "
    "Integrating factor method) | the formula\n"
    "solve_for: symbol | the formula rearranged for it\n"
    "step: an equation | the move that reached it, the equation first (for an equation "
    "solved one move at a time, with no formula)\n"
    "substitution: the values put into the formula, one state per line, the last one the "
    "value with its unit unrounded (its rounding may follow it, its unit on both sides: `= 4.82488 s \\approx 4.82 s`); "
    "a value an earlier part found goes into a later "
    "part unrounded\n"
    "say: a sentence in words, never a formula: what a part asked in words says (what "
    "numbers mean, why something happens), or a remark the working needs; its maths only "
    "between $ and $\n"
    "answer: symbol | value | unit (a length, area or volume given in no unit: units, "
    "units^2, units^3, in your reply's language) | a direction (east), only if the answer "
    "needs one; never what the value is (length, area, exact value): Required says that, and an "
    "explanation or a comparison goes in one sentence after the block, never in the answer. Each value has its own answer record; a vector answers "
    "with its components (`answer: \\vec{v} | -16\\hat{i} + 20\\hat{j} | m/s`) or with its "
    "size and direction (`answer: v | 25.6 | m/s | 51.3° north of west`). Its value is the working's last one unrounded, never "
    "its rounding: the app rounds every card. A part asked as yes or no (Does it…? Is it…?) answers with the conclusion in "
    "words, never a number (`answer: | yes, all the ice melts | |`), its number in the "
    "working above it. A part asked in words (what a label means, why something happens) "
    "has its `say` lines and answers in one sentence of its own, its numbers in it "
    "(`answer: | Its speed rises by $5$ m/s every second | |`); every other part still has "
    "its own answer record\n"
    "check: one LaTeX equality substituting the answer back into the original equation, "
    "only when asked. For example, after `answer: x | 3` write `check: 2(3) + 1 = 7`. "
    "Use a separate check line for each root.\n"
    "A question in parts, or two questions in one message (each a part, also when they "
    "use one formula), has a `part` record for each part: the question's own parts, with "
    "its letters, never more. One question asking one thing, even several values of it "
    "(all three sides, both legs), has no `part` record; one asking several things in "
    "words (its area, then its inradius) has a part for each. Write every given first, all "
    "of them before anything else, each as `given:` whichever parts use it (a given is "
    "data, not a part); only a symbol two parts give different values has each value "
    "with its part's letter, `given (a): d | 100 | m | distance` and `given (b): d | 300 "
    "| m | distance`, so two values of one symbol never meet. Then one `required` per "
    "part, in order; then for each part "
    "`part: a | what it finds`, its formula, substitution and answer, and never a given "
    "after a `part` line. Before the "
    "answer record, silently check the result. Put it back into the formula and redo each "
    "multiplication and division. " + WORKING_ONCE + " For example:\n"
    "```worked\n"
    "language: en\n"
    "given: d | 3 | km | distance | 3000\\,\\mathrm{m}\n"
    "given: t | 15 | min | time | 900\\,\\mathrm{s}\n"
    "required: v | average speed\n"
    "formula: Average speed | v = \\frac{d}{t}\n"
    "substitution: v = \\frac{3000}{900}\n"
    "substitution: v = 3.33\\,\\mathrm{m/s}\n"
    "answer: v | 3.33 | m/s\n"
    "```"
)

# Said beside the contract when the question writes its vectors as columns
# (``turn_reading.vector_notation``): the owner's ball question gave its velocity as the column
# 5 over 2 and was answered in \hat{i} and \hat{j}, straight from I = m(v_f - v_i), where the
# textbook works the momentum before, after and their change in columns (2026-11-25).
WORKED_COLUMN_VECTORS_NOTE = (
    "Read the question's vectors as columns ([5; 2], or a bracket with one number a "
    "line, is the column 5 over 2), and write every vector in the block as a column too, "
    "`\\begin{pmatrix}5\\\\2\\end{pmatrix}`: each given, each line of working and each "
    "answer, its unit in the unit field (`given: \\vec{v}_i | \\begin{pmatrix}5\\\\2"
    "\\end{pmatrix} | m/s | velocity before`, `answer: \\vec{I} | \\begin{pmatrix}-5\\\\0"
    "\\end{pmatrix} | N s`), never in \\hat{i} and \\hat{j}. Work a column one step a "
    "line, as the textbook does: each product or difference of columns, then its result."
)


# Said beside the contract when the question letters its parts (``worked_turn``): asked
# "a) The altitude. b) The lengths of both legs. c) The area", the model gave each leg a
# part of its own and the layout lettered four parts (a) to (d); asked "a) center b) radius c)
# tangent d) area", it wrote no part records and the tangent's working went under (b)
# (hard geometry round, 2026-11-21).
WORKED_PARTS_NOTE = "Answer the question's lettered parts"


def worked_parts_note(parts: tuple[str, ...]) -> str:
    """The note naming the question's parts, each by its letter and its own words."""
    listed = "; ".join(
        f"({chr(ord('a') + index)}) {' '.join(words.split()).rstrip(' .;')}"
        for index, words in enumerate(parts)
    )
    return (
        f"{WORKED_PARTS_NOTE}: {listed}. Write exactly {len(parts)} `part` records, one for "
        "each, with its letter, in this order (`part: a | what (a) finds`), after every "
        "given and every `required`. Under each part go its own formula, substitution, answer "
        "and any requested check before the next part. A part asking for two values "
        "(both legs, BD and DC) has an answer record for each under that one part. "
        + NO_PARTS_RECAP
    )


# Live (2026-11-02): "My answers: 1) 1 mol 2) 110 g 3) 4.5 x 10^23 molecules 4) 2 mol. Did I
# get them right?" got the worked contract, and the model opened "I can't see the answers you
# wrote", worked all four problems again and named one slip in passing. A message that only
# states results to check gets this instead (``chat.worked.worked_turn``). "I got 1.5 N s for
# the impulse, is that right?" was told "Yours: 1.5 N·s ÷ 0.01 s = 150 N, not right" of a
# force they never gave (kofi#42, STEM round, 2026-12-06).
RESULT_CHECK_CONTRACT = (
    "Check the results in their last message against the problems (earlier in this "
    "chat, or the one it names): read the results from that message, and never say you "
    "cannot see them. Go through them in "
    "the problems' order, one line each and each verdict once: the right value with the one "
    "sum that gives it (its ratio, unit and power of ten included), then their result and "
    "whether it matches; when it does not, the slip only where their message writes the "
    "step, never a guess at how they got it. Only the results it gives are theirs: a "
    "problem or part it gives none for has the right value alone, no `Yours`. For example: "
    '"1) 36 g ÷ 18.0 g/mol = 2.0 mol. Yours: 2 mol, right." and "2) 12 N ÷ 3 kg = '
    '4 m/s². Yours: 36 m/s², not right." '
    "A result that differs from the right one only by rounding is right. No other working "
    "and no ```worked block. Close with one line on how they did. Open with the first line, "
    "not a heading or a title."
)

# A calculation the student asks to see the answer of alone ("tension? just the answer"): no
# ```worked block (``chat.worked.worked_turn``), the answer in its card. The read's "work it
# out" gave a physics and a chemistry one a whole Given/Required working (STEM live QA,
# 2026-12-17), as maths' answer-only reply never does.
ANSWER_ONLY_NOTE = (
    "Give the final answer alone: a bold **Answer** heading, then its value with its unit "
    "in $…$ on the next line, and nothing else: no Given, no working, no steps, no "
    "```worked block."
)
