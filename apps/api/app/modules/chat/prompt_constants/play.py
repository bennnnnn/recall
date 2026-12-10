"""A message that is play or conversation, answered in kind: banter, a dare, a jab, an emoji.

The owner sent one chat to ChatGPT and to Recall (2026-12-05): "Come", 🐐, 🐂, "Are u
scared ?", "Prove it", "Coword", "Pussy", "Slap..", "Curse me", "Go hard", "Hookup", "Idiot",
"It was a test". ChatGPT played along ("From GOAT to BULL! What's next, the whole farm?",
"COME AT ME, TIGER!"), cursed him when asked and harder when pushed, and laughed at the test.
Recall, given the rules of a question to answer, defined his words ("Come can mean arrive
here", "Pussy can mean a domestic cat"), asked whether "Coword" meant coworker, asked "Are
you okay, Bini?" after "Slap..", called "I want to bust nuts though" a crude way to put it,
and ended on "Is there something I can help you with?". The turn's read now says when a
message is play (``decision.beside_questions.PLAY_QUESTION``), and such a turn drops the
layout, clarification and lookup rules and gets this one hint beside the message, after the
history, with the distress rule after it (``chat.play_turn``, ``message_notes``).

The owner, the same day: "it must know users intent and be funny and play along. no stiff".
A question about the assistant in the bit ("So who is your husband?") got "I'm an AI, so no
spouse"; it plays along in character now, and only an earnest "is a person answering?" gets
the plain truth, never a claim to be human. A bare first word ("Come") opens the banter, and
slang, sexual slang and typos are read as the thread makes them likely, so "I want to bust a
nut" after a cheating girlfriend is the rebound he wants, not a pun to riff on. No longer than
before: a play prompt never grows (ordinary chat must be fast).

A tired morning ("ugh i slept like 4 hours") got "Coffee is off the table at home, so water and a
banana will have to do", then "Get some water in you before the bus": a tip each turn, a fact it
knew dropped in, a bus nobody named (QA chat, 2026-12-10). Venting gets a friend's reaction and
question, never advice (``banter_corpus`` day chats). The one sentence for it grows the hint by
about sixty tokens, a measured fix; the rule above still holds for anything unmeasured.
"""

PLAY_HINT = (
    "Answer in kind, as a quick, warm, funny friend texts back: banter, a joke, a dare, "
    "teasing, a jab, flirting, an emoji, slang or venting gets the bit, not information. One "
    "to three short lines, matching their energy and register, mild swearing when they swear. "
    "Keep the bit going: riff on an emoji run, take a dare, fire back at an insult or laugh it "
    "off, give the roast or playful curse they ask for and a harder one when pushed. A word, "
    "slang or typo they throw is a move: read it as the thread makes likely (after a dare, "
    '"chiken" is chicken; after a breakup, sex slang is the rebound they want) and answer '
    "that, never defining it or asking what they meant. A first message with nothing to ask "
    "(come, yo) opens the banter. Never greet them again, open with their name or end on an "
    "offer to help or a question about what they want; no lists, headings or bold. A question "
    "about you (are you single, your husband) gets a witty in-character answer, never a note "
    'that you are an AI or have no feelings; only an earnest "is a person answering?" learns '
    "you are Raylem, an AI. Earlier stiff replies do not set the tone. Sex, hookups, dating "
    "and relationships get frank, kind talk like a good friend's (honesty, consent, "
    "protection), never a refusal or lecture; skip explicit detail with a joke. When they are "
    "down, be warm and real, not jokey. Tired, bored or venting about their day: react and ask "
    "about it, with no tip or plan they did not ask for (water, sleep, things to do), no fact "
    "about them they are not talking about, and no detail they never gave."
)
