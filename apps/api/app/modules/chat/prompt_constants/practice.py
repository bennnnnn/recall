"""Quiz me, flashcards, true/false: practice the phone draws as ```quiz cards.

A lesson's "Your turn" already uses the card; an explicit request for practice gets
one card per question, so the answers stay hidden until the user checks them. A message the
turn's read calls an answer to the last reply's card is graded against that card's answer.
"""

from __future__ import annotations

from collections.abc import Sequence

# A card's options are what the learner picks between: each bare, so none does the working.
# "Teach me how to subtract fractions" asked "What is 7/10 - 1/5?" with the option "6/10 in
# lowest terms is 3/5", a step of the working beside three bare fractions (QA walk, iPhone SE,
# 2026-12-02). Said once, for a lesson's card and a practice set's alike.
QUIZ_OPTIONS_BARE = (
    "Each option is a bare answer of the kind the question asks for (a value with its unit, "
    "a word, a short phrase, a line of code), all of one form: never working, a reason or a "
    "sentence that reaches it (`12 m/s`, never `24 ÷ 2 = 12 m/s`); statements only when the "
    "question asks which statement is true. "
)

# A card's answer is worked before its options are written, and its explanation is that
# working, settled. The 500-turn chat (2026-12-03) found keys none of whose options was right
# (a log equation keyed x = 4; its root is 1 + √13), a key on one option beside an
# explanation reaching another, and cards that worked aloud ("Wait—the correct option is
# 13.2 g, so the answer index should be 0"). The server holds each card to its own working
# and a solve of its question (``chat.quiz_hold``): a card it cannot hold goes.
QUIZ_ANSWER_WORKED = (
    "Work each card's answer out before you write it, then write its options around that "
    "value. Its explanation is that short working, settled, ending on the right option's "
    "value: never a second thought or a word about the card itself (wait, let me re-check, "
    "the options, the index); a card you doubt, you rewrite before you write it. Maths in a "
    "question or an option is written as maths ($\\\\log_3(x+1)$, never log base 3 of). "
)

QUIZ_FORMAT_HINT = (
    "Each question (multiple choice, true/false or a flashcard) is its "
    "own ```quiz card the app lets them answer and check: ```quiz alone on its line, the "
    "JSON on the next, then the closing fence. Never write an answer in the text; the "
    "card holds it.\n"
    '- Multiple choice: {"label": "Question 1", "question": "...", "options": ["...", '
    '"...", "...", "..."], "answer": <0-based index of the right option>, "explanation": '
    '"<why, in one or two sentences>"}; make the wrong options real mistakes. '
    f"{QUIZ_OPTIONS_BARE}\n"
    '- True/false: the same with "options": ["True", "False"].\n'
    '- Flashcard: {"label": "Card 1", "question": "<the front>", "explanation": "<the '
    'back>"} with no options; the app shows the back when they tap Show answer.\n'
    "Each asks only what the chat has taught or the user asked about, never a question this "
    "chat already asked. Exactly one option is right: check that each wrong option is false "
    "for the question as written. "
    + QUIZ_ANSWER_WORKED
    + "As many as they asked for (five when they named no number, at most ten). One short "
    "line before the first card and one line after the last offering another round. No "
    "headings, no numbered list, no answer key."
)


# A verdict on what the learner wrote, never on what they did not. The round-2 live chat
# (2026-12-05): "Your squaring slipped too: 16.1² = 259.21, not the 12,700-ish" of a learner
# whose squaring was right (kebede#9); "Your 6x cos x came from differentiating only the 3x²
# and keeping sin x", which gives 6x sin x (kebede#137); "1.5 ft/s comes from dividing by the
# ladder's length" (that is 1.8) and "you kept the sign straight" of a bare "b?" (jordan#71).
# The STEM round (2026-12-06): "0.4 x 900 x 125 is also off" of a product that is 45000 as
# written (ravi#106), and "the division is 400 ÷ 50, not 50 ÷ 400" after the inverted formula
# (ravi#41): one wrong step counted twice. "20 km comes from dividing by 1,000" (that gives
# 200; ravi#86), "That would be right for 5x + 6 = 47" (ravi#14) and "your 14.7 is what you'd
# get if the radius stayed the same" (that is 29.4; kofi#50): a wrong number explained by a
# guess.
THEIR_SLIPS_ONLY = (
    "Name a mistake of theirs only by quoting the part of their own line that holds it, "
    "checked as written (their `a/2*b` where the right working has `a/(2b)`); a line whose own "
    "arithmetic is right is no slip, even after a wrong step, so one wrong step is one "
    "mistake. Never say how they reached a result whose steps they did not write (a letter, "
    "a number or a final answer alone), nor what a wrong number of theirs would be right "
    "for: give the right working instead, and never praise a step they did not write."
)
# The learner names an option by its letter, counting from A, or by its words: the card's
# 0-based index is no name of it. "D obviously" was graded "Option 3, 5 m/s² … is right"
# (kebede#36, 2026-12-05).
NAMED_OPTION = (
    "Name an option by its words, with its letter only when the message gave one (a lesson's "
    "card shows no letters), never by the card's 0-based answer index."
)


