"""The Decider's questions about a reply's layout, asked together in one call beside the
turn's read (``decider_read.decide_turn``): one procedure, names to look up, a piece of
writing to copy; and with them the to-dos and place questions (``beside_questions``). In a lesson the writing question goes alone.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from app.modules.chat.decision.beside_questions import PLACE_QUESTION, TODOS_QUESTION

# Whether the answer is one procedure the user carries out in order, which the phone draws as
# a ```steps card of boxes joined by arrows (``chat.steps_turn``), asked in a call of its own
# beside the turn's, as the work question is. A word rule gave every "how to …" the card:
# "How to look handsome" got six independent tips in it, the reply opening "It's a how-to"
# (the owner, 2026-11-27). Tips, ways and advice take the scan layout's bullets.
# Measured on ``steps_need_corpus.json`` (``tests/behavior/steps_need_eval.py``). Its examples
# are tuning turns only: the held-out groups (proc, tips, pick) were once its examples, so the
# held-out score measured recall of the prompt's own words (review of #2610).
STEPS_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "steps": {
            "type": "noul",
            "instructions": (
                "Is the answer to the user's last message one procedure the user will carry "
                "out, its steps done in a fixed order, each after the one before: a task "
                "(make a cup of tea, change a car's oil, unclog a sink, install or set up "
                "something, open a bank account, do CPR, wrap a gift) or a tool's method to "
                "follow (a pivot table in Excel), or does the message ask for steps? Not a method "
                "learned for a school subject (maths, science, writing: long division), "
                "tips, habits or several independent ways to reach a goal (stay motivated, "
                "reduce stress, eat healthier, improve my memory, be a better listener), advice, "
                "a choice or decision to weigh, how something works, a plan over weeks, a list, "
                "a fact, a problem to work out, writing, or chat."
            ),
        }
    }
)


# Whether the answer recommends named real things the user would look up, each of whose names
# the reply then writes as a link the server places (``chat.names_turn``). "We need a link to
# any name that needs a user to check" (the owner, 2026-11-27): told in the rules alone, the
# reply's model linked the restaurants of 12 of 18 recommending replies and none of a museum
# list's. Asked in the steps question's call, which a turn whose layout its words left open
# already waits for (``LAYOUT_QUESTIONS``), so it costs no call and no wait of its own.
# Measured on ``names_need_corpus.json`` (``tests/behavior/names_need_eval.py``).
NAMES_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "names": {
            "type": "noul",
            "instructions": (
                "Will a good answer to the user's last message recommend or point to specific "
                "named real things the user would then look up: places to go (restaurants, "
                "cafes, hotels, shops, museums, sights, trails), products to buy, books, films "
                "or shows, apps or websites, courses, events, or services? Not a history, how "
                "something works or is made, a definition, a fact or date, a story or poem, "
                "maths, code, writing, small talk, the user's own news, or tips and advice "
                "that name nothing to look up."
            ),
        }
    }
)

# Whether the message asks for a piece of writing the user will use as it is, which comes whole
# in one copy card (``chat.writing_turn``). "Write me a thesis" got loose text: a list of
# nouns (essay, email, letter) picked the card, and it had no thesis, report, speech, summary
# or book review, nor most of other languages' words for them (the owner, 2026-12-24).
# Measured on ``writing_need_corpus.json`` (``tests/behavior/writing_need_eval.py``).
WRITING_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "writes": {
            "type": "noul",
            "instructions": (
                "Does the user's last message ask for a finished piece of text they will copy "
                "and use as it is: an essay, a paragraph for homework, a letter, a text or "
                "email to someone, a caption, a story, their own text rewritten, corrected or "
                "made shorter, or their own sentences translated? Yes too when they accept an "
                "offer to write one or ask to change one just written. Not a question about "
                "writing or how to write, ideas or tips, an explanation for them to "
                "understand, a summary of something they pasted, how to say a word or phrase "
                "in another language, feedback on their text, a list, a table, a plan, code, "
                "maths, a fact or chat."
            ),
        }
    }
)

# The layout questions, and the to-dos and place questions, asked together in one call
# beside the turn's read.
LAYOUT_QUESTIONS: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        **STEPS_QUESTION,
        **NAMES_QUESTION,
        **TODOS_QUESTION,
        **PLACE_QUESTION,
        **WRITING_QUESTION,
    }
)
