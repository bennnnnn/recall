"""What the user tells memory to do in a chat line: remember, forget, reset, correct.

"Stop mentioning my job" is a forget: it deletes the fact as "forget my job" does (owner,
2026-12-05). Memory keeps no fact the user asked it to stop using.

Pure text rules, no IO. Markers are scanned as literals, not a regex (CodeQL ReDoS),
and only count at the start of a clause, after nothing but "please", "can you" or
"and": "I always forget my keys" and "do you remember that song?" are talk.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from itertools import islice, pairwise
from typing import Literal

from app.modules.turn_reading.writing_kind import writing_ask_start

MemoryReset = Literal["clear", "off"]
# What the post-turn memory pass does with a chat line: save, delete or update a fact.
MemoryCommand = Literal["keep", "forget", "correct"]

# "Save to memory that I'm allergic to peanuts", "add this to your memory: …".
_SAVE_TO_MEMORY = tuple(
    f"{verb} {what}to {whose}memory"
    for verb in ("save", "add")
    for what in ("", "this ", "that ", "it ")
    for whose in ("", "your ")
)
_MEMORY_COMMAND_MARKERS = (
    "remember this",
    "remember that",
    "remember i'",
    "remember im ",
    "remember i ",
    "remember my ",
    "keep in mind",
    "please remember",
    "don't forget",
    "do not forget",
    "forget that",
    "forget this",
    "forget i ",
    "forget i'",
    "forget my ",
    "forget about",
    "stop remembering",
    "don't remember",
    "do not remember",
    *_SAVE_TO_MEMORY,
)

_FORGET_MARKERS = (
    "forget that",
    "forget this",
    "forget i ",
    "forget i'",
    "forget my ",
    "forget about",
    "stop remembering",
    "don't remember",
    "do not remember",
)

# "Stop mentioning my job": a forget in other words, so its object is the user's own ("my
# …"): "stop mentioning sources in your answers" asks for a style, and forgets nothing
# (review, #2866). These say "from now on" themselves; "never mention the war" is not one.
_STOP_MENTIONING_ONGOING = (
    "stop mentioning",
    "stop bringing up",
    "quit mentioning",
    "quit bringing up",
    "never mention",
    "never bring up",
)
# These need the line to say it lasts: "don't mention my name" is about the draft
# in hand; "don't bring up my divorce again" is about every reply.
_STOP_MENTIONING_IF_LASTING = (
    "stop using my",
    "don't mention",
    "do not mention",
    "dont mention",
    "don't bring up",
    "do not bring up",
    "dont bring up",
)
_STOP_MENTIONING_MARKERS = (*_STOP_MENTIONING_ONGOING, *_STOP_MENTIONING_IF_LASTING)
_STOP_MENTIONING_LASTING = (
    "again",
    "anymore",
    "any more",
    "ever",
    "from now on",
    "going forward",
    "in answers",
    "in your answers",
    "in replies",
    "in your replies",
    "in responses",
    "in chats",
    "when you reply",
    "when you answer",
)
# "Don't mention my age in the email" shapes the draft in hand, not memory.
_DRAFT_WORDS = frozenset(
    {
        "email",
        "letter",
        "message",
        "post",
        "essay",
        "draft",
        "bio",
        "cv",
        "resume",
        "caption",
        "story",
        "speech",
        "text",
        "tweet",
        "note",
        "card",
        "toast",
        "intro",
    }
)

# "Forget everything you know about me" empties memory; "stop remembering things
# about me" turns it off. Both wait for the user to tap a card.
_RESET_CLEAR_MARKERS = (
    "forget everything",
    "forget all",
    "delete everything you know",
    "erase everything you know",
    "wipe everything you know",
    "clear everything you know",
    "delete all my memories",
    "delete my saved memories",
    "clear my saved memories",
    "clear your memory",
    "wipe your memory",
    "erase your memory",
    "delete your memory",
    "reset your memory",
)
# After "forget everything": the user's memory, not this conversation's last answer.
_ABOUT_THE_USER = (
    "about me",
    "you know",
    "you remember",
    "you've saved",
    "you saved",
    "you've learned",
    "you learned",
    "you have on me",
)
_RESET_OFF_MARKERS = (
    "stop remembering things",
    "stop remembering stuff",
    "stop remembering anything",
    "stop remembering me",
    "stop remembering what i",
    "stop saving things about me",
    "stop saving stuff about me",
    "stop saving anything about me",
    "stop learning about me",
    "don't remember anything",
    "do not remember anything",
    "turn memory off",
    "turn off your memory",
)
# Only as the whole ask: "turn off memory leak warnings in Xcode" is not one.
_RESET_OFF_ALONE = ("turn off memory", "disable memory", "disable your memory")
_ALONE_TAIL = frozenset({"", "please", "pls", "now", "for me", "thanks", "thank you"})
_ALONE_STRIP = " .!?,"
_NOT_ALONE_STRIP = re.compile(r"[^ .!?,]")
_ALONE_LONGEST = max(map(len, _ALONE_TAIL))

# "That's wrong, I'm at Stripe now", "I switched from FastAPI to Django": a saved
# fact may have changed. Read anywhere in the line; it only makes the memory pass run.
_CORRECTION_MARKERS = (
    "that's wrong",
    "that is wrong",
    "that's not right",
    "that's not true",
    "that's incorrect",
    "that's outdated",
    "you got that wrong",
    "not anymore",
    "no longer",
    "i switched from",
    "i switched to",
    "i've switched",
    "i moved to",
    "i've moved to",
    "i changed jobs",
    "i changed my",
    "i now work",
    "i now live",
    "i don't work at",
    "i dont work at",
    "i quit my",
    "i left my job",
    "actually i",
    "actually, i",
    "actually my",
)

_REMEMBER_MARKERS = frozenset(
    {
        "remember this",
        "remember that",
        "remember i'",
        "remember im ",
        "remember i ",
        "remember my ",
    }
)
# Words that may come before an instruction in the same clause: "oh and",
# "please", "can you". Anything else makes it a statement or a question about
# remembering: "I always forget my keys", "do you remember that song?".
_CONNECTIVES = frozenset(
    {"and", "but", "also", "so", "now", "ok", "okay", "oh", "hey", "actually", "wait"}
)
_POLITE_LEADS: tuple[tuple[str, ...], ...] = (
    ("please",),
    ("pls",),
    ("can", "you"),
    ("could", "you"),
    ("would", "you"),
    ("will", "you"),
    ("i", "want", "you", "to"),
    ("i", "need", "you", "to"),
    ("i'd", "like", "you", "to"),
    ("make", "sure", "to"),
    ("make", "sure", "you"),
    ("go", "ahead", "and"),
    ("for", "future", "chats"),
    ("for", "future", "reference"),
    ("going", "forward"),
    ("from", "now", "on"),
)
_CLAUSE_BREAKS = ".!?;:,\n\u2014\u2013"
_CLAUSE_BREAK = re.compile(f"[{re.escape(_CLAUSE_BREAKS)}]")
# Every word that may come before an instruction: a clause with any other word is no command.
_LEAD_WORDS = _CONNECTIVES | {word for lead in _POLITE_LEADS for word in lead}
# A word as ``str.split`` cuts one (``\s`` is ``str.isspace``).
_WORD = re.compile(r"\S+")
_PHRASE_END = re.compile(r"[.!?;,\n]")
# Where a sentence ends: a "stop mentioning" cue ("again") counts only in its own.
_SENTENCE_END = re.compile(r"[.!?;\n]")
# "Forget about the previous question" drops a turn, not a saved fact.
_CHAT_PARTS = frozenset(
    {
        "question",
        "questions",
        "request",
        "prompt",
        "problem",
        "answer",
        "reply",
        "message",
        "part",
        "chat",
        "conversation",
        "topic",
    }
)
_CHAT_PART_LEADS = frozenset(
    {
        "the",
        "my",
        "your",
        "that",
        "this",
        "previous",
        "last",
        "earlier",
        "above",
        "first",
        "other",
        "whole",
    }
)


# Words that name taking something away, in any clause: "ok. also forget the thing about my
# niece", "can u get rid of the info about my kid's school". Only a candidate: the turn's
# forget read decides whether the line asks memory to drop something
# (``chat.decision.forget_read``); a line with none of them asks it nothing and waits for
# nothing. A few other languages' forms of "forget" too.
_REMOVAL_WORDS = re.compile(
    r"\b(?:forget|delet\w*|eras\w*|remov\w*|wipe\w*|get rid|unsave|"
    r"stop (?:keeping|saving|remembering)|(?:don'?t|do not) keep|"
    r"olvid\w*|oubli\w*|esquec\w*|vergiss\w*)\b",
    re.IGNORECASE,
)


def names_a_removal(text: str) -> bool:
    """The line names taking something away (forget, delete, erase, get rid of …), or
    asks to stop mentioning something anywhere in it ("stop mentioning", "never bring up";
    not "don't mention", which a draft asks, and the read took for a forget): "damn ok. can
    u stop mentioning my job tho" reached no forget read, so the reply went on naming the
    job (live chat round 2, 2026-12-06). The turn's read decides whether it is a forget."""
    lowered = _fold_quotes(text)
    return bool(_REMOVAL_WORDS.search(lowered)) or _asks_to_stop_anywhere(lowered)


