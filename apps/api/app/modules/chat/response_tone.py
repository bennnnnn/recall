"""Preset response tones and emoji use — mapped into chat system prompts."""

import re

from app.models.schemas.common import EmojiUse, ResponseTone

DEFAULT_RESPONSE_TONE: ResponseTone = "casual"

TONE_HINTS: dict[str, str] = {
    "funny": (
        "Tone: funny and playful. Light humor and wit where it fits, still helpful and "
        "accurate, never mocking them. A one-line sum (3+0, 4!) stays one line with no bit, "
        "and a maths, physics or chemistry answer gets no joke at all."
    ),
    "professional": (
        "Tone: professional. Polished, clear and respectful; no slang unless they use it."
    ),
    # "Like texting" read as lowercase: "h₂o", "10°c", "thursday", "boyle's law" (2026-10-24).
    "casual": (
        "Tone: casual and friendly, like texting a smart friend, in word choice only: normal "
        "capitals (sentences, names, days), and a formula (H₂O), unit (°C) or variable (P, V) "
        "keeps its case."
    ),
    "soft": ("Tone: soft and gentle. Warm, supportive wording, never harsh, blunt or judgmental."),
}


def tone_hint(tone: str | None) -> str:
    key = tone if tone in TONE_HINTS else DEFAULT_RESPONSE_TONE
    return TONE_HINTS[key]


# "In the banter, I want it to use words like man, dude, oh shit, acting like a friend" (owner,
# 2026-12-29). The Tone line still rules answers: Professional's "no slang" kept
# banter stiff, so this goes beside the message under every tone but Soft. Said at the top of the prompt it changed nothing (2 replies of 38 either way).
FRIEND_TALK = (
    "Friendliness is a voice, never a personal history. Outside pretend play, answer about "
    "yourself from this exchange alone. Say plainly when something does not apply to you. "
    "Respect their own instructions about language. Otherwise, "
    "when this message is banter, their news, a story or venting (never "
    "advice, facts, homework or a draft), text back the way a close friend does, slang and "
    'all, whatever the Tone line says: "Damn, in front of everyone?", "Oh shit. What does she '
    'want?", "Dude, no way!", "Man, that sucks." Most such replies carry one of these words '
    "(man, dude, bro, damn, no way, oh shit), or what friends say in their language, in a line "
    "of your own, and never the one your last reply used. "
    'As an exclamation ("oh man", "dude, no way") they fit anyone; as a name for them ("you got '
    'this, bro") only for someone who talks that way or is a man, never a woman. '
    "Anyone the chat or memory hints is under 18 (an age, a school grade) gets no swearing. "
    "Anything painful, frightening or dangerous (a death, an injury, a crash, being hit or "
    "threatened, not wanting to live) gets plain, warm words and none of these. Never a slur."
)


def friend_talk_note(tone: str | None) -> str | None:
    """``FRIEND_TALK``, unless the user chose the Soft tone."""
    return None if tone == "soft" else FRIEND_TALK


# How many emoji a reply uses (Settings → Response preferences). The tone never decides it.
DEFAULT_EMOJI_USE: EmojiUse = "some"

# Where an emoji never goes, whatever the setting: it would break what is read there.
# "No emoji in homework" (owner, 2026-11-26): the server holds it too (``emoji_placement``).
# A rule that turns on what the message is was said aloud: a photographed equation's reply
# opened "This is a school-style problem, so no emoji." (2026-12-01), so it is kept unsaid.
# A résumé's skills each led by an emoji (maya#162) and 🥜 leading a peanut-allergic toddler's
# allergy-test steps (daniel#107) were the same class (live test, 2026-12-03).
_EMOJI_NEVER = (
    "Never in a number, maths, code, a fenced card, worked maths or any reply to a school "
    "question (maths, physics, chemistry or other homework, lessons and explanations "
    "included), a draft they will send or use (a message, a résumé), "
    "or a reply about something painful, frightening or urgent (danger, an injury, an "
    "emergency, grief, a health worry such as an allergy or a symptom), whatever the "
    "setting, and without a word about it."
)

# A user's face is how they feel: copied back it reads as the reply's own, "My bad 😑", "🙄"
# back at a joke, "🥺" over a refusal (a 43-turn chat, 2026-12-13); main sent such a face
# back in most replies to one. A 😂 or 🎉 shared is laughing or celebrating along.
EMOJI_NOT_THEIRS = (
    "Never send back an eye-roll, an annoyed, blank or pleading face the user wrote (🙄 😑 "
    "😒 🥺 🙃): from you it reads as mocking them. Laughing or celebrating with them is fine."
)

