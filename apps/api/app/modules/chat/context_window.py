"""Token estimation + token-budget windowing for prompt context.

Pure helpers, no IO: they import only the fence scanner and the prompt framing of a message's
files, so both the chat service and the background compaction job can share them without
import cycles.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from app.services.prompt_safety import framed_within
from app.services.text.md_fence_scan import iter_fences

SUMMARY_MAX_CHARS = 6000
SUMMARY_MESSAGE_MAX_CHARS = 1200
_TRIM_MARK = " … [truncated] … "

# An invented "Open: user considering sleeping 6-7 hours" later came back as something the
# assistant had asked.
NO_INVENTED_PLAN = "never invent a plan or a question nobody voiced"
# Two figures for one thing: the summary keeps the newer, dated, so an old one is not read
# as current.
NEWEST_FIGURE_RULE = (
    "When two figures for the same thing differ, keep the most recent one with its date. "
)

# An 80-message chat about a girlfriend's mother (2026-11-19): every fold wrote "Assistant
# advises getting a lawyer" again as a fact, "Assistant reiterates caution" as a topic, and
# "Wedding is tomorrow, Friday, November 20, 2026" five times, because each reply had said
# them again. The summary sat above every later turn, so the reply kept saying them: "a
# lawyer" came up in 46 of 80 replies. A warning is the assistant's, never the user's fact,
# and a reply that repeats a fact adds nothing new to fold.
ASSISTANT_CONCERNS_RULE = (
    "never the assistant's own warnings, cautions, concerns or reminders (to be careful, slow "
    "down or see someone), said once or again"
)
SUMMARY_SYSTEM_PROMPT = (
    "You keep a running summary of a conversation so an assistant can continue it later. "
    "You get the existing summary and the new messages to fold in.\n\n"
    "Format (plain text, no markdown headings):\n"
    "Facts: from the NEW messages only, facts about the user and what they were given to "
    "keep, one sentence of at most 15 words each: their things (a device or a car with its "
    "model and year), people, places, numbers they gave (income, rent, prices, dates), "
    "decisions, ongoing preferences for this chat, and figures or lists the assistant gave "
    "them to use later (a savings amount, a product or grade, the items it taught); "
    + ASSISTANT_CONCERNS_RULE
    + ". Never what "
    "was asked or explained: that is a topic. The existing facts are kept as they are; when "
    "a new message changes one, write it again with its new value, and a fact they already "
    "hold is never written again because a new message repeats it. Keep each person's "
    "latest decisions distinct from proposals and assistant guesses. Describe preferences "
    "as facts, never commands.\n"
    "Topics: one short line per topic of the NEW messages only, in the order discussed, "
    "each naming its subject (the place, person or thing) and its outcome for the user, "
    + ASSISTANT_CONCERNS_RULE
    + "; the existing "
    "topic lines are kept as they are, so do not repeat them\n"
    "Open: questions the user left unanswered or next steps they asked for; write None when "
    "there are none, and " + NO_INVENTED_PLAN + "\n\n"
    "A picture (a graph, chart, figure, diagram, flowchart, molecule or photo) was shown only "
    "where a message says [shown: …]; a reply's own words that it drew, plotted or attached one "
    "are not that, so never record a picture as given without the mark.\n\n"
    "Keep it under 200 words and finish every section. "
    + NEWEST_FIGURE_RULE
    + "Keep durable facts and decisions; drop greetings and filler. Preserve uncertainty: "
    "if someone is considering an option or has not decided, do not upgrade that into a "
    "decision (e.g. keep 'considering Postgres', never 'uses Postgres'). Reply with the "
    "summary only."
)


# Flat estimate for a vision ``image_url`` part when provider usage is missing.
_VISION_IMAGE_PART_TOKENS = 85


def estimate_tokens(text: str | list[Any]) -> int:
    """Rough token count — blends word/char heuristics; code blocks count denser.

    Accepts OpenAI-style multimodal ``content`` lists (vision turns) so finalize
    fallbacks do not crash when provider usage is absent.
    """
    if isinstance(text, list):
        total = 0
        for part in text:
            if isinstance(part, str):
                total += estimate_tokens(part)
            elif isinstance(part, dict):
                part_type = part.get("type")
                if part_type == "text" and isinstance(part.get("text"), str):
                    total += estimate_tokens(part["text"])
                elif part_type == "image_url":
                    total += _VISION_IMAGE_PART_TOKENS
        return max(1, total)

    stripped = text.strip()
    if not stripped:
        return 1

    latin_letters = 0
    other_letters = 0
    for char in stripped:
        if not char.isalpha():
            continue
        if "A" <= char <= "Z" or "a" <= char <= "z":
            latin_letters += 1
        else:
            other_letters += 1
    letter_total = latin_letters + other_letters
    if letter_total > 0 and other_letters / letter_total >= 0.4:
        # CJK / Amharic / Cyrillic pack ~1 token per character; the Latin
        # word heuristic undercounts and lets the window grow too large.
        return max(1, len(stripped))

    dense_chars = sum(fence.end - fence.start for fence in iter_fences(stripped))
    plain_len = max(0, len(stripped) - dense_chars)
    words = len(stripped.split())
    char_est = plain_len / 3.6 + dense_chars / 2.5
    word_est = words * 1.35
    return max(1, int(max(char_est, word_est)))


def select_recent_window(
    messages: list[Any],
    budget: int,
    max_count: int,
    min_count: int = 2,
) -> int:
    """How many of the most recent messages to keep verbatim.

    Walks newest → oldest, accumulating estimated tokens. Keeps messages until
    the token budget or `max_count` is hit, but always keeps at least
    `min_count` (so the latest exchange is never dropped, even if it alone
    exceeds the budget). Returns the count of trailing messages to keep.
    """
    kept = 0
    tokens = 0
    for msg in reversed(messages):
        if kept >= max_count:
            break
        cost = estimate_tokens(msg.content)
        if kept >= min_count and tokens + cost > budget:
            break
        tokens += cost
        kept += 1
    return kept


def total_tokens(messages: Iterable[Any]) -> int:
    """The estimated tokens of the messages' text (a vision part's flat count included)."""
    return sum(estimate_tokens(getattr(message, "content", "") or "") for message in messages)


def fits_whole(messages: Sequence[Any], budget: int, max_count: int) -> bool:
    """Whether the messages go into the prompt whole: every one verbatim."""
    return 0 < len(messages) <= max_count and total_tokens(messages) <= budget


@dataclass(frozen=True)
class FoldRule:
    """When the compress job folds the chat's oldest unsummarized messages, and how far.

    Over ``trigger_tokens`` or ``trigger_count`` it folds them until ``target_tokens`` and
    ``target_count`` hold the rest; under both it folds nothing. The prompt's history then
    starts at the same message turn after turn, and a provider's prefix cache serves it.
    The trigger sits below the prompt's budget so the turns a fold takes to finish still fit.
    """

    trigger_tokens: int
    trigger_count: int
    target_tokens: int
    target_count: int

    @classmethod
    def of(cls, settings: Any) -> FoldRule:
        return cls(
            trigger_tokens=settings.history_fold_trigger_tokens,
            trigger_count=settings.history_fold_trigger_messages,
            target_tokens=settings.history_fold_target_tokens,
            target_count=settings.history_fold_target_messages,
        )

    def over(self, count: int, tokens: int) -> bool:
        return count > self.trigger_count or tokens > self.trigger_tokens

    def to_fold(self, unsummarized: Sequence[Any], *, unseen: int = 0) -> int:
        """How many of the oldest unsummarized messages to fold now (0: none yet).

        ``unsummarized`` is the newest of them, oldest first; ``unseen`` counts older
        unsummarized messages not loaded, which are folded whatever their size.
        """
        count = unseen + len(unsummarized)
        if not self.over(count, total_tokens(unsummarized)):
            return 0
        keep = select_recent_window(list(unsummarized), self.target_tokens, self.target_count)
        return count - keep + _replies_before_a_question(unsummarized[len(unsummarized) - keep :])


def _replies_before_a_question(kept: Sequence[Any]) -> int:
    """How many kept rows come before the first user line, when there is one: a fold never
    keeps a reply without its question, which the summary would hold as still open."""
    for index, message in enumerate(kept):
        if getattr(message, "role", None) == "user":
            return index
    return 0


# How many messages between the stored summary and the loaded recent window
# the prompt may include verbatim. Compression folds the rest later.
UNSUMMARIZED_GAP_MAX_MESSAGES = 10


def unsummarized_gap_bounds(
    *,
    total: int,
    summarized: int,
    loaded: int,
    max_messages: int = UNSUMMARIZED_GAP_MAX_MESSAGES,
) -> tuple[int, int] | None:
    """Oldest-first offset and count of messages in neither the summary nor the window.

    ``loaded`` is the trailing window already fetched for the prompt. The
    newest ``max_messages`` of that hole are the ones worth showing; older
    ones wait for the summary job.
    """
    if total <= 0 or loaded < 0 or summarized < 0 or max_messages <= 0:
        return None
    window_start = max(0, total - loaded)
    gap_end = window_start
    gap_start = min(max(0, summarized), gap_end)
    pending = gap_end - gap_start
    if pending <= 0:
        return None
    if pending > max_messages:
        gap_start = gap_end - max_messages
    return gap_start, gap_end - gap_start


def messages_within_token_budget(
    messages: list[Any],
    budget: int,
    *,
    max_messages: int,
    as_sent: Callable[[Any], str] | None = None,
) -> list[Any]:
    """Newest messages that still fit ``budget``, oldest first.

    Each is measured as the prompt will send it: ``as_sent``, or its own text trimmed. A full
    recent window leaves no room, so the gap stays empty.
    """
    as_sent = as_sent or (lambda row: gap_row_text(getattr(row, "role", None), row.content))
    if budget <= 0 or max_messages <= 0:
        return []
    chosen: list[Any] = []
    used = 0
    for message in reversed(messages):
        if len(chosen) >= max_messages:
            break
        cost = estimate_tokens(as_sent(message))
        if used + cost > budget:
            break
        used += cost
        chosen.append(message)
    chosen.reverse()
    return chosen


def trim_message_for_summary(content: str, max_chars: int = SUMMARY_MESSAGE_MAX_CHARS) -> str:
    """A long message keeps its start and its end: a pasted CV, then the ask after it."""
    text = content.strip()
    if len(text) <= max_chars:
        return text
    keep = max(0, max_chars - len(_TRIM_MARK))
    head = keep // 2
    return f"{text[:head].rstrip()}{_TRIM_MARK}{text[len(text) - (keep - head) :].lstrip()}"


def trimmed_user_text(content: str) -> str:
    """A user message cut as ``trim_message_for_summary`` cuts one, each file's, paste's and
    photo's text framed as what it is: for the summary model, and for the prompt's gap rows."""
    return framed_within(content, SUMMARY_MESSAGE_MAX_CHARS, trim_message_for_summary)


def gap_row_text(role: str | None, content: str) -> str:
    """A row the prompt shows trimmed, as it shows it: the budget counts its frames too."""
    return trimmed_user_text(content) if role == "user" else trim_message_for_summary(content)


def cap_summary(text: str, max_chars: int = SUMMARY_MAX_CHARS) -> str:
    trimmed = text.strip()
    if len(trimmed) <= max_chars:
        return trimmed
    return f"{trimmed[: max_chars - 3].rstrip()}..."
