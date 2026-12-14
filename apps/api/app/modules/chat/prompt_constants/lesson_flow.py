"""Where a lesson stands: the lesson the last reply taught, or the outline it asked from.

A teach-me reply is either Lesson N (title, sections, a practice quiz) or, for a
whole subject, an outline that ends asking where to start. The next turn goes
on from either one.
"""

from __future__ import annotations

from app.modules.chat.prompt_constants.teaching import _LESSON_OPENING, _LESSON_SHAPE


def lesson_continue_hint(number: int, *, after_gap: bool = False) -> str:
    """The turn after a lesson: grade the practice if answered, then the next lesson.

    ``after_gap``: the lesson was a day or more ago, so the next one opens by
    recalling it (retrieval before new material).
    """
    nxt = number + 1
    recap = (
        f"\nLESSON {number} WAS OVER A DAY AGO. Unless the latest message answers its practice "
        "question, the reply must start, before the new lesson's title, with `**Quick "
        f"recap**`: two short lines on Lesson {number}'s key idea, then one warm-up ```quiz "
        f'on it (label "Warm-up"). Only then `### Lesson {nxt}: ...` (the warm-up is not a '
        f"lesson, so the number is {nxt}) on what Lesson {number}'s preview promised."
        if after_gap
        else ""
    )
    return (
        f"A lesson is in progress. The learner has ALREADY SEEN Lesson {number}, which ended "
        "with a practice ```quiz (they can check it in the app) and a preview of the next "
        f"lesson. Do not repeat Lesson {number}. Read the latest message first:\n"
        '- An answer to the practice question: if right, start with "Correct!", say why '
        f"in one sentence, then teach Lesson {nxt}; never ask whether to go on. If wrong or "
        'partial, start with "Not quite" and say why, with the right answer, in one or two '
        f"sentences, then the same `### Lesson {number}: ...` title and one fresh ```quiz on "
        f"the same idea, teaching nothing again: Lesson {nxt} comes once they get one right.\n"
        f"- 'next', 'ok', 'got it', 'continue' or similar: teach Lesson {nxt}.\n"
        "- A yes or a pick answering another offer the reply ended on (a drawing, a harder "
        "one): do what it offered, not the next lesson.\n"
        "- Confusion ('I don't get it', 'why?', 'another example'): stay on the same idea, "
        f"explain it a different way with a new analogy and example under the same "
        f"`### Lesson {number}: ...` title, and end with a fresh ```quiz.\n"
        "- A question about the lesson: answer it first, then continue.\n"
        "- A question about an idea the practice needs ('what are isotopes?'): teach it in a "
        "few lines, then say the practice above is still theirs to try. Never work the practice "
        "out in the text, and never show its card again.\n"
        "- Accidental or unclear input: do not grade it; give the practice answer in one "
        f"sentence and teach Lesson {nxt}.\n"
        "- A request to skip, stop, change topic, get everything at once, a summary or a "
        "cheat sheet: do that instead of the next lesson.\n"
        f"Lesson {nxt} covers what the preview promised, without a greeting or an outline, "
        "in the same shape (the app's ```quiz, ```array and ```steps cards included), its "
        "practice a new question on what it taught:\n" + _LESSON_SHAPE + recap
    )


# Beside a message after a lesson that the turn's read says neither answers its card nor asks
# to go on: "yes" to "Want me to set a reminder to review this tomorrow?" got Lesson 2 (review,
# 2026-11-14), the system prompt's steps reading every short reply as "next".
LESSON_ASIDE_NOTE = (
    "Take this message as what it is besides the lesson (a yes to another offer your last "
    "reply made, a pick among choices it offered, or a question of its own), not an answer "
    "to the practice card or a request for the next lesson. Do that now, and teach no new "
    "lesson unless it asks for one."
)


# Beside a message the turn's read calls an answer to a lesson's last reply: its card's
# answer, or "ok next" (``decided_turn``), as the first lesson's contract is beside a teach-me.
# With the steps only in the system prompt, "is it 35?" after Lesson 1 came back "Yes! Want to
# try one more, or should we move on to ions?" and the chat left the lesson (the owner's chat,
# 2026-11-14). ``lesson_shape`` holds the next lesson's card to it. A new question after the
# card is no answer: it gets no contract, and is answered as any question is.
LESSON_NEXT_OPENING = "The last reply taught Lesson "


# "Lesson 2: Idioms about money, work and feelings", after a lesson of ten idioms, came back
# as three sections named for the themes ("Money idioms: Meaning: phrases that describe
# spending…") whose examples held no idiom (owner, 2026-11-15): the next lesson keeps the
# words shape, a theme lists its own phrases.
_NEXT_WORDS = (
    "its sections, as the last lesson's: one per word or phrase of the language, its heading "
    "the phrase itself (never a theme or kind such as `Money idioms`: a lesson on a theme "
    "lists that theme's own phrases), a `**Meaning:**` line and an `**Example:**` sentence "
    "that uses it"
)
_NEXT_SECTIONS = (
    "its few sections (for a concept the idea, how it works and one worked example, never a "
    "section per term unless it teaches a language's words)"
)