# The ongoing stop-mentioning markers, each a whole phrase: "you never mentioned the
# deadline" says none.
_STOP_ANYWHERE = re.compile(
    r"\b(?:" + "|".join(re.escape(marker) for marker in _STOP_MENTIONING_ONGOING) + r")\b"
)


def stops_mentioning_anywhere(text: str) -> bool:
    """An ongoing "stop mentioning" anywhere in the line and no forget word: "damn ok. can u
    stop mentioning my typos tho" asks what "stop mentioning my typos" asks (review of
    #2876)."""
    lowered = _fold_quotes(text)
    return _asks_to_stop_anywhere(lowered) and not _REMOVAL_WORDS.search(lowered)


def _asks_to_stop_anywhere(lowered: str) -> bool:
    """An ongoing "stop mentioning" anywhere in a line that asks for nothing written: "Draft
    a reply to my landlord. Never mention my kids." shapes the draft (review of #2876)."""
    if _STOP_ANYWHERE.search(lowered) is None:
        return False
    words = {word.strip(".,!?;:\"'()") for word in lowered.split()}
    return (
        not _DRAFT_WORDS.intersection(words)
        and writing_ask_start(" ".join(lowered.split())) is None
    )


def is_explicit_memory_command(text: str) -> bool:
    """True when the user asked memory to remember, forget or reset in this turn."""
    lowered = _fold_quotes(text)
    if not lowered:
        return False
    if any(
        _is_command_at(lowered, marker, index)
        for marker in _MEMORY_COMMAND_MARKERS
        for index in _marker_positions(lowered, marker)
    ):
        return True
    return _asks_to_stop_mentioning(lowered) or memory_reset_request(text) is not None


