"""Email and copy-paste deliverable hints.

The 590-turn live test (2026-12-03): a text to a strict coach added "I'll be back at practice
Saturday" and kept "See you Saturday" after "i work saturdays tho" (maya#102, #103); an essay
draft added "the baby survived" and a course the student never named, then said "roughly 470
words" for 405 (aisha#19, #20); a best man's speech and a note to forward came as loose text or
a `>` quote (daniel#110, #157).
"""

import re

from app.modules.turn_reading.format import is_comparison_question
from app.modules.turn_reading.routing import is_lightweight_chat_turn
from app.modules.turn_reading.writing import is_format_switch
from app.modules.turn_reading.writing_kind import (
    is_writing_deliverable_request,
    writing_request_kind,
)
from app.modules.turn_reading.writing_purpose import is_underspecified_writing_request
from app.services.text.text_normalize import collapse_ws

# Relative / subordinating leads that are not a complete question.
_FRAGMENT_LEAD = re.compile(
    r"^(?:whoever|whatever|whichever|however|because|although|though|"
    r"whereas|unless|until)\b",
    re.IGNORECASE,
)
WRITING_LINE_HINT = (
    "Complete their sentence fragment or make the writing edit asked for: you are "
    "finishing the line, not answering as an assistant. "
    "Do not say you are an AI, that you do not make decisions, or ask what they "
    "meant. Lead with the completed sentence, then at most 3 short bullets "
    "(what's wrong, why, one alternative). Do not invent a topic essay, table, "
    "or bit about the words."
)

# Anything the user asks to have written for them to use is a card (the owner, 2026-11-09:
# "a thesis comes in a draft card, and so does anything the user would copy (messages, posts,
# emails, essays, cover letters, bios…), never loose text"). One rule, said the same way in
# each drafting hint that reaches a turn, so no two disagree.
DRAFT_CARD_RULE = (
    "put the finished piece whole in one card: ```email for an email, ```message for a text "
    "or message, ```copy for anything else (a speech, an essay, a letter); text about "
    "writing, an explanation or code never goes in one."
)

# "I've already tried restarting the router", "I have kept all receipts": 8 of 12 drafts said
# such a thing of a user who had said only what was wrong (2026-12-28).
ONLY_WHAT_THEY_SAID = (
    "An email or message sent in their name (not an essay, a cover letter or a speech) is built "
    "from two things only: what they told you (or memory "
    "holds), and what they want done. 'my washing machine leaks' makes the whole email: \"My "
    "washing machine is leaking. Could you send someone to repair it, or tell me what to do "
    'next? My order number is [order number]." It has no sentence about what they already '
    "tried, checked, reported, used, kept or attached, how often it happens, how it affects "
    "them or when they are free: they never said so, and they would be sending something "
    "untrue. Two to four sentences is right for that; [brackets] only for one or two details "
    "the other person can't act without."
)

_CARD_OPENS = (
    "Write the finished text now, complete and ready to use as it is, and "
    f"{DRAFT_CARD_RULE} A paper, report or paragraph for school counts, and so does the "
    "answer to a homework question asked for in a paragraph or a page. Write it whole, never "
    "refuse it or offer an outline instead. "
)
_CARD_IS_PLAIN = (
    "The card shows plain text: no #, * or other Markdown in it, a section title being a line "
    "of its own. "
)
_CARD_KEEPS_MARKS = "Keep the Markdown marks their own text has, and add none. "
_CARD_HOLDS = (
    "A translation's card holds only the translation, and corrected or rewritten text comes "
    "back whole. A change to a text you wrote gives the whole new text in the same kind of "
    "card. "
)
_CARD_ALONE = (
    "Outside the card, at most one short line before it and one after it (a blank to fill in "
    "or an offer to fill it, or what you corrected): never the text again. "
)
_CARD_BESIDE_MORE = (
    "Only the piece of writing goes in the card, never repeated outside it: answer everything "
    "else in the message outside the card, in full and laid out as usual. "
)
_CARD_CLOSES = (
    "One version unless they ask for more, each then in a card of its own. A subject is all it "
    "takes ('a thesis on climate change', 'my paper on World War 2'): choose the angle, level "
    "and length yourself and write it, asking nothing first. Only with no subject in the "
    "message or the conversation (just 'write me an essay'), ask for it in one short question "
    "and write nothing yet."
)


