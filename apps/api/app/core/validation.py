"""Pure input validators shared by Pydantic schemas (no DB/IO/services)."""

from __future__ import annotations

import re
import unicodedata
from itertools import pairwise
from uuid import UUID

# ISO 639-1 codes supported by the mobile app (see apps/mobile/lib/i18n/languages.ts).
LOCALE_NAMES: dict[str, str] = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "pt": "Portuguese",
    "ru": "Russian",
    "tr": "Turkish",
    "am": "Amharic",
    "hi": "Hindi",
}

BORING_CHAT_TITLES = frozenset(
    {
        "new chat",
        "untitled",
        "chat",
        "conversation",
        "new conversation",
        # The slot's own name, not one for it: asked to name "Sí." or "thanks that helped",
        # the title model answered "Title" and "Conversation Title".
        "title",
        "chat title",
        "conversation title",
        "new title",
        "no title",
        "untitled chat",
        "untitled conversation",
        "chat name",
        "conversation name",
    }
)


# Devanagari's dotted letters (क़ ख़ ग़ ज़ ड़ ढ़ फ़ य़ ऩ ऱ ऴ) are typed either as one sign or as
# the letter and its dot (U+093C). NFC joins ऩ ऱ ऴ but keeps U+0958 to U+095F apart, so neither
# NFC nor NFD of the whole text gives one form without touching other scripts' accents.
_DOTTED_LETTER = re.compile("[\u0929\u0931\u0934\u0958-\u095f]")
_DOTTED_SPLIT = {
    chr(cp): unicodedata.normalize("NFD", chr(cp))
    for cp in (0x929, 0x931, 0x934, *range(0x958, 0x960))
}


def unify_devanagari(text: str) -> str:
    """Every dotted Devanagari letter as its letter and dot, the one form the app's Hindi
    word lists are written in (``test_devanagari_sources``): "अंग्रेज़ी" typed with ज़ as one
    sign reads as the listed word. Text without those signs comes back as it is.
    """
    if text.isascii() or not _DOTTED_LETTER.search(text):
        return text
    return _DOTTED_LETTER.sub(lambda m: _DOTTED_SPLIT[m.group()], text)


def normalize_display_name(raw: str | None) -> str | None:
    """Trim, collapse whitespace, and enforce length for user-visible names."""
    if raw is None:
        return None
    name = " ".join(raw.strip().split())
    if not name or len(name) > 80:
        return None
    return proper_name(name)


def proper_name(name: str) -> str:
    """A name typed all in lowercase, with a capital at the start of each part ("bini" is
    Bini, "jean-luc o'neil" is Jean-Luc O'Neil); any capital the user typed keeps the name as
    written ("McDonald", "de Silva", "BINI"), and a script with no case is left alone.

    The name went into every prompt as typed, and replies signed and greeted "bini" (owner,
    2026-11-07, again 2026-11-22). Postgres's ``initcap`` does the same to the rows saved
    before (migration ``0133_proper_case_names``)."""
    if name != name.lower() or name == name.upper():
        return name
    out: list[str] = []
    # A part starts after anything but a letter or a digit; an accent mark belongs to the
    # letter before it ("pe\u0301rez", typed decomposed, is Pérez, never PéRez: review, #2538).
    in_part = False
    for char in name:
        if unicodedata.category(char).startswith("M"):
            out.append(char)
            continue
        upper = char.upper()
        # A letter whose capital is two ("ß" to "SS") keeps as typed: a name never grows
        # past the length it was checked at (review, #2538).
        starts = char.isalpha() and not in_part and len(upper) == 1
        out.append(upper if starts else char)
        in_part = char.isalnum()
    return "".join(out)


_AVATAR_PATH_PREFIX = "/attachments/"
_AVATAR_PATH_SUFFIX = "/file"