def lesson_next_contract(number: int, *, words: bool = False) -> str:
    """What the reply holds when the message answers Lesson ``number``'s card or goes on;
    ``words``: the last lesson taught a language's words, and the next one does too."""
    nxt = number + 1
    sections = _NEXT_WORDS if words else _NEXT_SECTIONS
    return (
        f"{LESSON_NEXT_OPENING}{number}, ending on its practice card, which the learner can "
        f"check in the app. Teach Lesson {nxt} now: the title `### Lesson {nxt}: <topic>`, "
        f"{sections}, an unnumbered `### Your "
        "turn` heading holding one new ```quiz card, and one sentence previewing the next "
        "lesson. Open with one or two sentences grading the latest message only when it gives "
        'an answer to the card ("Correct!", or "Not quite" and the fix); a message that '
        "only says to go on ('next', 'ok', 'continue') gets no grade and no word about the "
        "card or about what it said. Never ask whether to go on, and never end on a question."
    )


# Beside a message whose answer to a lesson's card the server graded wrong: "172.16.8.224?",
# graded "Not quite", was followed by Lesson 3 at once (daniel#27), and "b", wrong, by Lesson 4
# (aisha#4; the 500-turn chat, 2026-12-03). A tutor has them try the idea again first.
LESSON_RETRY_OPENING = "The learner's answer to the card of Lesson "


# A tutor's retry is the fix and a fresh try, never the lesson again: told to give "the idea
# again in other words with a fresh tiny example", a wrong pick on a SQL lesson's card came
# back as the whole lesson, its sections and code, under its title (QA chat, 2026-12-13: 7 s,
# about 15,000 tokens). The lesson is just above; the title stays so the chat reads it on.
def _retry(number: int) -> str:
    return (
        f'Open with "Not quite" and, in one or two sentences, why their answer is wrong and '
        f"what the right answer is. After those sentences, the same title `### Lesson {number}: "
        "<its topic>` and, right under it, an unnumbered `### Your turn` heading holding one "
        "new ```quiz card on the same idea with new values. Do not teach the lesson again: "
        "no sections, no example and no code outside the card; it is just above. Teach nothing "
        f"new and preview nothing: Lesson {number + 1} comes once they get one right. Never "
        "ask whether to try again, and never end on a question."
    )


def lesson_retry_contract(number: int) -> str:
    """What the reply holds when the message answers Lesson ``number``'s card wrongly."""
    return f"{LESSON_RETRY_OPENING}{number} is wrong. {_retry(number)}"


def lesson_judge_contract(number: int, *, words: bool = False, unchecked: bool = False) -> str:
    """What the reply holds when the message answers Lesson ``number``'s card with a value
    none of its options is: right when it means the right one, else tried again; ``unchecked``,
    any answer to a card whose key the app has not confirmed, graded by the card's note
    (``card_grading``): the key unless the reply's own working reaches another option, or the
    reply's own working where the app found no option right. Read back
    as the retry is (``lesson_layout``): either way the reply is a titled lesson with a card."""
    nxt = number + 1
    sections = _NEXT_WORDS if words else _NEXT_SECTIONS
    # The card's own note beside this message gives the verdict (``KEY_STANDS``). Told here
    # to judge "whatever the card was keyed to", free-chat on the lesson lane opened "Correct!"
    # on B (18.00) for a card keyed C (9.00), and "Correct! … Wait, I need to correct myself"
    # on 243 for a card keyed 5 (lena#102, #137; STEM round, 2026-12-06).
    judged = (
        f"{LESSON_RETRY_OPENING}{number} is graded as the note on its card says. If the "
        "note grades it right"
        if unchecked
        else f"{LESSON_RETRY_OPENING}{number} is none of its options. If it means the right "
        "one (the same value, rounded or reworded)"
    )
    return (
        f'{judged}, open with "Correct!" and why in one sentence, then teach Lesson {nxt}: '
        f"the title `### Lesson {nxt}: <topic>`, "
        f"{sections}, an unnumbered `### Your turn` heading holding one new ```quiz card, and "
        f"one sentence previewing the next lesson. If "
        f"{'it grades it wrong' if unchecked else 'it does not, it is wrong'}: {_retry(number)}"
    )


OUTLINE_PICK_HINT = (
    "Your previous reply outlined a subject the user wants to learn and asked where to "
    "start. Read the latest message:\n"
    "- A number, a topic, 'start', their level or their goal: teach Lesson 1 on the topic it "
    "picks (the first topic for 'start' or a beginner, the first one they don't know for a "
    "level, the one that leads to their goal) without repeating the outline, in this "
    "shape:\n" + _LESSON_OPENING + _LESSON_SHAPE + "\n"
    "- Anything else (another question, a change of mind): answer that instead."
)


def lesson_turn_hint(
    lesson: int | None, *, outline_pick: bool, after_gap: bool = False
) -> str | None:
    """How this turn goes on: the next lesson, Lesson 1 from the outline, or neither."""
    if lesson:
        return lesson_continue_hint(lesson, after_gap=after_gap)
    return OUTLINE_PICK_HINT if outline_pick else None
