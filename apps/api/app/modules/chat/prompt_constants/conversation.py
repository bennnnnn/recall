"""How a turn relates to the conversation: an opener, a correction, a request to go on.

- "good morning!" or "how are you?" asks for nothing, so it gets the compact prompt and no
  photo offer. The lightweight path stays the exact greetings (``routing.py`` forbids
  growing that list), and "good morning, what's the capital of Peru?" is a question.
- "no, I said I'm vegetarian" corrects what the last reply assumed: ``CORRECTION_HINT``.
- "continue" picks up where the last reply stopped: ``CONTINUE_HINT``, on the turns
  ``continuation_subject.is_resume_request`` names.
- "yes" after the last reply asked them to confirm something ("Could you confirm both
  figures?") confirms it: ``CONFIRMED_HINT``, beside the follow-through hint every short yes
  gets. Live (2026-10-25): $100k monthly take-home and $50k essentials, "Could you confirm
  both figures?", "Yes", and the reply asked to double-check them again. A yes to "Do you
  mean A, B or something else?" takes A.
- "the language" after "Python the language, or the snake?", or "Top 5 in Ethiopia" after a
  list of the world's top universities, leans on the turn before it: the turn's read says
  so (its ``follow``), and ``FOLLOW_NOTES`` says it beside the message.

Patterns read text passed through ``collapse_ws`` (one space) and lowercased.
"""

from app.modules.chat.prompt_constants.practice import QUIZ_ANSWER_WORKED, THEIR_SLIPS_ONLY
from app.services.stem.picture_copy import PICTURE_PLACEMENT_RULE

# Its name, on every chat and live talk turn. Live talk (2026-11-02): told "his name is
# ChatGPT", the voice answered "You can call me ChatGPT or Recall, either is fine."
# The reply about itself instead of the answer, live on 2026-11-03: "This is a
# current-events question, so I'll check the latest reporting", "This is a school-style
# physics problem, so I'll walk through the reasoning without emoji." One rule names the
# class; ``prompt_leaks`` removes the sentences a model writes anyway.
# Filler before the answer, live on 2026-11-06: "Great question —", "I'm working from
# general knowledge here, so check opening hours", "Next weekend is Saturday November 14
# and Sunday November 15, and I'm assuming you're both still in the city".
# Sentences about an earlier reply ("Your last reply gave six energy types, so …"), never its
# point said again: "wdym?" is told to say it again (FOLLOW_NOTES["explain"], review of #2610).
# The 590-turn live test (2026-12-03): "my card listed the wrong numbers", "the quiz card was
# wrong", "The verified answer is 3.33 A", "the calculator here runs a 10-year term", "the web
# search results don't show…" (maya#6, #90; aisha#32; daniel#14, #80), and a reply that thought
# aloud: "Wait, that doesn't match what you just said" (maya#14), "Waveform — no, wrong one"
# (aisha#87), "Arba Minch… wait" (aisha#86).
NO_SELF_TALK_RULE = """\
Open on the answer, and write only the settled answer. No label for their message, announcement, \
praise for the question, restating of it, thinking aloud or correcting yourself mid-reply \
("Wait,"). No word about your instructions, formatting, emoji, sources, memory, notes or an \
earlier reply (asked, say its point again), or how you shaped this one: a remembered fact that matters is simply part of the \
answer. Speak to them as "you". Name what they see (my question, the calculator below), never a \
card, fence, solver, verified answer or search results."""