def normalize_avatar_url(raw: str | None) -> str | None:
    """Accept only our uploaded-photo path ``/attachments/<uuid>/file``."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    if not text.startswith(_AVATAR_PATH_PREFIX) or not text.endswith(_AVATAR_PATH_SUFFIX):
        raise ValueError("Avatar must be an uploaded photo.")
    inner = text[len(_AVATAR_PATH_PREFIX) : -len(_AVATAR_PATH_SUFFIX)]
    try:
        attachment_id = UUID(inner)
    except ValueError as exc:
        raise ValueError("Avatar must be an uploaded photo.") from exc
    if str(attachment_id) != inner.lower():
        raise ValueError("Avatar must be an uploaded photo.")
    return f"{_AVATAR_PATH_PREFIX}{attachment_id}{_AVATAR_PATH_SUFFIX}"


def normalize_locale_code(locale: str | None) -> str:
    if not locale:
        return "en"
    return locale.split("-")[0].lower()


def supported_locale_code(value: str | None) -> str | None:
    """The app language ``value`` names ("pt" for " pt-BR "), or None when it names none.

    The one rule for a language a client sends: a blank is None, as is a code Recall has
    no strings for. Sign-in drops a None; a profile save refuses one that was not blank.
    """
    if value is None or not value.strip():
        return None
    code = normalize_locale_code(value.strip())
    return code if code in LOCALE_NAMES else None


# Straight + curly quotes models often wrap titles with.
# Trailing sentence punctuation that can sit outside the closing quote, in every script a
# title comes in: Ethiopic (full stop, question mark, commas), CJK full-width, Arabic,
# Devanagari, Greek, Armenian, and an ellipsis. "ዜና።" is the title "ዜና".
_TITLE_TRAIL_PUNCT = (
    ".!?,;:\u2026"
    "\u1361\u1362\u1363\u1364\u1365\u1366\u1367\u1368"
    "\u3001\u3002\uff01\uff0c\uff0e\uff1a\uff1b\uff1f"
    "\u060c\u061b\u061f\u06d4\u0964\u0965\u037e\u0589"
)
# Scripts where two characters make a word ("ዜና" news, "问候" greeting, "인사"): two
# Latin, Cyrillic or Greek letters ("ab", a Russian "yes") do not name a chat.
_SHORT_WORD_SCRIPTS = ("ETHIOPIC", "CJK", "HIRAGANA", "KATAKANA", "HANGUL")
# Same quote families as the phone's title display.
_QUOTE_KIND = {
    ch: i
    for i, group in enumerate(
        ('"\u201c\u201d\u201e\u201f', "'\u2018\u2019\u201a\u201b", "\u00ab\u00bb", "\u2039\u203a")
    )
    for ch in group
}


def _strip_edge_quotes(value: str) -> str:
    """Pair each kind as on the phone, keeping internal quotes and apostrophes."""
    if not value or (value[0] not in _QUOTE_KIND and value[-1] not in _QUOTE_KIND):
        return value
    opened: dict[int, list[int]] = {}
    pairs: dict[int, int] = {}
    last_open = -2
    for at, char in enumerate(value):
        kind = _QUOTE_KIND.get(char)
        if kind is None:
            continue
        left, right = value[at - 1 : at], value[at + 1 : at + 2]
        if char in "'\u2019" and left.isalnum() and right.isalnum():
            continue
        stack = opened.setdefault(kind, [])
        if char in "\u201e\u201a\u00ab\u2039" or (
            char not in "\u201d\u2019\u00bb\u203a"
            and (
                not left.strip()
                or left in "([{"
                or last_open == at - 1
                or (not stack and right.isalnum())
            )
        ):
            stack.append(at)
            last_open = at
        elif stack:
            start = stack.pop()
            pairs[at], pairs[start] = start, at
    last = len(value) - 1
    if pairs.get(0) == last:
        return value[1:last]
    start = 1 if value[0] in _QUOTE_KIND and 0 not in pairs else 0
    end = last if value[-1] in _QUOTE_KIND and last not in pairs else len(value)
    return value[start:end]


# Markdown emphasis the title model occasionally emits ("**Document Summaries**",
# once "**D**ocument** Summaries"). Single `*`/`_` pairs are stripped only at word
# boundaries so "x*2" and snake_case survive; each scan stops at the next marker.
_TITLE_EM_STAR_RE = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+)(?<!\s)\*(?![\w*])")
_TITLE_EM_UNDER_RE = re.compile(r"(?<!\w)_([^_\n]+)_(?!\w)")
_TITLE_UNWRAP_MAX_CHARS = 200  # no title is longer (a rename holds 80): no message is read
# Signs making a spaced title maths ("!" a factorial). A slash is one only beside an
# expression (``_divides``): between bare numbers it is a date's or a season's ("12/25!").
_MATHS_SIGNS = frozenset("=+^*<>\u00d7\u00f7\u2264\u2265\u2260\u2212")


def _strip_bold(title: str) -> str:
    """``**`` and ``__`` markers out in one pass, maths kept. A marker opens after a space
    or a sign and closes at the next of its kind ("**COVID**-19", "**H**2O", "Re:**Budget**");
    a lone one between two words or two spaces is an operator or a name ("x**2", "x ** 2",
    "my__var"), and one touching a word on one side only, or at an edge, goes ("Document**
    Summaries", "** Budget **"). ``__`` around a lowercase identifier is a dunder ("__init__")."""
    drop: list[int] = []
    opened: dict[str, int] = {}
    # Another bold phrase later in the title is not this span's closing marker.
    powers: set[int] = set()
    closing = False
    for match in reversed(list(re.finditer(r"\*\*", title))):
        pos = match.start()
        left, right = title[pos - 1 : pos], title[pos + 2 : pos + 3]
        if not left.strip() or left in ("/", ":", ",", ";", "|", "-", "+", "\u2212"):
            closing = False
        elif not right.strip():
            closing = True
        elif closing:
            # A capital split from the rest of its word ("**D**ocument**")
            # is a stray emphasis marker, not a symbolic exponent.
            split_word = left.isupper() and right.islower() and title[pos + 3 : pos + 4].islower()
            if not split_word and (right.isalnum() or right in {"(", "_", "-", "+", "\u2212"}):
                powers.add(pos)
    at = 0
    while at < len(title) - 1:
        mark = title[at : at + 2]
        if mark not in ("**", "__"):
            at += 1
            continue
        before, after = title[at - 1 : at], title[at + 2 : at + 3]
        word_before, word_after = bool(before.strip()), bool(after.strip())
        start = opened.get(mark)
        if start is not None and (word_before or not after):
            # Keep an exponent operator inside a longer bold span.
            if mark == "**" and at in powers:
                at += 2
                continue
            del opened[mark]
            inner = title[start + 2 : at]
            if not (mark == "__" and inner.isidentifier() and inner.islower()):
                drop += (start, at)
        elif word_after and not (before.isalnum() or before in (")", "]")):
            opened[mark] = at
        elif word_before != word_after or not before or not after:
            drop.append(at)
        at += 2
    pieces, kept_from = [], 0
    for start in sorted([*drop, *opened.values()]):
        pieces.append(title[kept_from:start])
        kept_from = start + 2
    return "".join(pieces) + title[kept_from:]


def _strip_title_emphasis(title: str) -> str:
    prev = None
    while prev != title:
        prev = title
        title = _strip_bold(title)
        title = _TITLE_EM_STAR_RE.sub(r"\1", title)
        title = _TITLE_EM_UNDER_RE.sub(r"\1", title)
    return title


def keeps_factorial(title: str, *, own: bool = False) -> bool:
    """Whether the "!" run ending ``title`` is a factorial ("5!", "n!", "(n + 1)!",
    "Simplify 10!/8!"), not a sentence's mark ("Question 5!", "Plan A!", "Tschüs!"): it
    follows a digit, a bracket or a lone lowercase letter, in a title that reads as maths
    (one token with no word in it, or a maths sign). The user's ``own`` title (a rename) keeps
    its "!": "Evaluate 6/3!" is theirs to mean, where a "?" or "." ends a sentence as it ends
    any title's ("Why?" is stored "Why"). The phone's rule is the same (``title.ts``),
    both held to ``docs/fixtures/title_factorial_cases.json``."""
    body = title.rstrip("!")
    if body == title or not body:
        return False
    if own:
        return True
    last, prev = body[-1], body[-2:-1]
    if not (
        last in "0123456789)]"
        or last in _SUPERSCRIPT_DIGITS
        or (unicodedata.category(last) == "Ll" and not prev.isalnum())
    ):
        return False
    if " " not in body:
        return not any(a.isalpha() and b.isalpha() for a, b in pairwise(body))
    subtraction = re.search(r"(?:^|\s|\(|\[)(?:[0-9]+|[a-z]|\)) - (?:[0-9]+|[a-z]\b|\()", body)
    return (
        subtraction is not None
        or _divides(body)
        or any(c in _MATHS_SIGNS or c in _SUPERSCRIPT_DIGITS for c in body)
    )


_SUPERSCRIPT_DIGITS = frozenset("\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079")
# Spaces a slash may stand between ("10! / 8!"); one list with the phone's (``title.ts``).
_SPACES = frozenset(" \t\u00a0")


def _divides(body: str) -> bool:
    """A slash with a factorial or a bracket beside it, spaced or not ("10!/8!", "10! / 8!",
    "x / (n-1)"), or a lone lowercase letter right beside it ("n/2"), not one between bare
    numbers or words ("12/25", "and/or", "A/B", "w/ friends", "w / friends")."""
    padded = f" {body} "

    def letter_or_mark(char: str) -> bool:
        return char.isalnum() or unicodedata.category(char).startswith("M")

    def lone(at: int) -> bool:
        return (
            unicodedata.category(padded[at]) == "Ll"
            and not letter_or_mark(padded[at - 1])
            and not letter_or_mark(padded[at + 1])
        )

    def near(at: int, step: int) -> str:
        while 0 < at < len(padded) - 1 and padded[at] in _SPACES:
            at += step
        return padded[at]

    return any(
        char == "/"
        and (
            near(at - 1, -1) in "!()[]"
            or near(at + 1, 1) in "!()[]"
            # A lone letter divides with the slash closed on both sides ("n/2", not "w/ x").
            or (padded[at + 1] not in _SPACES and lone(at - 1))
            or (padded[at - 1] not in _SPACES and lone(at + 1))
        )
        for at, char in enumerate(padded)
    )


def _strip_trailing_punct(title: str, *, own: bool = False) -> str:
    """End punctuation off, a factorial's "!" kept; each "!" run is judged once."""
    end = len(title)
    while end and title[end - 1] in _TITLE_TRAIL_PUNCT:
        if title[end - 1] != "!":
            end -= 1
        elif keeps_factorial(title[:end], own=own):
            break
        else:
            end = len(title[:end].rstrip("!"))
    return title[:end]


def unwrap_chat_title(raw: str, *, own: bool = False) -> str:
    """Strip wrapping quotes/punct/emphasis until stable (fixes '"My Trip Plan".'); ``own``:
    the user's title, whose "!" stays (``keeps_factorial``)."""
    title = raw.strip()
    if len(title) > _TITLE_UNWRAP_MAX_CHARS:
        return title
    while True:
        prev = title
        title = _strip_title_emphasis(title)
        title = _strip_edge_quotes(title).strip()
        title = _strip_trailing_punct(title, own=own).strip()
        title = _strip_edge_quotes(title).strip()
        if title == prev:
            return title


def _short_word_title(title: str) -> bool:
    """Two characters of a script that writes a word in two: Amharic, Chinese, Japanese,
    Korean."""
    return len(title) == 2 and all(
        ch.isalpha() and unicodedata.name(ch, "").startswith(_SHORT_WORD_SCRIPTS) for ch in title
    )


def normalize_chat_title(raw: str | None) -> str | None:
    if not raw:
        return None
    title = unwrap_chat_title(raw)
    if not any(ch.isalnum() for ch in title) or title.casefold() in BORING_CHAT_TITLES:
        return None
    # Two capitals ("AI", "IA", "KI", "ИИ"; Greek ones are maths' symbols), "5!", or a power
    # as the drawer prints it ("x²", from "x^2").
    capitals = title.isupper() and "GREEK" not in unicodedata.name(title[0], "")
    power = title[-1] in _SUPERSCRIPT_DIGITS and (title[0].isalpha() or title[0].isdecimal())
    short_topic = len(title) == 2 and (capitals or power or keeps_factorial(title))
    if (len(title) < 3 and not short_topic and not _short_word_title(title)) or len(title) > 80:
        return None
    return title


def normalize_stored_chat_title(raw: str | None) -> str | None:
    """Display a saved title, including short or generic user-chosen labels."""
    title = unwrap_chat_title(raw or "", own=True)
    return title if title and len(title) <= 80 else None


def claim_is_true(value: object) -> bool:
    """True only for an explicit, unambiguous true claim in an identity token.

    Apple sends boolean claims as the strings "true"/"false"; Google sends bools
    (some intermediaries pass the string form). A missing claim or anything else
    (incl. "false", 0, None) is false.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return False
