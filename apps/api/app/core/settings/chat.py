"""What a chat turn's prompt carries: recent window, history compression and RAG, to-dos."""

from pydantic import BaseModel


class ChatContextSettings(BaseModel):
    # Chat-history semantic RAG (pgvector over past turns; top-k at turn start).
    # Never dumps the full transcript — Golden Rule 3. Recent-window ids are
    # excluded so this complements memory + summary, not duplicates them.
    chat_history_rag_enabled: bool = True
    chat_history_rag_chunk_limit: int = 6
    chat_history_rag_min_similarity: float = 0.30
    chat_history_rag_chunk_chars: int = 900
    chat_history_rag_chunk_overlap: int = 120
    chat_history_rag_max_chunks_per_message: int = 6
    # A search ranks the user's newest chunks only (exactly, no vector index); older
    # chunks are deleted as new ones are stored (``chunks_repository.prune_beyond_window``).
    chat_history_rag_search_window: int = 2000
    # The chat's last rows a turn's readers see (the live read, follow-ups, lesson and
    # chart readers, the turn mode). The prompt's own history is the ``history_*`` below.
    recent_message_window: int = 20
    # A message the turn's read calls everyday chat gets the shorter rules message
    # (``chat.ordinary_prompt``): no format contract, draft or clarification packs. Off: every
    # turn sends the full prompt.
    ordinary_prompt_enabled: bool = True
    # How long a reply waits for the worksheet answers it left out, asked for once more
    # (``chat.finalize.missing_answers``).
    missing_answers_timeout_seconds: float = 40.0
    # A live talk turn, said aloud and answered aloud: ``VOICE_TURN_NOTE`` rides in the user's
    # line of each model call (``prompt_inject.with_note_in_user_line``), and a turn the read
    # calls no maths, physics or chemistry answers on Auto's everyday lane with thinking off
    # (owner, 2026-12-17: "use fast model"; a spoken reply waits mostly on the turn's first
    # token), a STEM one on the lane and thinking a typed turn would get
    # (``chat.model_routing.decided.fast_effort``). Never set in the environment:
    # ``chat.transport.spoken_turn.spoken_settings`` turns it on for that turn's copy of the
    # settings.
    spoken_turn: bool = False
    link_preview_cache_ttl: int = 3600
    todo_inject_limit: int = 100
    todo_prompt_limit: int = 48

    # History compression. The prompt carries every message after the summary's edge
    # verbatim, up to ``context_token_budget`` tokens and ``history_max_messages`` rows; the
    # compress job folds the oldest into the summary only once they pass the trigger, and
    # then back to the target. Between folds a turn's prompt starts as the last one did, so
    # a provider's prefix cache serves it: a window that slid by one message every turn
    # changed the prompt right after the rules, and no history was ever a cache hit.
    # ``context_cache_eval sim`` (2026-11-22): the owner's 80-message chat kept 20 rows
    # (1.9k tokens) at 20/16k, 39 rows here; cacheable 48% → 85%, the chat's input cost at
    # a cached price of 25% $0.094 → $0.056. At 6000 a chat building an HTML page kept only
    # its last version (each ~5,900 tokens, 2026-10-29); 32000 keeps about five. Every model
    # alias reads 128k or more. Over the budget (a fold still running, a long paste) the
    # prompt slides: the newest rows the budget keeps and the unsummarized gap before them.
    history_compression_enabled: bool = True
    context_token_budget: int = 32_000
    history_max_messages: int = 80
    history_fold_trigger_tokens: int = 24_000
    history_fold_trigger_messages: int = 64
    history_fold_target_tokens: int = 12_000
    history_fold_target_messages: int = 24
    summary_max_tokens: int = 800

    # "Draw it", "show it": a fast model reads which earlier message "it" is
    # (``chat.decision.referent_read``). Off, or no answer in time, and the turn reads the line
    # as before. Foreground: kept short, no retry.
    referent_read_enabled: bool = True
    referent_read_timeout_seconds: float = 2.0

    # Claim check — on a searched reply, a claim the sources and the user's messages do not
    # support is cut before it saves (``modules/chat/claim_check.py``). Off: replies as written.
    claim_check_enabled: bool = True
    claim_check_timeout_seconds: float = 8.0
    # A short reply is only read for its source chips, and `done` waits on it: past this,
    # every chip stays. Live short checks took at most 2.4 s (2026-11-10).
    claim_check_short_timeout_seconds: float = 2.5

    # Finalize's hold on the event loop (``core/loop_budget.py``): each pass, and each step of
    # one that awaits, runs at most ``finalize_step_seconds`` of CPU before it is stopped and
    # fails as its kind does (a text pass keeps its input, a safety pass strips closed, an
    # effect pass falls back); a reply's passes together about ``finalize_cpu_seconds``, then
    # each a twentieth of a second. A 32k-character reply finalizes in well under one.
    finalize_step_seconds: float = 1.0
    finalize_cpu_seconds: float = 4.0

    # Lesson shape — a lesson reply ends with its title and practice card, and a teach-me
    # outline lists its topics and ends on its question; what the model left out is added
    # before it saves (``modules/chat/lesson/lesson_shape.py``). Off: replies as written.
    lesson_shape_enabled: bool = True
    lesson_shape_timeout_seconds: float = 10.0
