"""Sentences in a reply that say a reminder or to-do change was made: chat makes none.

Chat only reads to-dos (owner, 2026-11-27), so "Done! I've set a reminder for 9 AM" or
"I'll remind you Friday about the meeting" is false. ``without_false_claims`` drops those
sentences and keeps the rest of the reply; the caller adds the To-do line and button.

A false claim is one sentence, in prose outside a fence, that says the change is made or will
be, in the first person ("I've set", "I'll remind you", "I've marked …") or as the thing's
own change ("Your cleats reminder is now set for Saturday", "the to-do has been moved"; live
chat, 2026-12-09, beside a to-do left as it was), and names a reminder, an alarm or a to-do
in that same sentence. "Your cleats reminder is set for Friday at 7 PM" reads the list. "I've added the gym days to your plan",
"Done! Here's the updated list", "I've added a reminder banner" and "Reminders help you
stay on track" are not: they change
nothing chat could have saved, or claim nothing at all. A question claims nothing.
"""

from __future__ import annotations

import re

from app.services.text.md_fence_scan import line_fences
from app.services.text.text_normalize import straighten_apostrophes

# First person, done or about to be: "I've set", "I have added", "I'll remind", "I'm setting".
_DOES_IT = re.compile(
    r"\b(?:i|we)(?:'ve|'ll|'m|'re|\s+have|\s+will|\s+am|\s+are)?\s+"
    r"(?:(?:just|now|also|already|gone\s+ahead\s+and|go\s+ahead\s+and|went\s+ahead\s+and)\s+)?"
    r"(?:set|setting|added|add|adding|saved|save|saving|scheduled|schedule|scheduling|created"
    r"|create|creating|updated|update|deleted|delete|removed|remove|marked|mark|moved|move"
    r"|put|remind|reminding|booked|logged|noted)\b",
    re.IGNORECASE,
)
# Changed, said of the to-do itself, its subject: "your cleats reminder is now set for",
# "the lab report to-do has been moved". "Is set for" alone reads what the list holds;
# "now" or "been" says it changed. "A reminder that standup has been moved", "the default
# alarm sound has been changed" and "the Reminders app has been updated" change no to-do
# (review of #2966).
_WAS_CHANGED = re.compile(
    r"\b(?:your|the|my)\s++(?:[\w'-]+\s+){0,3}?(?:reminders?|alarms?|to-?dos?)"
    r"(?:\s+(?:for|to|about)\s+[^.!?,]{1,40}?)?"
    r"(?:(?:\s+(?:is|are)|'s|'re)\s+now\s+(?:set|scheduled|moved|changed|updated|saved|added"
    r"|marked|deleted|removed|rescheduled|pushed|for|on|at)"
    r"|(?:\s+(?:has|have)|'s|'ve)\s+been\s+(?:set|scheduled|moved|changed|updated|saved|added"
    r"|marked|deleted|removed|rescheduled|pushed|cancell?ed|created)"
    r"|\s+(?:is|are)\s+(?:moved|rescheduled|pushed)\s+(?:to|back))\b",
    re.IGNORECASE,
)
# The thing changed, named in the same sentence; "a reminder banner" or "a reminder email"
# is a thing the reply wrote, not a to-do.
_NAMES_A_TODO = re.compile(
    r"\b(?:remind\w*|reminders?|alarms?|to-?dos?)\b(?![\s-]+(?:banners?|e-?mails?|messages?"
    r"|texts?|notes?|letters?|cards?|signs?|pop-?ups?|sections?|buttons?|templates?|features?"
    r"|widgets?|components?|functions?|plans?|scripts?|copy|lines?)\b)",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _is_false_claim(sentence: str) -> bool:
    plain = straighten_apostrophes(sentence).replace("*", "").strip()
    if not plain or plain.endswith("?"):
        return False
    if _WAS_CHANGED.search(plain):
        return True
    return bool(_DOES_IT.search(plain) and _NAMES_A_TODO.search(plain))


def without_false_claims(text: str) -> tuple[str, bool]:
    """The reply without its false-claim sentences, and whether any went. Code and every
    other fence are left alone; a list item or quote keeps its marker."""
    dropped = False
    lines: list[str] = []
    for line, fence in zip(text.split("\n"), line_fences(text), strict=True):
        if fence is not None or not line.strip():
            lines.append(line)
            continue
        sentences = _SENTENCE.split(line)
        kept = [part for part in sentences if not _is_false_claim(part)]
        if len(kept) == len(sentences):
            lines.append(line)
            continue
        dropped = True
        joined = " ".join(kept).strip()
        if re.search(r"[^\W_]", joined):
            indent = line[: len(line) - len(line.lstrip())]
            lines.append(indent + joined)
    if not dropped:
        return text, False
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), True
