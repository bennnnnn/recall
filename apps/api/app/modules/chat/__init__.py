"""Chat — history over HTTP and the streamed turn (WebSocket and SSE).

``api`` / ``service`` serve ``/chats`` over the rows ``modules/conversation`` keeps.
``transport/ws_api`` (preferred, supports stop) and ``transport/stream_api`` (SSE fallback)
carry a turn: both call ``stream_entry`` with ``turn_deps.default_deps()``, and
``turn_prep`` → ``stream_pipeline`` → ``post_turn`` are the stages behind it (CLAUDE.md,
"The chat loop").

The package stays lazy. Other modules import a few small helpers from here —
reply presentation, stream status, the post-turn jobs — and that must not load the
stream stack, which itself imports those modules. Other modules import only the
names below; what a message says is ``modules/turn_reading``'s (structure ticket ST-04).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.core.lazy_exports import load_export

if TYPE_CHECKING:
    from app.modules.chat.post_turn import (
        finish_turn as finish_turn,
    )
    from app.modules.chat.presentation import (
        present_assistant_markdown as present_assistant_markdown,
    )
    from app.modules.chat.prompt.prompt_leaks import (
        clause_may_leak as clause_may_leak,
    )
    from app.modules.chat.prompt.prompt_leaks import (
        decided_by_what_follows as decided_by_what_follows,
    )
    from app.modules.chat.prompt.prompt_leaks import (
        kept_of_all as kept_of_all,
    )
    from app.modules.chat.prompt.prompt_leaks import (
        kept_so_far as kept_so_far,
    )
    from app.modules.chat.prompt_constants import (
        ASSISTANT_NAME_RULE as ASSISTANT_NAME_RULE,
    )
    from app.modules.chat.titles import (
        needs_generated_title as needs_generated_title,
    )
    from app.modules.chat.transport.spoken_turn import (
        SpokenTurn as SpokenTurn,
    )
    from app.modules.chat.transport.spoken_turn import (
        run_spoken_turn as run_spoken_turn,
    )
    from app.modules.chat.transport.spoken_turn import (
        spoken_turn_error as spoken_turn_error,
    )
    from app.modules.chat.transport.stream_entry import (
        stream_chat_response as stream_chat_response,
    )
    from app.modules.chat.transport.stream_entry import (
        stream_regenerate_response as stream_regenerate_response,
    )
    from app.modules.chat.transport.stream_status import (
        StreamStatusFn as StreamStatusFn,
    )
    from app.modules.chat.transport.stream_status import (
        clip_status_detail as clip_status_detail,
    )
    from app.modules.chat.turn_prep import (
        RegenerateBackup as RegenerateBackup,
    )
    from app.modules.chat.turn_prep import (
        StreamContext as StreamContext,
    )
    from app.modules.chat.turn_prep.intents import (
        cuts_after_picture as cuts_after_picture,
    )

_EXPORTS = {
    "ASSISTANT_NAME_RULE": ("prompt_constants", "ASSISTANT_NAME_RULE"),
    "RegenerateBackup": ("turn_prep", "RegenerateBackup"),
    # Live talk says what the saved reply keeps (``speech.spoken_gate``).
    "clause_may_leak": ("prompt.prompt_leaks", "clause_may_leak"),
    "decided_by_what_follows": ("prompt.prompt_leaks", "decided_by_what_follows"),
    "kept_of_all": ("prompt.prompt_leaks", "kept_of_all"),
    "kept_so_far": ("prompt.prompt_leaks", "kept_so_far"),
    "SpokenTurn": ("transport.spoken_turn", "SpokenTurn"),
    "StreamContext": ("turn_prep", "StreamContext"),
    "StreamStatusFn": ("transport.stream_status", "StreamStatusFn"),
    "clip_status_detail": ("transport.stream_status", "clip_status_detail"),
    "cuts_after_picture": ("turn_prep.intents", "cuts_after_picture"),
    "finish_turn": ("post_turn", "finish_turn"),
    "needs_generated_title": ("titles", "needs_generated_title"),
    "present_assistant_markdown": ("presentation", "present_assistant_markdown"),
    # Live talk's turn: the chat's own, said aloud (``speech.live_turn``).
    "run_spoken_turn": ("transport.spoken_turn", "run_spoken_turn"),
    "spoken_turn_error": ("transport.spoken_turn", "spoken_turn_error"),
    "stream_chat_response": ("transport.stream_entry", "stream_chat_response"),
    "stream_regenerate_response": ("transport.stream_entry", "stream_regenerate_response"),
}
_MODULE_EXPORTS = (
    "compaction",
    # The composer asks the turn's read whether a send asks for a picture (``images.intent``).
    "picture_ask",
    "service",
    "titles",
    "turn_resources",
)

__all__ = [*_EXPORTS, *_MODULE_EXPORTS]


def __getattr__(name: str) -> Any:
    return load_export(__name__, name, _EXPORTS, globals(), modules=_MODULE_EXPORTS)
