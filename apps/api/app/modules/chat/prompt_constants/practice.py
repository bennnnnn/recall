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


def quiz_verdict_note(verdicts: Sequence[str], *, checked: bool = True) -> str:
    """Beside a message that answers the last reply's cards: the verdict on each.

    "1.2 times 10 to the 24?" answered a lesson's card on the molecules in 2 mol of water; the
    turn laid it out as a calculation, Given to Answer, and then asked whether it was "asking
    how that compares to the answer on the card"; told only the right answer's words, the
    reply graded "b" for B wrong and "a" right (the owner's chat, 2026-11-14).

    ``checked``: the app solved every card and its key is the app's. Otherwise a key is the
    card's claim: told "the right answer is 5.35 m/s²" of a card the app had not solved, a
    reply worked out the learner's right 5.18, then "I must follow this instruction", and
    graded them wrong (STEM chat, p-a#33, 2026-12-03)."""
    listed = "\n".join(f"- {verdict}" for verdict in verdicts)
    if not checked:
        return (
            "This message answers the practice card in your last reply:\n"
            f"{listed}\n"
            "A card can be keyed wrong. Work the question out from its own numbers, then judge "
            "the answer, and any working the message shows, on its merits: an answer right for "
            "the question as written is right, whatever the card was keyed to, and a wrong key "
            "is said plainly, with the right value. Open with your verdict in a sentence or "
            'two, the way a tutor does ("Correct! 🎉", or "Not quite" and what to fix), naming '
            "an option by its words. No Given, Required or worked layout and no answer card. "
            "Then go on as the conversation does."
        )
    return (
        "Grade this message's answer to the practice card in your last reply as the app "
        f"checked it:\n{listed}\n"
        'Open with that verdict in a sentence or two, the way a tutor does ("Correct! 🎉", or '
        '"Not quite" and the one fix), naming the option by its words. An answer that is none '
        "of the options is right only when it means the same as the right one, rounded or "
        "reworded. No Given, Required or worked layout and no answer card. Then go on as the "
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