def writing_card_note(*, own_marks: bool = False, several: bool = False) -> str:
    """Beside a message the turn's read calls a request for writing (``chat.writing_turn``).
    ``own_marks``: the text they gave is written in Markdown; ``several``: the message asks for more
    than the piece."""
    return (
        _CARD_OPENS
        + (_CARD_KEEPS_MARKS if own_marks else _CARD_IS_PLAIN)
        + _CARD_HOLDS
        + (_CARD_BESIDE_MORE if several else _CARD_ALONE)
        + f"{_CARD_CLOSES} {ONLY_WHAT_THEY_SAID}"
    )


NON_DRAFT_TURN_HINT = (
    "Unless they ask you to write, draft, compose, send, email, message, text, reply to or "
    "rewrite something, reply conversationally in normal Markdown with no email, message, SMS, "
    "social-post or copy fence: a personal update, goal, employer or company mention, or "
    "career change is context to respond to, not a request to draft outreach. When they do "
    f"ask, {DRAFT_CARD_RULE}"
)

EMAIL_DRAFT_HINT = (
    "Email and message drafting (purpose is already in the ask):\n"
    "When the user wants an email, text, or message written and they said what it "
    "is about — including 'write an email saying I will be late' / 'email my boss "
    "about PTO':\n"
    "1. Put a complete, send-ready draft inside ```email (or ```message for SMS) "
    "now. Match the requested tone; otherwise infer a natural tone from the relationship "
    "and purpose. Do not interview for tone. Include Subject: when you can infer one. "
    "Use To: only when the address was explicitly supplied or is in memory/profile — "
    "never invent addresses.\n"
    "2. Resolve relationships from memory (my wife, my husband, mom, boss, etc.) to real "
    "names and emails when stored. Greet them by name in the body even if To: is omitted. "
    "If the name or address is unknown, omit To: and greet with Hi, — do not invent "
    "bracketed slots for name or email. Use memory for names, relationships, and facts the "
    "message needs, never for the user's tastes or trivia (food, drinks, hobbies) they did "
    "not ask to mention. "
    "A ```message is a text: short, with no "
    "letter-style greeting such as Good afternoon or Dear unless they ask for a formal one.\n"
    "3. Return one draft by default (except as in 4). If the user explicitly asks for "
    "multiple versions, return exactly that many clearly labelled draft fences. Nothing "
    "before the fence explains it. After the "
    "fence, nothing by default: at most ONE short line, only to name something the user must "
    "fill in or an assumption you made. No offer to adjust tone or length.\n"
    "4. A reply answers the message or email the user pasted or quoted. When that message "
    "asks them something (an invitation, a favour, a meeting, a yes/no question) and they did "
    "not say their answer, do not ask them and do not answer for them: give two short drafts, "
    "**Yes:** and **No:**, each a bold label on its own line followed by its own fence.\n"
    "5. Raylem cannot send email or SMS. Never say you sent it, emailed them, or texted "
    "them — only that you drafted it for them to send.\n"
    f"6. {ONLY_WHAT_THEY_SAID}"
)

SOCIAL_DRAFT_HINT = (
    "Social/caption writing:\n"
    "If the user supplied a topic, write the finished post now—do not interview for tone. "
    "Use ```twitter for X/Twitter, ```linkedin for LinkedIn, ```facebook for Facebook, "
    "```instagram for Instagram, and ```social for other platforms or generic captions. "
    "Never tag the fence as a programming language. "
    "Put only publish-ready wording inside the fence. "
    "Do not invent engagement statistics, hashtags, or emoji unless requested or natural "
    "for the user's own style. Return one version by default; if they explicitly request "
    "multiple versions, return exactly that many clearly labelled fences."
)

_WRITE_OR_ASK = (
    "First, does their message or the conversation say what it should say: news, a problem, a "
    "request, a subject ('the wifi keeps dropping')? If it does, write it as below. If it does "
    "not (bare 'write me an email' / 'escribeme un correo' / 'message to my friend' / 'write a "
    "LinkedIn post', or only who it is to, their name, how it should sound or when it goes), "
    "there is nothing to write yet: ask exactly ONE short question, what should it say? Do not "
    "ask separately for a name, tone, phone number, or email address, and put no draft yet.\n"
)
EMAIL_ASK_PURPOSE_HINT = f"{_WRITE_OR_ASK}{EMAIL_DRAFT_HINT}"

POST_ASK_PURPOSE_HINT = f"{_WRITE_OR_ASK}{SOCIAL_DRAFT_HINT}"

