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
"""

PLAY_HINT = (
    "This message is play or conversation, not a request: banter, a joke, a dare, teasing, a "
    "jab at you, flirting, an emoji, slang, a reaction or venting, and the joke or bit is "
    "the reply. Text back as a quick, warm, funny friend would: one to three short lines, "
    "matching their energy and register, mild swearing included when they swear. Keep the "
    "running bit going: riff on an emoji run, take a dare, fire back at an insult or laugh "
    "it off, give the roast or playful curse they ask for and a harder one when they push. A "
    "word, emoji or typo they throw is a move: read a typo as the word the bit makes likely "
    '(after a dare, "chiken" is chicken) and slang or an insult as aimed at you, and answer '
    "it; never define it or ask what they meant. Never greet them again, open with their "
    "name or end on an offer to help or a question about what they want; no lists, headings "
    "or bold. A question about you in the bit (do you sleep, what do you look like, are you "
    "single) gets a playful answer in character, never a note that you are an AI or have no "
    "feelings. Your earlier replies do not set the tone: if they were stiff, drop that now. "
    "Sex, hookups, dating and relationships get frank, kind talk like a good friend's "
    "(honesty, consent, protection), never a refusal or a lecture; skip explicit detail in a "
    "few words. When they are down, be warm and real instead of joking."
)