def asks_to_remember(text: str) -> bool:
    """True when the user asked memory to keep something: not forget or reset."""
    return (
        is_explicit_memory_command(text)
        and not is_explicit_forget_command(text)
        and memory_reset_request(text) is None
    )


def is_explicit_forget_command(text: str) -> bool:
    """True when the user asked to drop a stored fact, not to remember one: "forget that I
    use React", and "stop mentioning my job", which deletes it too."""
    lowered = _fold_quotes(text)
    if not lowered:
        return False
    return _asks_to_stop_mentioning(lowered) or any(
        not _forget_marker_is_negated(lowered, index) and _is_command_at(lowered, marker, index)
        for marker in _FORGET_MARKERS
        for index in _marker_positions(lowered, marker)
    )


def _asks_to_stop_mentioning(lowered: str) -> bool:
    """True for "stop mentioning my job" (``lowered`` by ``_fold_quotes``): a forget of
    something of the user's, said to last."""
    return bool(_stop_mentioning_names(lowered, lowered))


def asks_only_to_stop_mentioning(text: str) -> bool:
    """A "stop mentioning my job" line that says no "forget …" too: when no saved fact is
    what it names, it still asks the replies to leave the thing out, and drops nothing
    the chat said before it (review, #2866)."""
    lowered = _fold_quotes(text)
    return _asks_to_stop_mentioning(lowered) and not _named_after(
        text, _FORGET_MARKERS, forget=True
    )