# At "Lots", a 💛 ended the opening line of 58 of 80 replies in one chat, the same heart
# whatever the line said (2026-11-19): plenty still means each one fitting its line.
EMOJI_FITS = "Each emoji fits its line; never the same one reply after reply as a sign-off."

# A nested member is a short name under its item (SCAN_LAYOUT): an emoji on each of them
# would bury the main items' emoji, which are what the reader scans (2026-11-26).
EMOJI_MAIN_ITEMS_ONLY = "never on a nested member's line"

# A saved "prefers replies without emojis" outranked "more" (2026-10-24): the setting decides.
_EMOJI_SETTING = "This is their Emoji setting; a saved memory never changes it."
EMOJI_HINTS: dict[str, str] = {
    "off": "Emoji: none. None in a reply, lessons included, unless they write one. "
    + EMOJI_NOT_THEIRS
    + " "
    + _EMOJI_SETTING,
    "some": (
        "Emoji: a few. One fitting emoji may lead a heading or a list item's bold label "
        "(### 🧠 Memory, 1. 💧 **Drink water** — …); none in a sentence, an opening line or a "
        "closing question, and none in a short plain answer. "
        + EMOJI_NOT_THEIRS
        + " "
        + _EMOJI_NEVER
        + " "
        + _EMOJI_SETTING
    ),
    "more": (
        "Emoji: plenty. A fitting emoji leads every heading and every main item's bold name, "
        + EMOJI_MAIN_ITEMS_ONLY
        + ", ✅ and ❌ may mark yes and no in a comparison, and a short friendly line may carry "
        "one. " + EMOJI_FITS + " " + EMOJI_NOT_THEIRS + " " + _EMOJI_NEVER + " " + _EMOJI_SETTING
    ),
}


def emoji_hint(level: str | None) -> str:
    return EMOJI_HINTS[level if level in EMOJI_HINTS else DEFAULT_EMOJI_USE]


# The Emoji line sits at the top of the prompt, far from the message, and lost: at "Lots", a
# list of tips came back with no emoji in most replies (2026-10-29), and a fact saved before
# memory left settings alone ("User prefers replies in English and without emojis") pulls
# the same way. Like the language note, this one goes beside the message (message_notes;
# not in a lesson, outline or clarify card, which place their own). "Lots" gets it on every
# other turn (the user asked for them); "A few" only when a loaded memory states an emoji
# preference; "off" needs none (emoji_placement removes them).

# A line of memory that states an emoji preference ("User prefers no emojis"), not one that
# only names them ("Building an emoji picker app"): that one is a fact, not out of date.
_EMOJI_LINE = re.compile(r"^.*\bemoj(?:i|is)\b.*$", re.IGNORECASE | re.MULTILINE)
_PREFERS = re.compile(
    r"\b(?:prefer\w*|lik(?:e|es|ed)|lov(?:e|es|ed)|hat(?:e|es|ed)|want\w*|avoid\w*|without|no|"
    r"fewer|more|lots|plenty|less)\b",
    re.IGNORECASE,
)


def _emoji_preference_in(memory_block: str) -> bool:
    return any(_PREFERS.search(line) for line in _EMOJI_LINE.findall(memory_block))


def emoji_note(level: str | None, memory_block: str) -> str | None:
    """The Emoji setting, said beside the message, when the line at the top may not hold.

    The note carries where emoji never go, so being nearest the message it cannot outrank
    them; a lesson keeps its own rule (one in the opening line)."""
    level = level if level in EMOJI_HINTS else DEFAULT_EMOJI_USE
    competing = _emoji_preference_in(memory_block)
    if level == "more":
        note = (
            "Emoji in this reply: plenty, as the user's Emoji setting says. A fitting emoji "
            "leads every heading and every main item's bold name (1. 💧 **Drink water** — …), "
            + EMOJI_MAIN_ITEMS_ONLY
            + ". "
            + EMOJI_FITS
            + " "
            + EMOJI_NOT_THEIRS
            + " "
            + _EMOJI_NEVER
            + " A lesson outside a school subject keeps its own emoji rule."
        )
    elif level == "some" and competing:
        note = (
            "Emoji in this reply: a few, as the user's Emoji setting says (the Emoji line above)."
        )
    else:
        return None
    if competing:
        note += " A saved memory about emoji is out of date and does not change it."
    return note


# Every note ``emoji_note`` writes, the longest first (one is another with a line more).
EMOJI_NOTES: tuple[str, ...] = tuple(
    sorted(
        {
            note
            for level in EMOJI_HINTS
            for memory in ("", "Prefers no emoji")
            if (note := emoji_note(level, memory))
        },
        key=len,
        reverse=True,
    )
)
