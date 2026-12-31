"""Questions the Decider asks beside the turn's read. The to-dos and place questions ride the
layout call with the steps and names questions (``layout_questions.LAYOUT_QUESTIONS``), so they
cost no call and no wait of their own, each measured on its corpus with the call's other
questions; the play question has a call of its own."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

# Whether the message only asks what the user's own saved to-dos hold, which the server then
# answers from the rows (``chat.finalize.finalize_todos``). A word rule read only the openings
# it listed: "whats on my to do list rn", "do i have anything on my to do list" and "ok cool.
# totally different, whats on my to do list this week" went to the model, which said it could
# not see the list or made an item up from the chat (500-turn chat test, 2026-12-03). Asked in
# the layout questions' call, as the names question is, so it costs no call and no wait.
# Measured on ``todos_need_corpus.json`` (``tests/behavior/todos_need_eval.py``). "wait when
# is my bio test again? and my away game", both in memory, was read as a to-do question (odds
# 0.97) and answered "Your to-do list is empty." (live chat, 2026-12-08): one event of the
# user's own is what they told, not the list.
TODOS_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "todos": {
            "type": "noul",
            "instructions": (
                "Apart from chatter, does the user's last message only ask what their own "
                "saved to-do list or reminders in this app hold, in any words or language: "
                "what is on it, what is due, whether they have any or it is empty? A "
                "question about one event of the user's own life, when or whether it is "
                "(when is my bio test again, what day is my game, is my dentist thing this "
                "week), asks what they told you, not the list, unless it names the list, a "
                "reminder or a task. Not a request to add, set, change or remove one, a list "
                "or plan to write, advice on what to do, a to-do app, anyone else's "
                "schedule, or a message that also asks something else."
            ),
        }
    }
)

# Whether the message, or the chat before it, names the place it asks about, so a nearby ask
# with no location to search from needs none (``instant_by_read``). A word rule read a place
# only by its capital letter: "Best nursing schools in ohio?", the app's own follow-up chip,
# and "a cheap oil change near east point" got "I don't have your location yet" (500-turn
# chat test, 2026-12-03). Asked in the layout questions' call, as the names question is, so
# it costs no call and no wait. Measured on ``place_named_corpus.json``
# (``tests/behavior/place_named_eval.py``).
PLACE_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "place": {
            "type": "noul",
            "instructions": (
                "Does the user's last message name the place its answer is about, in any "
                "spelling or case (a city, state, country, neighbourhood, street, postcode or "
                "venue), or point back with there or that place to one the conversation named? "
                "Near me, nearby, here, around me, close by, my area and where am I mean where "
                "the user is now: not a named place, whatever places the conversation "
                "mentioned."
            ),
        }
    }
)

# Whether the message is play or conversation to answer in kind, not a request: banter, a dare,
# a jab at the assistant, an emoji, flirting, slang, venting. Read as an everyday question, the
# owner's banter chat (2026-12-05) got his words defined ("Pussy can mean a cat"), "did you
# mean" about a typo the chat made clear, a safety check after "Slap.." and a lecture after "I
# want to bust nuts though"; such a turn now gets the slim conversation prompt
# (``chat.play_turn``). Asked in a call of its own beside the turn's, as the work question is:
# measured alongside the response choice on ``play_need_corpus.json``
# (``tests/behavior/play_need_eval.py``). The owner (2026-12-05): a playful question about the
# assistant ("So who is your husband?", odds 0.5 before) and a bare first word ("Come", 0.5)
# play along, so both are named; a school subject alone ("Physics"), a request cut off and an
# earnest "am I talking to a person?" are named as not play. The play-need evaluation measures the entire
# request because the Decider weighs its questions together.
PLAY_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "play": {
            "type": "noul",
            "instructions": (
                "Is the user's last message conversation to answer in kind rather than a "
                "request: banter, a joke, a dare or a move in a game or running bit, teasing or "
                "an insult aimed at the assistant, flirting or a playful question to the "
                "assistant about itself (its love life, looks or feelings), an emoji or a "
                "reaction, small talk or a bare word that opens a chat with nothing to ask "
                "(come, yo), slang (sexual slang too), or venting about their day or love "
                "life? Not a question or request for information, advice, a plan, writing, a "
                "translation or a recommendation (what should I text her, how do I last "
                "longer), a school subject named alone or a request cut off, an earnest "
                "question whether a person or an AI is answering, a school problem, or a "
                "message about real danger, an injury, abuse or wanting to die."
            ),
        },
        # Conversation format and the response wanted can differ. A person can
        # be joking while hurt, or ask a practical question about setting a limit.
        "social": {
            "type": "choice",
            "instructions": (
                "What does the user need now in light of the exchange? Humor may soften "
                "discomfort. Honor a change of direction over any earlier invitation."
            ),
            "criteria": {
                "boundary": "setting, declining or checking consent for intimacy, pressure "
                "from a partner, uncertainty about willingness, how to phrase a refusal "
                "or how to respond to being turned down",
                "repair": "a possible sting, discomfort or withdrawal from the assistant's "
                "own teasing or flirting, even a brief reaction",
                "support": "reports a personal setback, an unsuccessful outcome, rejection, "
                "being left out, loss or vulnerability, even with no emotion stated or "
                "laughter. Also wanting to be heard or given space.",
                "other": "everything else, including celebration, relief, genuine banter, "
                "ordinary sarcasm, writing tasks, facts and moving on to a new topic",
            },
        },
        # A personal question can accompany any mood. Reading it as a mood
        # made a disclosure and the reciprocal question compete for one answer.
        "checkin": {
            "type": "choice",
            "instructions": (
                "Is the user asking about the assistant itself in real life, even "
                "implicitly or as one part of their message? Use the conversation."
            ),
            "criteria": {
                "courtesy": "returning a social question or casually asking how the "
                "assistant is doing or how its time went",
                "experience": "asking what actually happened to the assistant, its own "
                "feelings, memories or life, including a follow-up seeking real details",
                "other": "neither, or pretend play, a joke, a request to draft or "
                "translate, a question about the user, or asking about capabilities",
            },
        },
        # A disclosure can be funny or painful. What to do with the information
        # is independent of tone and whether the answer needs a layout.
        "response": {
            "type": "choice",
            "instructions": (
                "What response is invited by the user's last message in this exchange? A "
                "change of mind takes effect now. A request for help, suggestions or a "
                "question to ask them takes priority over an earlier wish just to be heard."
            ),
            "criteria": {
                "listen": (
                    "sharing a personal experience, feeling or news without asking for help, "
                    "venting or asking for company, quiet, no questions or no advice. Not "
                    "asking to play or make something."
                ),
                "update": (
                    "providing a detail, decision, change or correction for an ongoing plan "
                    "or story. No request to summarize, rewrite or do a task."
                ),
                "recall": (
                    "asking for facts from the conversation, who said or did what, what is "
                    "known or still unknown, including a recap. Not a new task or request to "
                    "see saved memory."
                ),
                "other": (
                    "everything else, including banter, jokes, games, practical help, "
                    "questions seeking advice, an invitation to ask questions, requests to "
                    "write, instructions, schoolwork or danger."
                ),
            },
        },
    }
)