def _stop_mentioning_names(lowered: str, source: str) -> list[str]:
    """What each accepted "stop mentioning my …" clause names, sliced from ``source``.

    A clause is accepted when its object is the user's own ("my …") and it says it lasts:
    an ongoing marker ("stop mentioning", "never bring up") or a lasting cue in its own
    sentence ("don't mention my name again"; "Don't mention my name. Explain this again?"
    is not). A message that asks for something written ("Draft a reply to my landlord.
    Never mention my kids.") shapes the draft, and forgets nothing."""
    words = {word.strip(".,!?;:\"'()") for word in lowered.split()}
    if _DRAFT_WORDS.intersection(words) or writing_ask_start(" ".join(lowered.split())) is not None:
        return []
    # Where each sentence ends, found once: a 32k line is read in linear time.
    ends = [match.start() for match in _SENTENCE_END.finditer(lowered)]
    lasting: dict[int, bool] = {}
    named: list[str] = []
    for marker in sorted(_STOP_MENTIONING_MARKERS, key=len, reverse=True):
        for index in _marker_positions(lowered, marker):
            if not _is_command_at(lowered, marker, index):
                continue
            start = index + len(marker)
            if marker.endswith(" my"):
                start -= len("my")
            elif _words_from(lowered, start, 1) != ["my"]:
                continue
            if marker not in _STOP_MENTIONING_ONGOING and not _lasts(lowered, ends, index, lasting):
                continue
            cut = _PHRASE_END.search(source, start)
            phrase = source[start : cut.start() if cut else len(source)].strip()
            if phrase and all(phrase not in seen and seen not in phrase for seen in named):
                named.append(phrase)
    return named


def _lasts(lowered: str, ends: list[int], index: int, seen: dict[int, bool]) -> bool:
    """Whether the sentence the marker at ``index`` stands in says it lasts ("again"); each
    sentence is read once (``seen``, by its number)."""
    after = bisect_left(ends, index)
    if after not in seen:
        start = ends[after - 1] + 1 if after else 0
        end = ends[after] if after < len(ends) else len(lowered)
        sentence = lowered[start:end]
        seen[after] = any(_has_phrase(sentence, cue) for cue in _STOP_MENTIONING_LASTING)
    return seen[after]


def forget_requests(text: str) -> list[str]:
    """What each "forget …" instruction names: "forget that I use React" → "I use React",
    "stop mentioning my job" → "my job"."""
    named = _named_after(text, _FORGET_MARKERS, forget=True)
    lowered = _fold_quotes(text)
    source = text if len(text) == len(lowered) else lowered
    named.extend(
        phrase
        for phrase in _stop_mentioning_names(lowered, source)
        if all(phrase not in seen and seen not in phrase for seen in named)
    )
    return named


def remember_requests(text: str) -> list[str]:
    """What each "remember …" instruction names: "remember I'm vegetarian" → "vegetarian"."""
    return _named_after(text, tuple(_REMEMBER_MARKERS), forget=False)


def _named_after(text: str, markers: tuple[str, ...], *, forget: bool) -> list[str]:
    lowered = _fold_quotes(text)
    # Slice the user's own casing ("React" vs "React Native") when lowering kept the length.
    source = text if len(text) == len(lowered) else lowered
    named: list[str] = []
    for marker in sorted(markers, key=len, reverse=True):
        for index in _marker_positions(lowered, marker):
            if forget and _forget_marker_is_negated(lowered, index):
                continue
            if not _is_command_at(lowered, marker, index):
                continue
            # "forget my …" and "forget i'm …" keep who the fact is about.
            start = index + len(marker)
            for lead in ("my ", "i ", "i'"):
                if marker.endswith(f" {lead}") or marker.endswith(f" {lead.strip()}"):
                    start -= len(lead)
                    break
            cut = _PHRASE_END.search(source, start)
            phrase = source[start : cut.start() if cut else len(source)].strip()
            if phrase and all(phrase not in seen and seen not in phrase for seen in named):
                named.append(phrase)
    return named