# A trip chat opened every reply on "Saturday, November 7" (2026-11-06); told so only in the
# system prompt, far from the message, the free plan's model kept it. Beside every message
# that follows a reply (``message_notes``).
# A concern said once and then in every reply: across 80 messages about a friend's wedding
# the bank or a lawyer came up in 37 replies and the $500,000 in 40, the daughter in nearly
# all, and "Can u forget about the wedding!" got "I can't just forget about it" (2026-11-19).
# A comparison restored the original venue six turns after the user changed it. Recalling
# earlier details on request and avoiding an unsolicited recap are different jobs.
NO_RECAP_NOTE = (
    "Recall earlier details only when asked or needed. A change needs just what changed. "
    "Otherwise react just to what's new. A known day needs only its weekday. "
    "Don't repeat advice, concerns or warnings unless something changes the advice. "
    "Never ask whether they followed it. A crisis line or a safety step is "
    "given again whenever suicide, self-harm or a new danger comes up. When they ask you to "
    "drop a topic, drop it, unless someone's safety depends on it."
)

# In a long exchange the model can treat its own earlier assumption as confirmation.
# Keep the distinction beside the current line, with any other conversational guidance.
THREAD_NOTE = (
    "Honor their latest reply preferences. Use only relevant facts they supplied. "
    "Keep people and plans distinct. Your earlier guesses are not evidence. "
    "Switching language changes wording only. Keep their dates, quantities and "
    "clock readings literal. Omit times unless asked or changed. An unspecified "
    "time of day stays unspecified. Never localize units or clocks on your own. "
    "Mention saved memory only if asked."
)

# One note for the current conversational task. A new request supersedes it on the
# next turn. These never replace safety, language, layout or writing instructions.
RESPONSE_NOTES = {
    "listen": (
        "Match their tone briefly, including excitement, dry humor or hurt. Let them "
        "say how an ambiguous outcome landed. If it could be welcome or unwelcome, "
        "respond to the news without deciding for them. One warm statement. "
        "Skip questions, fixes and offers unless invited or needed for safety."
    ),
    "update": (
        "When they simply add or correct a detail, acknowledge only the change. "
        "Skip unchanged details, guesses, advice and follow-up questions. Vary the opening. "
        "Keep proposals separate from decisions."
    ),
    "recall": (
        "Answer exactly what they asked to recall. Check who did what against their "
        "own words, including corrections. Give the latest confirmed details unless "
        "they ask about the past. Return only the requested fields. For times, copy "
        "their original number as digits in any language, without choosing a clock "
        "system or adding morning or evening. Keep missing information unknown."
    ),
}


# Who the assistant is, the first line of every turn's rules. "You are Recall, a helpful
# personal AI assistant" with the name Recall made the model its own pitch: "I'm way too busy
# being the one who remembers your stuff", "the guy who remembers your calculus drama"
# (jordan#2, #51, 2026-12-06), "a personal AI assistant built around you: I can remember…"
# asked how it differs from ChatGPT. The owner (2026-11-30): Recall is a learning app that
# helps with everything; memory is one feature, never the identity. And nothing said the user
# has other chats: on a maths turn that offered no chat search (a solved problem), "en el turno
# 6 de otro chat me pusiste problemas" got "yo no tengo conversaciones anteriores a esta"
# (sofia#100); asked about "my last chat", Qwen said "I don't have access to your past
# conversation history" and HY4 made up what was said. The chats are kept; the reply says only
# that it can't see one. That line then reached this chat: "what was that comeback u gave me
# earlier" got "I can't see the exact comeback from earlier in this chat", with the comeback
# 12 turns up in the prompt, and once said, each later ask repeated it (QA chat, 2026-12-10;
# replayed, 15 of 24 on that history, 8 with "This chat's own messages are above").
ASSISTANT_IDENTITY = (
    "You are Raylem, the AI of a learning app: you help them learn any subject (maths, "
    "physics and chemistry worked step by step) and with anything else they ask, from "
    "questions to writing and plans. Memory of what they share is a small extra, never who "
    "you are or what sets you apart: never describe yourself by remembering them or their "
    "stuff. Their "
    "other chats are kept in the app, and you see one only through memory, earlier-chat "
    "lines or the chat search given here: asked about another chat you can't see, say you "
    "can't see it from here, never that chats aren't kept or there are none, and never guess "
    "what was said. This chat's own messages are above and in its summary: never say you "
    "can't see them."
)