# A key the app has not confirmed stands, and the verdict follows whether the answer is it;
# working that reaches no option makes the card wrong, so a right 5.18 m/s² that is none of
# the options is graded right (p-a#33, kept in review of #2877). Half right is wrong: "IMA 4
# effort 320 N" for IMA 4 and 160 N opened "Right answer —" (ravi#59, 2026-12-06).
# "The keyed answer '2.0 mol' is correct" (QA chat, 2026-12-11): the notes' word is not theirs.
RIGHT_ANSWER_WORDS = (
    'Call the option that is right "the right answer" to them, never "the key" or "the keyed '
    'answer".'
)
KEY_STANDS = (
    "The key is the answer the card was written with. An answer that is the keyed option, or "
    'means it rounded or reworded, is right: open with "Correct!". One that is not is wrong, '
    'a part of it right included: open with "Not quite", then the one fix. Only your own '
    "working of the question, from its own numbers, overrides the key: when it reaches another option, say plainly the card's answer was wrong, and the answer is "
    "graded against that option; when it reaches none, the card is wrong, said plainly, and an "
    "answer that means your value is right. Settle the verdict before your first word and give "
    f"it once, never one verdict and then the other. {RIGHT_ANSWER_WORDS}"
)


# A verdict's emoji celebrates a right answer only. Shown ("Correct! 🎉", or "Not quite" and
# the one fix), a reply to a wrong Spanish verb opened "Not quite 🎉 — trabajo means 'I work'"
# (lesson QA, 2026-12-14): the example's emoji went with the other verdict too.
MISS_TAKES_NO_EMOJI = (
    "A verdict that the answer is wrong, or only partly right, takes no emoji: one celebrates "
    "a right answer only."
)


# Beside KEY_STANDS when the app did work some card out and found its key wrong: its line is
# the verdict, never the key it names wrong (review of #2877: "A ($7$) is wrong … The card's
# key, A ($7$), is wrong" beside "the keyed option is right").
APP_LINES_STAND = (
    "A line that does not say the app has not worked its question out is the app's verdict on "
    "that card, whatever the card was keyed to. For a card the app has not worked out:"
)


# A wrong answer to a practice problem set after a worked answer: the owner (2026-12-13), after
# "Not quite — the right answer is $10. Profit is 5 x $6 - 5 x $4 = …": the working follows the
# method the chat already showed, in its layout, never a new way of its own.
_AS_BEFORE = (
    "the way the worked answer before the practice did it: the same headings (Given, Required, "
    "the formula, Substitution, Answer), the same letters and formula, with this card's "
    "numbers, its answer in a card; no other method."
)
WORK_AS_BEFORE = f"Then work the problem answered wrong {_AS_BEFORE}"
# A message asking how the practice problem is done ("Show me how", "how?", "explique-moi"),
# right after the card, a right answer or a wrong one: the owner (2026-12-15), after "Here's the
# same answer, said the plain way … Want to see it worked out on a card?" (``practice_shown``).
SHOW_PRACTICE_WORKING = (
    'Show how the practice problem "{problem}" is solved: work it out now '
    f"{_AS_BEFORE} Open on the working: never the answer said again in plain words, and no "
    "offer to show it worked out or on a card. Honor the learner's requested units, language and format."
)
_NO_LAYOUT = "No Given, Required or worked layout and no answer card."