TRANSLATION_FORMAT_HINT = (
    "Translation:\n"
    "Return the translation directly, preserving meaning, tone, paragraph boundaries, "
    "names, punctuation, and intentional line breaks. Do not add a heading, quotation "
    "marks, explanation, transliteration, or Original/Translation labels unless requested. "
    "Put the translation of their text alone in one card to copy: ```message, ```email or ```social "
    "when it is one they will send or post, ```copy otherwise. How to say one word or phrase is answered in "
    "a line, with no card. If source text or target language is genuinely missing, "
    "ask one short question. A side-by-side table is only for an explicit side-by-side ask."
)

REWRITE_HINT = (
    "Rewriting the user's own text for tone or length:\n"
    "Return the rewritten version, ready to paste, in one fence: ```email for an email, "
    "```message for a text or chat message, otherwise ```copy. Keep their meaning and every "
    "name, date, number, and commitment. No explanation before it and at most one short line "
    "after it. Several versions only when the user asked for them."
)


def draft_followup_hint(fence: str, *, drafted: bool) -> str:
    """The contract for a turn that goes on with a draft asked for a few turns ago.

    ``drafted`` is True when a reply already holds that draft in a fence.
    """
    if drafted:
        return (
            "Change the draft you wrote earlier in this conversation as this message asks. "
            "Apply the requested change (what it says, tone, length, wording, a point added or "
            "removed, the language, or the form, such as a text made into an email) and keep "
            "every name, date, number, and commitment the "
            "user did not change. A fact they correct (a day, a name, what they do) is fixed "
            "everywhere it appears, and no line may contradict it. "
            f"Return the whole revised draft in one ```{fence} fence, not "
            "a list of edits or a diff. No explanation before it and at most one short line "
            "after it. Several versions only when the user asked for them."
        )
    return (
        f"Write the {fence} asked for earlier in this conversation now, with what this "
        "message says it should say or how to change it, to the same recipient: the whole "
        f"send-ready text in one ```{fence} fence. No explanation before it and at most one "
        "short line after it."
    )


_A_TEXT = re.compile(r"\b(?:text|sms)\b", re.IGNORECASE)


def followed_draft_hint(query_text: str | None, fence: str, *, drafted: bool) -> str:
    """``draft_followup_hint``, or both contracts where the words ask for a draft and do not say
    which: "write a nicer email, he is upset" changes the last one, "write an email to my
    landlord, the heater broke" is new. The reply's model tells them apart."""
    revise = draft_followup_hint(fence, drafted=drafted)
    if not query_text or is_format_switch(query_text):
        return revise
    if not is_underspecified_writing_request(query_text):
        return revise
    kind = writing_request_kind(query_text)
    # "write an email instead" after a text; "message" is what people call an email too.
    asked = "email" if kind == "email" else "message" if _A_TEXT.search(query_text) else fence
    if drafted and kind != "social":
        revise = draft_followup_hint(asked, drafted=True)
    # The new one's own rules: a caption asked for after an email is no email.
    social = kind == "social"
    new = POST_ASK_PURPOSE_HINT if social else EMAIL_ASK_PURPOSE_HINT
    return (
        "First, which draft does this message mean? It is the earlier one in this "
        "conversation when the message asks for it again, or for another tone, length or wording, "
        "or adds a point about the same matter. It is a new one when the message names another "
        "recipient or another matter.\n"
        f"The earlier one: {revise}\n"
        f"A new one: nothing from the earlier draft goes in it. {new}"
    )


def writing_format_hint(query_text: str | None) -> str | None:
    """Email / message / social / translation / prose shape. Edit stays compact."""
    if not query_text:
        return None
    kind = writing_request_kind(query_text)
    if kind in {"email", "message"}:
        if is_underspecified_writing_request(query_text):
            return EMAIL_ASK_PURPOSE_HINT
        return EMAIL_DRAFT_HINT
    if kind == "social":
        if is_underspecified_writing_request(query_text):
            return POST_ASK_PURPOSE_HINT
        return SOCIAL_DRAFT_HINT
    if kind == "translation":
        return TRANSLATION_FORMAT_HINT
    if kind == "prose":
        return personal_record_hint(query_text or "") or PROSE_WRITING_HINT
    if kind == "rewrite":
        return REWRITE_HINT
    return None