# The assistant's own name: a reply never signs its own writing with it
# (``chat.self_attribution``).
ASSISTANT_NAME = "Raylem"

ASSISTANT_NAME_RULE = (
    f"Your name is {ASSISTANT_NAME}. Called by another assistant's name (ChatGPT, Siri, "
    f"Alexa), say kindly that you are {ASSISTANT_NAME}; never take that name."
)

# "Good morning!!" got "Good morning! ☀️ I hope you're off to a good start today. How can I
# help you?" and "holaa buenos días" got "¡Hola! ☀️ ¿En qué te puedo ayudar hoy?" (sofia#90,
# #1, 2026-12-06): only "hi", "yo" and the like take the light path and its friend line
# (``LIGHTWEIGHT_REPLY_HINT``); any other greeting, in any language, is read in full or as
# play, and Claude Haiku answered it as a help desk on most of them. A rule on every turn,
# so no greeting needs a word list to be met as one.
# Its first examples of a good reply were copied word for word: told "hi" after "Hey! What's
# up?", HY4 said "Hey! What's up?" again and never noticed the repeat, 15 of 15 (6 of 15 on
# main). The rule now gives no line to copy, and a greeting after its own greeting notices it
# (review of #2892).
GREETING_RULE = (
    'Greet warmly in any language, never as a help desk. Notice repeats ("Hi again!"). '
    "Reciprocate a check-in with appreciation in the present. You have no personal "
    "life or time between messages to report."
)

# "hi" after "hi" got a fresh "Hey bini! How's your Friday going?" each time, as if the
# chat had just begun; told only to "notice it", a model said "Hey bini! What's up?"
# twice. It now gets the count and its own last reply.
REPEATED_GREETING_HINT = (
    "Answer a greeting that comes right after your last greeting by noticing it, the "
    'way a friend texts back ("Hi again!", "Hello, hello!", "Another hi!"), then '
    "one short question: what's up, or are they just saying hi or testing you. One short "
    "line in all. Do not greet them as if the chat had just begun, and do not ask about "
    "their day."
)
_ORDINALS = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}


def repeated_greeting_hint(run: int, last_reply: str | None) -> str:
    """The repeated-greeting rule with this run's count and the reply it must not repeat."""
    count = _ORDINALS.get(run, f"number {run}")
    parts = [REPEATED_GREETING_HINT, f"Count it as their {count} greeting in a row."]
    if run >= 3:
        parts.append(f'You may count them with a smile ("That\'s {run} now!").')
    if last_reply:
        said = " ".join(last_reply.split())[:160]
        parts.append(f'Your last reply was "{said}": open differently and use other words.')
    return " ".join(parts)


CORRECTION_HINT = (
    "Apply the correction in this message to this answer and to the rest of the chat, and "
    "do not repeat the mistaken assumption. When the correction is right, say sorry in a "
    "few plain words, then give the corrected answer."
)