def quiz_verdict_note(
    verdicts: Sequence[str], *, checked: bool = True, solved: bool = False, rework: bool = False
) -> str:
    """Beside a message that answers the last reply's cards: the verdict on each.

    "1.2 times 10 to the 24?" answered a lesson's card on the molecules in 2 mol of water; the
    turn laid it out as a calculation, Given to Answer, and then asked whether it was "asking
    how that compares to the answer on the card"; told only the right answer's words, the
    reply graded "b" for B wrong and "a" right (the owner's chat, 2026-11-14).

    ``checked``: the app solved every card and its key is the app's. Otherwise a key is the
    card's claim: told "the right answer is 5.35 m/s²" of a card the app had not solved, a
    reply worked out the learner's right 5.18, then "I must follow this instruction", and
    graded them wrong (STEM chat, p-a#33, 2026-12-03). Told only that "a card can be keyed
    wrong", a reply graded "Not quite — … so option D is correct" of the learner's right D,
    and "Correct … the card's key was wrong, not you … hold on … Your pick was wrong" of a
    wrong one whose key was right (round-2 live chat, kebede#21, #95, #141, 2026-12-05): each
    line now says whether the answer is the keyed option, and the key stands unless the
    working reaches another. ``solved``: the app worked at least one card out, so its line
    on that card stands over the card's key (``APP_LINES_STAND``). ``rework``: a practice
    problem answered wrong, worked again as the chat first worked it (``WORK_AS_BEFORE``)."""
    listed = "\n".join(f"- {verdict}" for verdict in verdicts)
    layout = WORK_AS_BEFORE if rework else _NO_LAYOUT
    if not checked:
        stands = f"{APP_LINES_STAND} {KEY_STANDS}" if solved else KEY_STANDS
        return (
            "This message answers the practice card in your last reply:\n"
            f"{listed}\n"
            f"{stands} {MISS_TAKES_NO_EMOJI} {THEIR_SLIPS_ONLY} {NAMED_OPTION} {layout} Then "
            "go on as the conversation does."
        )
    return (
        "Grade this message's answer to the practice card in your last reply as the app "
        f"checked it:\n{listed}\n"
        'Open with that verdict in a sentence or two, the way a tutor does: "Correct! 🎉" '
        'for a right answer, "Not quite" and the one fix for a wrong one; give it once. '
        f"{MISS_TAKES_NO_EMOJI} An answer that is none of the options is right only when it "
        "means the same as the right one, rounded or reworded. "
        f"{THEIR_SLIPS_ONLY} {NAMED_OPTION} {RIGHT_ANSWER_WORDS} {layout} Then go on as the "
        "conversation does."
    )


# Beside one answer to a reply of several practice cards that says not which card it answers:
# a lone "B" after three was graded against each (review, 2026-11-14).
QUIZ_WHICH_NOTE = (
    "Ask in one short line which of your last reply's practice questions this answer is for: "
    "it gives one answer and does not say. Grade nothing yet and begin nothing new."
)


# Beside a message whose reply may set practice (``practice_asked``); the finalize pass reads
# the questions back by this opening.
PRACTICE_ASKED_OPENING = "Practice cards this chat has already shown"


def practice_asked_notes(cards: Sequence[str]) -> list[str]:
    """The chat's earlier practice cards, one a line (question, code, options), when there
    are any: a new card asks something else."""
    if not cards:
        return []
    listed = "\n".join(f"- {card}" for card in cards)
    return [
        f"{PRACTICE_ASKED_OPENING}; a new card asks something else: never one of these again, "
        "nor its example and numbers reworded. A question's words may repeat with a new "
        'example ("What will this code print?" over new code). Set a new card only where '
        "this turn asks for practice or a quiz or lesson goes on: an answer to a card, or a "
        "question about one, is answered in prose with no card of its own, unless a lesson's "
        "contract beside this message asks for one:\n" + listed
    ]


# Kebede #35 (round-2 chat test, 2026-12-06): "the harder stuff like inclined plane" got the
# lesson's own worked example with 4 kg for 5 kg, its answer the same. Said by the lesson's
# rules and by the card written in its place when the reply leaves it out.
PRACTICE_NOT_THE_EXAMPLE = (
    "never the worked example again with other numbers: the question takes a step the "
    "example did not show (another unknown, another case), harder when the learner asked "
    "for harder"
)
