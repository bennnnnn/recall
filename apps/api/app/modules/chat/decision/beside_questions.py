"""Questions the Decider's layout call asks beside the steps and names questions
(``decider_read.LAYOUT_QUESTIONS``): each rides that call, so it costs no call and no wait
of its own, and each is measured on its corpus with the call's other questions."""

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
# Measured on ``todos_need_corpus.json`` (``tests/behavior/todos_need_eval.py``).
TODOS_QUESTION: Mapping[str, dict[str, Any]] = MappingProxyType(
    {
        "todos": {
            "type": "noul",
            "instructions": (
                "Apart from chatter, does the user's last message only ask what their own "
                "saved to-do list or reminders in this app hold, in any words or language: "
                "what is on it, what is due, whether they have any or it is empty? Not a "
                "request to add, set, change or remove one, a question about tasks or dates "
                "the user told in the chat, a list or plan to write, advice on what to do, a "
                "to-do app, anyone else's schedule, or a message that also asks something "
                "else."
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