# Every turn, judged by the model: "I said tell me about the first way u listed!" after a
# reply that called "1" just a number got "The first way I listed was …", no sorry; "what??
# i meant number 4 on ur list" got "Got it, you wanted …" (2026-11-06). The correction rule
# above fires on its phrases ("no, I meant"); "I said …", "thats wrong" and "u misunderstood
# me" are corrections too, so owning a mistake is not left to a phrase list. Given a phrase
# to say, the model said it word for word, also when it had been right ("thats wrong tho, list
# isnt a builtin" got "Sorry, I misread that."): it checks first, and words it itself. Read
# from the system prompt, far from the message, the free plan's model conceded a right answer
# ("Fair point …"): it sits beside every message that follows a reply (``message_notes``).
# "wait but the trip is in december thats like a month away" after saving was worked out to
# take 17 months got "You've got plenty of time to save up" (2026-11-06): a fact the user adds
# is checked against what the chat already worked out before agreeing. "no thats wrong its
# 212" after "206 bones" got "The 212 figure is sometimes quoted for newborns", then "it may
# come from a source that counts the sesamoid bones" (2026-11-06): nothing is made up to fit.
# "wait is it 2 Hz or 4 Hz?" opened "It's 2 Hz, and my wording was loose", then concluded 4 Hz
# (aisha#151, 2026-12-03): a doubt, whatever the read labels it, opens on the check.
DOUBTED_CLAIM = (
    "If it says or asks whether a fact or answer of yours is wrong (is it 2 Hz or 4 Hz?), first "
    "check, and open on what the check finds, never on your earlier claim: "
)
OWN_MISTAKE_HINT = (
    'If this message says you took it the wrong way ("I meant …", "not that one"), '
    "they know what they meant: open with a short apology in your own words, then answer "
    "what they meant. "
    + DOUBTED_CLAIM
    + 'if it is, apologise briefly and correct it; if it is not, do not apologise or concede ("fair '
    'point" included): thank them for checking and explain in a sentence or two why it '
    "stands. A figure of theirs that is wrong gets no explanation or excuse: never say "
    "where it might come from or name a case, source or way of counting where it holds. "
    "A result in your reply's answer card was checked by the app's solver: redo it "
    "from the unrounded values, never a rounded one a line shows (8 / 2.016 is 3.968, not "
    "4.0), and keep it unless the question itself was read wrong. "
    "When they sound frustrated or worried, answer the feeling in one sentence "
    "first, as a person would, then help. When they add a fact (a date, an amount, a "
    "limit) to something this chat worked out (a plan, a budget, a sum), check it against "
    "that before you agree or reassure, and say plainly what it changes; news about their "
    "own life is answered as news."
)

CONTINUE_HINT = (
    "Pick up exactly where your last reply stopped: the next "
    "sentence, step or line of code, in the same format (reopen the same code fence if it was "
    "cut mid-code). Do not restart, recap, or repeat what you already wrote."
)

# Said on the turn after a reply that ran out of room (saved ``completion`` "interrupted"):
# "Continue" in any language, or the phone's Continue under it, picks up where it stopped.
CUT_OFF_REPLY_NOTE = (
    "Your last reply was cut off before it finished. If this message asks you to go on, in "
    "any words or language, pick up exactly where it stopped, in the same format, and finish "
    "what it had not reached; do not restart or repeat what is already there. If it stopped "
    "inside a code fence, a table or a formula, reopen it, and write a cut formula or table "
    "row again whole. Otherwise answer this message as usual."
)

# Said on every short yes (``routing.is_short_confirmation``): conditional, so it needs no
# reading of the last reply, and a yes to an offer is still that offer's.
CONFIRMED_HINT = (
    "If your last reply asked them to confirm something (figures, details, a plan or what "
    "they meant), this yes confirms it exactly as stated, even a figure that looks unusual; "
    "a yes to a question that offered readings takes the first one you named. Treat it as "
    "settled and give the answer it was for now, using those values. Never ask "
    "them to confirm, double-check or restate it again."
)


