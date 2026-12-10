"""Turn classifiers used to pick prompt hints and context load."""

# "Hi" got "Hello Bini! 👋 How can I help you today? 😊" on Qwen 3.7 and "Hi there! What can
# I help you with today?" on Haiku (2026-12-06): "no closing offer" let the help desk open the
# reply instead, and Haiku kept it on 16 of 40 greetings until the hint quoted the desk lines
# (3 of 50 after). A friend texting back asks what's up, never what it can do for them.
# GREETING_RULE now says the same for every greeting; the light path also takes "thanks",
# "lol", "bye", "ok", which are no greeting, so this hint keeps its own help-desk line.
LIGHTWEIGHT_REPLY_HINT = (
    'Reply in one brief sentence, the way a friend texts back ("Hey! What\'s up?"), never as '
    'a help desk ("How can I help you today?", "What can I help you with?"). Do not dig into '
    "memory, lists or projects unless asked."
)

# A short answer that greets no one ("Got it", "ok", "no" after a reply that asked nothing):
# the friend's "Hey! What's up?" would greet again mid-chat.
LIGHTWEIGHT_ANSWER_HINT = (
    "Reply in one brief sentence. "
    "Do not dig into memory, lists, or projects unless the user asked, and make no "
    "closing offer to help further."
)

PERSONAL_DISCLOSURE_HINT = (
    "Take this message as personal context or a goal, not a task. Your entire reply "
    "must be one or two natural sentences with no heading, list, steps, or action plan. "
    "Acknowledge the update and connect relevant known context only when useful. Do not browse, "
    "draft outreach, recommend next steps, or turn the statement into unsolicited advice. You "
    "may ask one brief follow-up question only if it would genuinely help. When the update "
    "contrasts a current situation with a future goal, explicitly preserve both in the "
    "acknowledgement (currently at X; considering Y) instead of mentioning only the goal."
)


# "One more", "next": a problem for them to solve, with no working and no answer, as a yes to
# the practice offer gets (owner, 2026-12-04). Told "state it, then solve it", "next" after a
# quiz question got a physics problem made up and worked through (QA chat, 2026-12-09).
NEW_PROBLEM_HINT = (
    "Make up ONE new problem of the same kind for them to solve themselves, with a different "
    "scenario and different numbers (harder or easier if they said so): state it with every "
    "value it needs, and give no working and no answer. Do not repeat, restate, or re-answer "
    "the previous problem. Making it outranks any rule against adding examples."
)
# "Another one" after a joke, a riddle or a pick: a new one of the kind, told whole; a
# problem to solve with no answer is a maths, physics or chemistry turn's (review of #2986).
NEW_ONE_HINT = (
    "Give a new one of the same kind as your last reply's (another joke, riddle, idea or "
    "pick), different from every one before it; never the last one again."
)
# "Another example": an example is shown worked.
NEW_EXAMPLE_HINT = (
    "Make up a NEW example "
    "of the same kind, with a different scenario and different numbers (harder or "
    "easier if they said so), state it, then solve it. Do not repeat, restate, or "
    "re-answer the previous problem. Making it outranks any rule against adding "
    "examples."
)

CONFIRM_FOLLOW_THROUGH_HINT = (
    "Carry out your last offer now, starting with it: answer this yes as the go-ahead, "
    "not as a greeting or a one-word ack, and don't say they accepted or agreed."
)