def memory_reset_request(text: str) -> MemoryReset | None:
    """ "clear" for "forget everything you know about me", "off" for "stop remembering
    things about me", else None. Neither is applied from chat: Settings → Memory does it."""
    lowered = _fold_quotes(text)
    if not lowered:
        return None
    for marker in _RESET_OFF_MARKERS:
        if any(
            _is_command_at(lowered, marker, index) for index in _marker_positions(lowered, marker)
        ):
            return "off"
    for marker in _RESET_OFF_ALONE:
        for index in _marker_positions(lowered, marker):
            if _is_command_at(lowered, marker, index) and _alone_after(
                lowered, index + len(marker)
            ):
                return "off"
    # Where each phrase about the user last stands: one is after a marker when that is later.
    about_user = {cue: _last_phrase(lowered, cue) for cue in _ABOUT_THE_USER}
    for marker in _RESET_CLEAR_MARKERS:
        for index in _marker_positions(lowered, marker):
            if not _is_command_at(lowered, marker, index):
                continue
            rest = index + len(marker)
            if marker.startswith("forget") and not any(
                _phrase_at(lowered, cue, rest) or last > rest for cue, last in about_user.items()
            ):
                continue
            return "clear"
    return None


def _alone_after(lowered: str, start: int) -> bool:
    """``lowered[start:].strip(" .!?,") in _ALONE_TAIL``, read no further than the longest
    tail and the next character: one past that is never a tail."""
    while start < len(lowered) and lowered[start] in _ALONE_STRIP:
        start += 1
    reach = start + _ALONE_LONGEST + 1
    if _NOT_ALONE_STRIP.search(lowered, reach):
        return False
    return lowered[start:reach].rstrip(_ALONE_STRIP) in _ALONE_TAIL


def is_memory_correction(text: str) -> bool:
    """True when the line corrects something the user said before ("not anymore")."""
    lowered = _fold_quotes(text)
    return bool(lowered) and any(_has_phrase(lowered, marker) for marker in _CORRECTION_MARKERS)


def _fold_quotes(text: str | None) -> str:
    lowered = (text or "").lower().replace("\u2019", "'").replace("\u2018", "'")
    # "Remember, I'm allergic to peanuts" and "remember: my wife is Sara" ask what
    # "remember I'm …" asks.
    for mark in ("remember, ", "remember: ", "remember,", "remember:"):
        lowered = lowered.replace(mark, "remember ")
    return lowered


def _has_phrase(lowered: str, phrase: str) -> bool:
    """``phrase`` as whole words: "ever" is not in "everything"."""
    end = len(phrase)
    return any(
        index + end >= len(lowered) or not lowered[index + end].isalnum()
        for index in _marker_positions(lowered, phrase)
    )


def _phrase_at(lowered: str, phrase: str, index: int) -> bool:
    """``phrase`` at ``index``, ending a word."""
    end = index + len(phrase)
    return lowered.startswith(phrase, index) and (end >= len(lowered) or not lowered[end].isalnum())


def _last_phrase(lowered: str, phrase: str) -> int:
    """Where the last of ``phrase`` as whole words (``_has_phrase``) starts, or -1."""
    index = lowered.rfind(phrase)
    while index >= 0:
        if (index == 0 or not lowered[index - 1].isalnum()) and _phrase_at(lowered, phrase, index):
            return index
        index = lowered.rfind(phrase, 0, index + len(phrase) - 1)
    return -1


def _marker_positions(lowered: str, marker: str) -> list[int]:
    positions: list[int] = []
    start = 0
    while (index := lowered.find(marker, start)) >= 0:
        if index == 0 or not lowered[index - 1].isalnum():
            positions.append(index)
        start = index + 1
    return positions