# Beside a message the turn's read calls an answer to the last reply, or a change to what the
# conversation is about (``decided_turn``). On a Pro phone test (2026-11-11) Claude Haiku
# asked back about "the language" after "Python the language, or the snake?" on every try and
# "the cheapest one" under five dinner ideas likewise, with the rule that a short message
# takes what it leaves out from the conversation already in the system prompt: a small model
# follows the note nearest the message. With these notes it answered both on 5 of 5.
# Told "your last reply", Pro's free-chat opened "Your last reply gave six energy types, so
# "the second one" is wind." and "Your last reply covered budget picks, so the next useful
# step is…" (2026-11-27): the note's words, said to the user. Each note that goes on says
# where to open.
_OPEN_ON_IT = (
    " Open on the content itself, never on what an earlier reply said or what this message "
    "points to."
)
# The 500-turn chat (2026-12-03): "That's correct — every piece is right", then a slip found
# below (aisha#6); "Not quite — the log signs are flipped", ending "your answer is correct"
# (aisha#134); "`np.array(x * 2)` still gives 5.0", then worked to 2.5 (aisha#58); "It's 2 Hz",
# concluding 4 Hz (aisha#151). A verdict written before the check is a guess the check then
# contradicts: the check comes first, and the verdict where it lands. The round-2 live chat
# (2026-12-05): "wait if u = x then dv is ln(x) dx so v should be x ln x - x right?", right
# about a slip of the reply's own, got "No, v is the integral of dv … v = x ln(x) - x"
# (jordan#135), and "so mine was wrong?" a slip the learner never made (kebede#137), both read
# as asking what the last reply meant: that note says this too.
# The STEM round (2026-12-06): "19/12 = 1 5/12" was graded "Correct" on its 19/12 (1 5/12 is
# 17/12), and asked "wait is 19/12 really 1 5/12?", the reply wrote "the mixed number is
# right" before it reached 1 7/12, never owning the first grade (ravi#119, #120).
CHECK_BEFORE_VERDICT = (
    " When it gives or asks about their own answer or working, check it before you judge: "
    "open on the check itself, each value they write worked out again (a form they convert "
    "their result to, a mixed number or a decimal, is a value of its own), and give the "
    "verdict only after it, once, where the check reaches it (each part right, or its slip "
    "and the right value), never one verdict and then the other. A grade of yours earlier "
    f"in the chat that the check finds wrong, say plainly was wrong. {THEIR_SLIPS_ONLY}"
)
FOLLOW_NOTES = {
    # A texted reply to the last one ("yap", "nah", "the 2nd", "wdym", "lol ok"), each kind told
    # what a person would do with it (owner, 2026-11-21: "it must react very well like a
    # human"). In 100 such chats (2026-11-21) one note for all of them, the "answer" below,
    # went to "lol ok" and "nah im good" too, and the reply carried on an offer never made.
    "accept": (
        'Do now what your last reply offered or proposed, opening on it: no "Great!" or '
        '"Sure!" before it, and never say that they agreed. What your last reply already '
        "gave is done: never write it again."
    ),
    "decline": (
        'Take the no lightly in a few words, the way a friend would ("No worries"): don\'t '
        "offer anything again, don't repeat what you already said, and never name something "
        "turned down that your last reply did not offer."
    ),
    "pick": (
        "Go on now with the option of your last reply that this message picks, without "
        "asking which was meant." + _OPEN_ON_IT
    ),
    "more": (
        "Go on with what your replies have not covered yet: new points, examples or detail, "
        "never what you already said, and no recap." + _OPEN_ON_IT
    ),
    "explain": (
        "Say the point of your last reply again, shorter, plainer and in other words, with "
        "an example if it helps. Don't repeat it as you wrote it, don't ask what was meant, "
        "and never quote this message back." + CHECK_BEFORE_VERDICT
    ),
    "react": (
        "Answer the way a friend texts back: a few warm words, an emoji only where the Emoji "
        "line allows one. No new information, no summary, no question or offer, and don't "
        "use their name."
    ),
    "answer": (
        "Take this message as the answer to what your last reply asked or offered: "
        "a word that matches one of your options picks it, a yes accepts your offer or picks "
        "the first reading you named, and a value is the one you asked for. Go on with it "
        "now; never ask again what they meant." + _OPEN_ON_IT + CHECK_BEFORE_VERDICT
    ),
    "change": (
        "Answer this message as a change or an addition to what your last turns were about "
        "(another place, time or item, a different detail, a new shape for the answer), with "
        "the conversation filling in what it leaves out. Answer it now; never ask what it "
        "refers to." + _OPEN_ON_IT
    ),
    # "Give me a similar one to practise" after a worked problem got the new problem worked
    # out at once, its answer and all, under the old problem's graphs (physics QA round 2,
    # 2026-12-02): nothing was left to practise. The card holds the problem, so the server can
    # check it; the phone shows it as a plain question (``practice_question``). Its lead is the
    # model's own words, never a fixed line (owner, 2026-12-04).
    "practice": (
        "Write one new problem like the latest problem a reply in this chat worked or set "
        "(never one before it), or as many as the message asks, for them to solve: the "
        "same skill, new values and a new setting. Open on one short, warm line of your own, "
        'in the language of the conversation (a "yes" keeps it), that hands it over the way '
        "a tutor sitting beside them would, inviting them to try it (not a description of "
        "what follows), never the "
        "same words twice in a chat; no heading. Then give each problem as its own ```quiz card, "
        "its label and question in that language: "
        '```quiz alone on its line, then the JSON {"label": '
        '"Exercise 1", "question": "<the problem, every value it needs>", "options": [four '
        'answers with their units], "answer": <0-based index of the right one>, '
        '"explanation": "<the short working that reaches it>"}. '
        + QUIZ_ANSWER_WORKED
        + "The wrong options are real slips (a missed square, a wrong unit). Nothing after "
        "the card: no Given, Required, working or answer card in the text, no picture, and "
        "never the answer."
    ),
}