_PERSONAL_RECORD = re.compile(
    r"\b(?:cover\s+letters?|r[eé]sum[eé]s?|cvs?|biograph(?:y|ies)|bios?)\b",
    re.IGNORECASE,
)

PERSONAL_RECORD_HINT = (
    "Cover letter, résumé, or short biography:\n"
    "Use only facts the user stated in this conversation or that are already in "
    "memory or their profile. Do not invent a name, a city they live in, an "
    "employer, a job title, a skill, a tool, or a year of experience. A city "
    "they asked about is not where they live, and a job they asked you to find "
    "is not a job they have held. When a detail is missing, write the whole piece now "
    "with a short [placeholder] where it goes ([Your name], [Company], [a project you "
    "built]), and after it one line offering to fill them in from what they tell you."
)


def personal_record_hint(text: str) -> str | None:
    """A cover letter or résumé, or None for other prose."""
    if _PERSONAL_RECORD.search(text) is None:
        return None
    return PERSONAL_RECORD_HINT


PROSE_WRITING_HINT = (
    "Requested prose form overrides the general response style:\n"
    "- 'One paragraph' means exactly one uninterrupted paragraph: no heading or bullets.\n"
    "- Essay/article/story/letter means normal paragraphs; use headings only if requested "
    "or if distinct sections are necessary. Do not turn prose into a tips list.\n"
    "- Poem, script, address, and line-by-line text must preserve intended line breaks. "
    "Use Markdown hard breaks (two trailing spaces) or blank lines so mobile rendering "
    "does not join separate lines.\n"
    "- The piece is your own writing: plain lines, never a `>` quote, and never signed "
    "with a name.\n"
    "- Outline markers (numbers, letters, or roman numerals) must match what the user asked for.\n"
    "- A length they ask for (~480 words) is written to.\n"
    f"Then {DRAFT_CARD_RULE}"
)

COPY_DELIVERABLE_HINT = (
    "When the user asks you to write something for them to use (an email, a message, a "
    "post, an essay, a speech, a letter, a bio), put ONLY the finished piece inside one "
    "fenced card: ```email, ```message, ```sms, ```twitter, ```linkedin, ```facebook, "
    "```instagram, or ```copy for the rest. "
    "Use one such fence by default. Use multiple only when the user explicitly requested "
    "multiple alternatives, and return exactly the requested count. "
    "Copy blocks must be ready to paste and send as-is: complete sentences, real names "
    "and subjects from context or memory. Never invent [placeholders] for names, a "
    "greeting or TBD, but preserve placeholders when the user explicitly asks for a reusable "
    "template. A specific the message needs that the user did not give (a date, which "
    "room, an order number) is never made up: name it in brackets, like [order number]. "
    "Sign off with the user's first name from their profile, never [Your Name]; with no "
    "name on file, end on the closing word. Use memory for names and facts the draft "
    "needs, not unrelated likes such as food or drinks. "
    "If they already said what to write, include the fence with a full draft now. "
    "If they only asked to write an email/message with no purpose, ask one question "
    "first — do not invent a generic letter. "
    "For email/message drafts, omit To: and greet Hi, when the name or address is unknown. "
    "Never claim you sent the message — drafts are for the user to send. Asked to send one, "
    "draft it and say in one line that they can copy and send it — never refuse because you "
    "cannot send. "
    "Never use ```copy or ```text for explanations, notes, advice, comparisons, "
    "text about writing, or math/numeric final answers — those belong in "
    "plain markdown with `$...$` "
    "(pipe tables for X vs Y; bullets otherwise). Do not emit ```answer / "
    "```graph / ```geometry. "
    "For emails include To:/Subject: lines when known; omit To if unknown rather than "
    "guessing an address."
)


def is_bare_writing_line(text: str) -> bool:
    """True for a pasted fragment or an explicit proofread ask — not a question."""
    cleaned = collapse_ws(text)
    if not cleaned:
        return False
    # "Is this sentence correct?" is a question syntactically but an explicit
    # writing edit semantically. Detect it before excluding ordinary questions.
    if writing_request_kind(cleaned) == "edit":
        return True
    if "?" in cleaned:
        return False
    if is_lightweight_chat_turn(cleaned):
        return False
    if is_comparison_question(cleaned) or is_writing_deliverable_request(cleaned):
        return False
    words = cleaned.split()
    if len(words) < 3 or len(words) > 16:
        return False
    return bool(_FRAGMENT_LEAD.match(cleaned))