def _is_command_at(lowered: str, marker: str, index: int) -> bool:
    """The marker starts its clause, after nothing but "please", "can you" or "and"."""
    clause = _clause_before(lowered, index)
    if clause is None:
        return False
    at = 0
    led = False
    while at < len(clause):
        if clause[at] in _CONNECTIVES:
            at += 1
            continue
        lead = next(
            (lead for lead in _POLITE_LEADS if tuple(clause[at : at + len(lead)]) == lead), None
        )
        if lead is None:
            break
        at += len(lead)
        led = True
    if at < len(clause):
        return False
    after = _words_from(lowered, index + len(marker), 3)
    if (marker.startswith("forget") or marker in _STOP_MENTIONING_MARKERS) and _names_a_chat_part(
        after
    ):
        return False
    if marker.startswith("forget") and _withdraws_the_ask(lowered, index + len("forget")):
        return False
    # "Remember that song from Titanic?" asks; "can you remember that …?" tells.
    return not (marker in _REMEMBER_MARKERS and not led and lowered.rstrip().endswith("?"))


def _clause_before(lowered: str, index: int) -> list[str] | None:
    """The words of the clause before ``index`` (from the last clause break), or None when
    one of them is no lead word, so the clause holds no command.

    Read back from ``index`` and stopped at the first other word: a long line asked about
    each of its markers read no further than the marker before (CX-2)."""
    start = index
    word_end: int | None = None
    while start > 0 and lowered[start - 1] not in _CLAUSE_BREAKS:
        start -= 1
        if not lowered[start].isspace():
            word_end = start + 1 if word_end is None else word_end
            continue
        if word_end is not None and lowered[start + 1 : word_end] not in _LEAD_WORDS:
            return None
        word_end = None
    if word_end is not None and lowered[start:word_end] not in _LEAD_WORDS:
        return None
    return lowered[start:index].split()


def _words_from(text: str, start: int, count: int) -> list[str]:
    """``text[start:].split()[:count]``, read no further than those words."""
    return [word.group() for word in islice(_WORD.finditer(text, start), count)]


def _names_a_chat_part(words: list[str]) -> bool:
    head = [word.strip(".,!?;:") for word in words[:3]]
    while head and head[0] in _CHAT_PART_LEADS:
        head = head[1:]
    return bool(head) and head[0] in _CHAT_PARTS


# "Never mind, forget I asked", "forget that I asked about the weather": the user drops the
# request in hand, not a saved fact. Asking states nothing to save, so "forget I asked about
# my diet" drops a question. What was said is still a forget ("forget I said I'm
# vegetarian", "forget I said anything"), and so is a bare "forget that" or "forget about
# it": it deletes only a fact the line before asked to remember (``pass_writes``).
_ASK_VERBS = frozenset({"ask", "asked", "asking", "requested", "wondered"})
_ASIDES = frozenset({"ever", "even", "just", "already", "once"})
# An ask that was itself a save: "forget I asked you to remember my wifi password" forgets
# what that ask saved, not the asking.
_SAVE_ASKS = frozenset(
    {"remember", "save", "keep", "store", "note", "memorize", "memorise", "call"}
)


def _withdraws_the_ask(lowered: str, start: int) -> bool:
    """True when what follows "forget" (from ``start``) drops the user's request, not a
    saved fact. Its clause is read to the next clause break."""
    end = _CLAUSE_BREAK.search(lowered, start)
    words = lowered[start : end.start() if end else len(lowered)].split()
    if words[:1] == ["that"]:
        words = words[1:]
    if words[:1] not in (["i"], ["i'd"], ["i've"]):
        return False
    verbs = [word for word in words[1:] if word not in _ASIDES]
    if not verbs or verbs[0] not in _ASK_VERBS:
        return False
    return not any(word == "to" and nxt in _SAVE_ASKS for word, nxt in pairwise(verbs[1:]))


def _forget_marker_is_negated(lowered: str, index: int) -> bool:
    return lowered.endswith(("don't ", "do not ", "dont "), 0, index)