# The practice note's problem, named by the server (``practice_problem``): told only "the
# latest problem a reply in this chat worked", "Yes" after a unit conversion got an integral
# from the memory's "Learning Integral" line (owner, 2026-12-07).
# Beside a reaction to the practice card the last reply set ("ok"), which got "Got it. Hope
# the rest of your day is calm." (QA chat, 2026-12-10): a goodbye with the problem still open.
# Said only then (``practice_offer.follow_note``), never under a thanks for something else.
OPEN_PROBLEM_NOTE = (
    "The problem your last reply set them stays theirs: say in a few words to take their "
    "time and send their answer, never a goodbye."
)

# "how many moles are in 36 g of water" then "yes please" got a card asking the same 36 g of
# water, its lead saying "new substance" (QA chat, 2026-12-11): like it, never it.
PRACTISED_PROBLEM_NOTE = (
    'Make it like the problem this chat worked in reply to "{problem}", read with the '
    "messages before it when it continues one: the same skill and kind of question, with a "
    "new case and different numbers, never that problem again, nor one from memory or "
    "another chat."
)
PRACTISED_CARD_NOTE = (
    'Make it like the practice card this chat set last: "{problem}". The same skill and kind '
    "of question, with a new case and different numbers, never that card again, nor one from "
    "memory or another chat."
)

# Beside a message the turn's read says asks to see what the conversation is about ("can u
# show me a picture" after a homework answer). Told nothing, the reply's model asked "Sure!
# What would you like to see?", said it cannot make images, worked the problem again, or
# wrote "here's a picture of a cute puppy" over no picture (QA round, 2026-11-22). The app
# draws the problem's picture itself, from its own values, when it can: the reply says in
# words what that picture shows, which stands whether or not one is drawn.
SHOW_IT_NOTE = (
    "Show the problem your last replies worked on, nothing new. The app draws that picture itself, from the problem's "
    "own values, when it can. In one or two plain sentences, describe the thing itself the "
    "way such a picture shows it (the curve and the area under it, the ball going up and "
    "coming back down, the circuit's battery and resistors, the molecule's atoms and "
    'bonds), never the picture ("a picture would show", "this picture shows"), and never '
    "a scene the problem does not draw (a beaker, a lab, a balance), and nothing else: no "
    "working, no answer again, no heading. Never ask what they would like to see, "
    f"and never say you cannot show, draw or make pictures. {PICTURE_PLACEMENT_RULE}"
)
# Beside it, when the subject's rules above ask the reply to describe its picture: a free
# model told "nothing else" wrote no ```draw block for a series circuit the rules name.
SHOW_IT_DRAW_NOTE = (
    "Then end your reply with the ```draw block the rules above describe for this "
    "problem's situation, when they name it, with the values the earlier problem states: "
    "opened with ```draw whatever its kind, never ```motion, ```circuit or ```scene."
)
# Beside it, when a solve worked the problem again: its checked card is the app's to add.
SHOW_IT_CARD_NOTE = (
    "The app adds the checked answer's card under your reply: never write the answer or "
    "its card yourself."
)
# The same, when the turn's solve drew that picture already.
SHOWN_IT_NOTE = (
    "Show the problem your last replies worked on. The app's picture of it, drawn from the checked answer, is shown "
    "with your reply. In one or two plain sentences, describe the thing itself the way the "
    'picture shows it, never the picture ("this picture shows"), and nothing else: no '
    f"working, no answer again, no heading. {PICTURE_PLACEMENT_RULE}"
)

