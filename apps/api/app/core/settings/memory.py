"""Personal memory: extraction cadence, injection limits, semantic recall, caches."""

from pydantic import BaseModel


class MemorySettings(BaseModel):
    semantic_memory_enabled: bool = True
    memory_min_confidence: float = 0.4
    memory_inject_limit: int = 15
    # A store of this many facts or fewer (that fits memory_inject_max_chars) is read whole
    # on every turn that reads memory, so a question needs no word or vector in common with
    # the fact it needs (``selection.select_whole_store``). 0 turns it off.
    memory_whole_store_max_facts: int = 15
    # A turn no word rule reads as personal (not a greeting or homework) still reads memory
    # with no query embed: a small store whole, of a large one the profile page
    # (``prompt_builder._context_plan``, the "ambient" scope). Off: such a turn reads none.
    memory_ambient_read_enabled: bool = True
    memory_active_fact_cap: int = 150
    # Facts about what the user is doing now fade when unsaid for their page's span
    # (``memory.fading.FADE_AFTER_DAYS``; owner, 2026-12-11). Off until saying a fact again
    # keeps it current and a "forget" reaches a faded one (review of #3012): a fact moves
    # its clock only when a write rewrites it, and the model writes nothing for a fact it
    # already holds. Nothing can fade before 60 days, so launch loses nothing.
    memory_fading_enabled: bool = False
    # The most the model may take over one memory edit the user typed (POST
    # /memories/instruct), its fallback included. It held the memory lock for up to two
    # background timeouts (120 s) while the phone gave up at 30 s, said "Can't reach
    # Recall", and a retry met memory_busy (security review, 2026-11-25). The phone waits
    # this, the embeddings' own deadline and room for the writes (features/memory/api.ts
    # INSTRUCT_TIMEOUT_MS), so the whole edit answers inside the phone's wait.
    memory_instruct_model_seconds: int = 45
    # The most a chat line's "forget …" or "stop mentioning …" waits on the memory model
    # before its reply (``memory.chat_command``); past it the user's own words name the
    # facts. The reply waits on it, so it is short.
    memory_chat_command_model_seconds: float = 5.0
    # How long that line waits for the memory write lock while a background pass holds it
    # (the last turn's extraction, a new account's history scan). A pass's model call gives
    # way once the line has waited ``memory_pass_yield_seconds``, and no background writer
    # takes the lock while it waits (``memory.locks``), so only a pass already writing
    # can keep it longer; past this the reply says memory couldn't be changed. A forget
    # that waited 3 s met a 10-20 s pass and left the fact saved (pre-launch test S7).
    memory_chat_command_lock_seconds: float = 15.0
    memory_pass_yield_seconds: float = 3.0
    # The edit's facts are embedded within this or left for a later pass's backfill
    # (``memory_embed_backfill_per_pass``): their text is already saved.
    memory_instruct_embed_seconds: int = 10
    # A new fact this close (cosine) to an active one says the same thing in other words
    # and replaces it. Measured 2026-11-20: true paraphrases scored 0.89-0.91, distinct
    # look-alikes ("plays guitar" / "plays piano", "lives in Paris" / "in Lyon") 0.52-0.86.
    memory_near_duplicate_similarity: float = 0.88
    # Untouched stale vectors embedded per apply pass. Touched rows always
    # embed; leftover NULLs wait for a later pass instead of bursting 150
    # HTTP calls on the first write after migration.
    memory_embed_backfill_per_pass: int = 16
    # Hard cap on formatted memory block chars injected into the system prompt.
    memory_inject_max_chars: int = 1500
    # "What do you know about me" reads every fact, not the 15 a question reads, up to this
    # many characters (about 3k tokens: some 120 facts of the 150 a store may hold).
    memory_self_max_chars: int = 12000
    memory_cache_ttl: int = 300
    memory_query_cache_ttl: int = 120
    # Run memory extraction every N completed assistant turns (always on turn 1,
    # and always on an explicit remember/forget). Default 1 so a fact stated on
    # turn 2 is not dropped if the chat ends there. Ops can raise this to skip
    # intermediate LLM cost; skipped lines still land on the next pass via the
    # extract cursor.
    memory_extract_every_n_turns: int = 1
    # A turn's recalls share one query vector; the next message is rarely the same
    # text, so a long TTL mostly holds dead vectors (8 KB each, packed float32).
    memory_query_embed_cache_ttl: int = 300
    # Chat-path live embed budget, for memory and chat-history recall: a slow
    # embedding provider falls back to the type-priority memory block (and no
    # earlier-chat snippets) instead of holding the first token. The embed runs
    # on and fills the cache for the next turn. Document search waits longer
    # (attachments/rag.py): a question about a file needs its excerpts. Background
    # jobs use background_llm_timeout_seconds.
    memory_query_embed_timeout_seconds: float = 0.75
    # Minimum cosine similarity for a fact to join a question's block (0 = disabled), in a
    # store too large to read whole. Short facts score low with the embedding model: "what
    # job do i do again" is 0.33 from "User works as a nurse", "where do i live again?" 0.34
    # from "User lives in Denver", while an unrelated fact tops out near 0.25
    # (memory_recall_eval --large, 2026-11-22). 0.35 kept the right fact out.
    memory_min_similarity: float = 0.28
