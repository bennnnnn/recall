"""What a finalize pass declares about itself (ST-06): its kind, and the passes it must
follow or precede. Every pass in ``finalize_passes.FINALIZE_PASSES`` declares them, and
``test_finalize_passes`` holds the order to them."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, get_args

from app.services.solving import SubjectName

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

# "text": the pass only returns the reply (SymPy pool work included). "effect": it writes
# anything outside the text it returns: ctx/outcome fields, the committed text, usage
# counters, the status callback, Redis or the database, or a model call.
PassKind = Literal["text", "effect"]
TEXT: PassKind = "text"
EFFECT: PassKind = "effect"
# In ``before``: ahead of every other pass.
EVERY_OTHER = frozenset({"*"})


@dataclass(frozen=True)
class OnError:
    """What an exception in one pass does to the reply (see ``finalize_passes``)."""

    # The step a failure is logged as; None falls back to the last committed text.
    log_as: str | None = None
    # Makes the failed pass's input into the next pass's; None hands it on as it was.
    rewrite: Callable[[FinalizeState], str] | None = None


FALL_BACK = OnError()


def fences_pass(subject: str) -> str:
    """The name of a subject's fence-check pass ("physics_fences")."""
    return f"{subject}_fences"


# The passes that land a subject's answer card under the reply's Answer heading: each
# subject's fence check, and the working check.
CARD_PASSES = frozenset({*(fences_pass(name) for name in get_args(SubjectName)), "working_check"})
# The passes that read the model's fences as it wrote them.
FENCE_READERS = (CARD_PASSES - {"working_check"}) | {"formula_charts", "chemistry_enrich"}
# The server's own pictures and chips: added after the model's media is neutralized.
SERVER_MEDIA = frozenset({"answer_photo", "reply_picture", "search_sources"})

# After the user's Stop the reply is what they saw: only the passes that remove
# or neutralize model text (forged checks, untrusted media, scaffolding) or lay it
# out run. A pass that adds server text (a verified card, a note, source chips, a
# 3D model, a clock) would grow a stopped answer, and a new pass is left out
# until it is listed here.
STOPPED_REPLY_PASSES = frozenset(
    {
        "control_tokens",
        "control_chars",
        "prepare_model_reply",
        "answer_labels",
        "untrusted_media",
        # A stopped reply's marks ([Zuni Café](check)) never save raw.
        "reply_links",
        "meta_notes",
        "prompt_leaks",
        "self_attribution",
        "option_letters",
        "emoji_use",
        "answer_photo",
        "server_answer_cards",
        "text_plots",
        "solve_markers",
        "instant_usage",
        "close_fences",
        "clarify_card",
        "recipient_placeholders",
        # A stopped reply saves no stray Chinese: saved, it would keep every later leak.
        "stray_scripts",
        "prose",
        "chart_and_mermaid",
        "proper_case",
        "request_sections",
        "presentation",
        # A stopped reply left empty by a pass that took its picture out says so.
        "owed_picture",
    }
)