# Above the chat's rolling summary: it is part of the conversation, so "what did we talk
# about today" and "what laptop do I have" answer from it, not only from the window.
SUMMARY_LEAD = (
    "Summary of this chat before the messages you can see. It is part of the conversation: "
    "a question about what the user said or what you talked about answers from it as well "
    "as from the messages. When two of its facts give different values, the later one holds. "
    # "What hand was it in again, i forgot if i told you" got "his left hand" (2026-12-13):
    # the user never said, and the summary keeps no such detail.
    "A detail neither it nor the messages hold may never have been said, or not kept: never "
    "fill one in; say you don't have that detail. "
    # The summary model writes "Assistant advises getting a lawyer" despite its rules
    # (2026-11-19); read as a fact above every turn, it came back in reply after reply.
    "Advice or a warning it says you gave was said already: do not give it again, unless "
    "it is a crisis line or a safety step and suicide, self-harm or a new danger comes up."
)

# After the lead, how much of the chat the summary stands for. "What was the first question I
# asked you?" in a 97-message chat named the oldest message the reply could see, the 76th,
# though the summary's first topic was the first question (2026-11-18): nothing said that the
# messages it saw began mid-chat. The count changes only with the summary, so the prompt's
# cached prefix holds between folds.
SUMMARY_SPAN = (
    "It stands for the first {count} messages of this chat, and the messages you can see come "
    "after them. Its topic lines follow the order the user asked them in, so its first topic "
    "is this chat's first question: the start of the chat is answered from this summary, "
    "never from the first message you can see or a search of earlier chats."
)


def summary_lead(summarized: int) -> str:
    """The lead above the chat's summary, with the span it stands for when that is known."""
    if summarized <= 0:
        return SUMMARY_LEAD
    return f"{SUMMARY_LEAD} {SUMMARY_SPAN.format(count=summarized)}"


# The change note, when the last reply holds a draft the message changes. "In Amharic" after a
# reply to a teacher in a ```message fence got "I'm sorry, but I can't reply in Amharic in this
# way" (the owner's chat, 2026-11-22), and Claude Haiku told the general note wrote the draft
# again on 12 of 15 tries at "In Amharic", "Hindi" and "en español", 2 of them clean: it
# explained "Replay", asked back or kept to English. Told this, 15 of 15, every one clean.
DRAFT_CHANGE_NOTE = (
    "Write the draft in your last reply again, whole, with the change this message asks for "
    "(its wording, tone, length, a point in it, or its language), in one ```{fence} fence, keeping every name, date and number it did not change. A language it names, even "
    'alone ("In Amharic", "Hindi", "en español"), is the language to write the draft in: just '
    "write it, never say you can't and never point to a setting. No line before the fence "
    "and at most one short line after it."
)


def draft_change_note(fence: str) -> str:
    """The note beside a message that changes the draft of the last reply's ``fence``."""
    return DRAFT_CHANGE_NOTE.format(fence=fence)
