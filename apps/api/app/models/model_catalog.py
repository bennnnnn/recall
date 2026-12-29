"""Catalog of chat models — the single source of truth for routing, pricing,
provider, and availability. Adding a provider/model is one entry here. Removing one adds
its alias to ``model_removal.REMOVED_ALIASES``, no migration: a saved switch of it is
off, a request naming it is Auto, and startup refuses lanes that still name it.

Chat, image and recorded-clip transcription models route through **OpenRouter** using
``OPENROUTER_API_KEY``, and so does Listen in the languages Kokoro reads
(``speech-tts-kokoro-model``) and in the others, and its backup: Gemini TTS, read through
OpenRouter's speech endpoint (``gemini_speech_gateway``). Live dictation and the OpenAI
transcribers use ``OPENAI_API_KEY``.

Prices are USD per 1M tokens (approximate OpenRouter rates — update as needed).
A model is "available" when its configured key is set (or mock mode is on).

Product code uses ``id`` aliases only — never raw provider model strings outside
this file and ``litellm_gateway``.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TypedDict

from app.models.routing_lanes import ROUTING

OPENROUTER_KEY = "openrouter_api_key"
# The router every OpenRouter entry is served through: a host, not the company that made a
# model, so an entry that names only it has no company (``company``).
ROUTER = "openrouter"


def litellm_openrouter_model(openrouter_slug: str) -> str:
    """Map an OpenRouter model id to a LiteLLM model string.

    Always prefixes with ``openrouter/``. Slugs that already start with
    ``openrouter/`` (notably Auto Router ``openrouter/auto``) intentionally
    become ``openrouter/openrouter/...`` — that is LiteLLM's required form,
    not a double-prefix bug.
    """
    return f"openrouter/{openrouter_slug}"


@dataclass(frozen=True)
class ChatModel:
    id: str  # product alias used everywhere in app/business code
    label: str
    provider: str
    model: str  # LiteLLM model string (openrouter/…)
    api_key_field: str  # Settings attribute holding the provider key
    api_base: str | None = None
    input_price_per_m: float | None = None  # USD / 1M input tokens (approx, configurable)
    output_price_per_m: float | None = None
    description: str = ""
    tier: str = "standard"  # fast | standard | smart | max — used by Auto routing
    plan_access: str = "pro"  # free | pro — free-plan users only see free-tier models
    selectable: bool = True  # shown in the model picker
    quota_multiplier: float = 1.0  # weight against daily token quota (the smart tier costs more)
    # The OpenRouter reasoning sent at each level, from the model's own list of
    # supported efforts (GET /api/v1/models). An effort name is reasoning.effort;
    # "off" is reasoning.enabled false; None leaves the provider default. A
    # level a model does not list is never sent (asserted in tests).
    # Ordinary question: as little thinking as the model allows.
    thinking_off: str | None = None
    # Ordinary question on a model quick enough to think a little first; None: as thinking_off.
    thinking_light: str | None = None
    # A genuinely hard question: the cheapest level that still thinks.
    thinking_on: str | None = None
    # The user said the answer was wrong, or regenerated it: one level up.
    thinking_escalate: str | None = None
    # What the model can take and give. Routing asks for a capability, never a
    # model name; a capability nobody has confirmed for this model is False.
    supports_vision: bool = False  # reads image input
    supports_tools: bool = False  # OpenAI-style tool calls with tool_choice "required"
    json_mode: bool = False  # honours response_format json_object
    context_tokens: int = 0  # context window; 0 for a model that takes no chat prompt
    # Reuses a repeated prompt prefix only up to a cache_control mark the request sets
    # (Anthropic's prompt-caching docs: Haiku 5.5 from 512 tokens). Providers that cache
    # an identical prefix on their own need no mark (OpenRouter's prompt-caching guide).
    cache_breakpoints: bool = False
    # A maths, physics or chemistry reply goes to the cheapest host at full or fp8 precision
    # (``provider_call.STEM_HOSTS``), not the fastest: its words come as soon, the whole answer
    # slower, at a fraction of the price (owner, 2026-12-19: "stem slow and chat fast").
    stem_hosts_by_price: bool = False
    # The most a call pays, USD per 1M tokens (input, output): the fastest host under it, for
    # every call. The fastest host of all asked eight times the usual price (2026-12-28).
    host_price_cap: tuple[float, float] | None = None
    # The hosts a waited-for call tries first, in this order, before any other: where one was
    # measured faster than the host OpenRouter calls the fastest.
    first_hosts: tuple[str, ...] = ()
    # A voice model (Listen): the languages it reads well, as ISO 639-1 codes; empty when it
    # reads any. Listen gives a text to the first model of its lane that speaks its language.
    speaks_languages: frozenset[str] = frozenset()
    # A voice model billed by the character: USD per 1M characters read.
    usd_per_m_chars: float | None = None


def _or(
    *,
    id: str,
    label: str,
    model: str,
    provider: str,
    input_price_per_m: float | None = None,
    output_price_per_m: float | None = None,
    description: str = "",
    tier: str = "standard",
    plan_access: str = "pro",
    selectable: bool = True,
    quota_multiplier: float = 1.0,
    thinking_off: str | None = None,
    thinking_light: str | None = None,
    thinking_on: str | None = None,
    thinking_escalate: str | None = None,
    supports_vision: bool = False,
    supports_tools: bool = False,
    json_mode: bool = False,
    context_tokens: int = 0,
    cache_breakpoints: bool = False,
    stem_hosts_by_price: bool = False,
    host_price_cap: tuple[float, float] | None = None,
    first_hosts: tuple[str, ...] = (),
) -> ChatModel:
    """OpenRouter-backed catalog entry (``openrouter_slug`` = OpenRouter model id)."""
    return ChatModel(
        id=id,
        label=label,
        provider=provider,
        model=litellm_openrouter_model(model),
        api_key_field=OPENROUTER_KEY,
        api_base=None,
        input_price_per_m=input_price_per_m,
        output_price_per_m=output_price_per_m,
        description=description,
        tier=tier,
        plan_access=plan_access,
        selectable=selectable,
        quota_multiplier=quota_multiplier,
        thinking_off=thinking_off,
        thinking_light=thinking_light,
        thinking_on=thinking_on,
        thinking_escalate=thinking_escalate,
        supports_vision=supports_vision,
        supports_tools=supports_tools,
        json_mode=json_mode,
        context_tokens=context_tokens,
        cache_breakpoints=cache_breakpoints,
        stem_hosts_by_price=stem_hosts_by_price,
        host_price_cap=host_price_cap,
        first_hosts=first_hosts,
    )


# Capabilities shared by every entry on one underlying model, so an internal alias
# can never claim more than the model it runs on. Sources: each model's OpenRouter
# card (input modalities, supported parameters, context length) and how Recall
# already calls it (structured JSON jobs, the photo reader, the tool selector).
# Context windows are the smallest any of its OpenRouter providers serves.
class _Caps(TypedDict):
    supports_vision: bool
    supports_tools: bool
    json_mode: bool
    context_tokens: int


# DeepSeek V4.1 Flash 1214 (chat, homework, photos) and 1017 (background jobs).
_DEEPSEEK = _Caps(
    supports_vision=True, supports_tools=True, json_mode=True, context_tokens=1_000_000
)
_DEEPSEEK_1017 = _Caps(
    supports_vision=False, supports_tools=True, json_mode=True, context_tokens=128_000
)
_HAIKU = _Caps(supports_vision=True, supports_tools=True, json_mode=True, context_tokens=200_000)


CATALOG: tuple[ChatModel, ...] = (
    _or(
        id="free-chat",
        label="Claude Haiku 5.5",
        model="anthropic/claude-haiku-5.5",
        provider="anthropic",
        input_price_per_m=0.10,
        output_price_per_m=0.50,
        description="Fast, careful everyday answers and clear writing.",
        tier="fast",
        plan_access="free",
        thinking_off="none",
        thinking_light="low",
        thinking_on="low",
        thinking_escalate="medium",
        cache_breakpoints=True,
        # Amazon's two (owner, 2026-12-29: the fastest host for Amharic). On 16 short Amharic
        # replies each, first word and whole reply (medians): Claude on AWS 0.50 and 1.5 s,
        # Bedrock 0.73 and 1.4 s, OpenRouter's own fastest 0.73 and 2.0 s; all one price.
        first_hosts=("claude-on-aws", "amazon-bedrock"),
        **_HAIKU,
    ),
    # The one model of chat and homework (owner, 2026-12-28), under two names: this one is the
    # hard and STEM lane of a plan with every model. Measured that day on Raylem's own prompt
    # with light thinking: first word 0.9-1.3 s, about $0.28 per 1,000 replies (Claude Haiku
    # 5.5 $1.14, HY4 Flash $0.24), 45 of 45 homework questions right. With no thinking it said
    # "walk" to a car wash on 6 of 10 tries; with light thinking, never.
    _or(
        id="smart-chat",
        label="DeepSeek V4.1 Flash",
        model="deepseek/deepseek-v4.1-flash-1214",
        provider="deepseek",
        input_price_per_m=0.075,
        output_price_per_m=0.30,
        description="Strong reasoning for hard questions and code.",
        tier="smart",
        quota_multiplier=3.5,
        thinking_off="none",
        thinking_light="low",
        thinking_on="low",
        thinking_escalate="high",
        # A STEM reply goes to the cheapest host at fp8 or better, its first word as soon; a held
        # worked reply, shown only once it ends, to the fastest under the cap (owner,
        # 2026-12-20; ``turn_lane.stem_reply``, docs/PRODUCTION.md).
        stem_hosts_by_price=True,
        host_price_cap=(0.11, 0.45),
        **_DEEPSEEK,
    ),
    # The same model as every plan's everyday lane, and Free's maths lane.
    _or(
        id="everyday-chat",
        label="DeepSeek V4.1 Flash",
        model="deepseek/deepseek-v4.1-flash-1214",
        provider="deepseek",
        input_price_per_m=0.075,
        output_price_per_m=0.30,
        description="Fast, well-reasoned everyday answers; reads photos too.",
        tier="fast",
        plan_access="free",
        thinking_off="none",
        thinking_light="low",
        thinking_on="low",
        thinking_escalate="high",
        stem_hosts_by_price=True,
        host_price_cap=(0.11, 0.45),
        **_DEEPSEEK,
    ),
    # Internal aliases — not user-selectable. Priced like the selectable entry
    # on the same model: the gateway adds their calls to the global spend.
    _or(
        id="title-model",
        label="Title",
        model="deepseek/deepseek-v4.1-flash-1017",
        provider="deepseek",
        input_price_per_m=0.10,
        output_price_per_m=0.30,
        selectable=False,
        thinking_off="none",
        # The turn waits on its quick read of the message, which runs here too: the fastest host
        # (0.4 s), where the default route took up to 3.7 s (2026-12-28).
        host_price_cap=(0.16, 0.65),
        **_DEEPSEEK_1017,
    ),
    _or(
        id="memory-model",
        label="Memory",
        model="deepseek/deepseek-v4.1-flash-1017",
        provider="deepseek",
        input_price_per_m=0.10,
        output_price_per_m=0.30,
        selectable=False,
        thinking_off="none",
        **_DEEPSEEK_1017,
    ),
    # Fallback for background LLM jobs (memory extraction, titles,
    # summaries). If the primary memory-model provider is down or slow, retry
    # once against a different provider so a single-provider outage doesn't
    # silently stall every background pipeline. Same OpenRouter transport.
    _or(
        id="fallback-memory-model",
        label="Memory (fallback)",
        model="anthropic/claude-haiku-5.5",
        provider="anthropic",
        input_price_per_m=0.10,
        output_price_per_m=0.50,
        selectable=False,
        thinking_off="none",
        cache_breakpoints=True,
        **_HAIKU,
    ),
    # The tie-break between two readings of a worked card (``ROUTING.physics_setup_third``):
    # Qwen4, of neither the reply's company nor the first reader's.
    _or(
        id="tiebreak-model",
        label="Tie-break",
        model="qwen/qwen4-35b-a3b",
        provider="qwen",
        input_price_per_m=0.06,
        output_price_per_m=0.36,
        selectable=False,
        thinking_off="off",
        json_mode=True,
        context_tokens=262_144,
    ),
    # Perplexity's Decider: closed questions answered with probabilities, no text
    # (``gateways.decider_gateway``). The turn's read: it beat the Qwen read on every field of
    # the 100-chat check-up's turns at 0.33 s p50 (2026-11-10). Priced per input token
    # (it reports its own cost, about $0.00002 a read).
    _or(
        id="decider-model",
        label="Decider",
        model="perplexity/pplx-decider-v1.2",
        provider="perplexity",
        input_price_per_m=0.02,
        output_price_per_m=0.0,
        selectable=False,
    ),
    _or(
        id="embedding-model",
        label="Embeddings",
        model="openai/text-embedding-3-small",
        provider="openai",
        input_price_per_m=0.02,
        output_price_per_m=0.0,
        selectable=False,
    ),
    # The chat model reads photos itself; Claude Haiku 5.5 below is the backup.
    _or(
        id="vision-chat",
        label="Vision",
        model="deepseek/deepseek-v4.1-flash-1214",
        provider="deepseek",
        input_price_per_m=0.075,
        output_price_per_m=0.30,
        selectable=False,
        thinking_off="none",
        thinking_light="low",
        thinking_on="low",
        thinking_escalate="high",
        host_price_cap=(0.11, 0.45),
        **_DEEPSEEK,
    ),
    # Second photo reader for when vision-chat's provider fails: another company. It
    # can carry a photo turn's chat reply then, so it is priced and capable as free-chat,
    # the same model.
    _or(
        id="fallback-vision-model",
        label="Vision (fallback)",
        model="anthropic/claude-haiku-5.5",
        provider="anthropic",
        input_price_per_m=0.10,
        output_price_per_m=0.50,
        selectable=False,
        thinking_off="none",
        cache_breakpoints=True,
        **_HAIKU,
    ),
    _or(
        id="image-gen-model",
        label="Image generation",
        # $0.009 a picture at 1K, against $0.014 to $0.015 for FLUX.2 Klein 4B, which
        # misspelled the words in posters and school diagrams (side by side, 2026-12-26).
        model="black-forest-labs/flux-3-image-klein",
        provider=ROUTER,
        selectable=False,
    ),
    # The recorded clip (the mic where live dictation cannot run), for the languages
    # ``speech.service`` gives it: OpenRouter's /audio/transcriptions, billed per second of
    # audio. Its hosts list $0.0002 to $0.00067 a minute and OpenRouter picks the host
    # (2026-11-24 calls were billed $0.00067); gpt-4o-mini-transcribe cost about three
    # times that per clip.
    _or(
        id="speech-stt-model",
        label="Speech transcription",
        model="openai/whisper-large-v3-turbo",
        provider=ROUTER,
        selectable=False,
    ),
    # The recorded clip in every other language (Whisper wrote Amharic as garbage and
    # misspelt Hindi, 2026-11-24), with no language, and when Whisper fails.
    ChatModel(
        id="speech-stt-openai-model",
        label="Speech transcription (OpenAI)",
        model="openai/gpt-4o-mini-transcribe",
        provider="openai",
        api_key_field="openai_api_key",
        selectable=False,
    ),
    # The recorded clip in Amharic, and every live talk utterance: the one transcriber of
    # seven that wrote an Amharic clip in Ethiopic script and right (the rest in Latin
    # letters), and right in en/es/fr/hi/ru (2026-12-18). It answers in 1.4-2.3 s, Whisper in
    # under 1 s. $2/M audio in, $12/M text out: a 7 s clip cost $0.0005.
    _or(
        id="speech-stt-gemini-model",
        label="Speech transcription (Gemini)",
        model="google/gemini-3.5-transcribe",
        provider=ROUTER,
        selectable=False,
    ),
    # The recorded clip in Amharic when Gemini fails: gpt-4o-mini-transcribe wrote it in
    # Latin letters, this one in Ethiopic script (2026-11-24). About twice mini's price.
    ChatModel(
        id="speech-stt-openai-large-model",
        label="Speech transcription (OpenAI, large)",
        model="openai/gpt-4o-transcribe",
        provider="openai",
        api_key_field="openai_api_key",
        selectable=False,
    ),
    # Live dictation (the composer mic): the only transcriber that writes words while
    # they are spoken; the gpt-4o ones wait for a pause (measured 2026-11-23). About
    # $0.017 a minute.
    ChatModel(
        id="speech-dictation-model",
        label="Live dictation",
        model="openai/gpt-live-transcribe",
        provider="openai",
        api_key_field="openai_api_key",
        selectable=False,
    ),
    # Listen (a reply played aloud) and live talk's spoken replies in the languages Kokoro
    # reads: $0.99 per 1M characters at DeepInfra, $4 at Together, OpenRouter's two hosts
    # (GET /api/v1/models/hexgrad/kokoro-82m/endpoints, 2026-11-24). Kokoro also reads
    # Italian, Japanese and Chinese, which are not app languages. Priced at Together's rate,
    # the dearer host a request can fall back to. Which engine reads which app language is
    # a setting (``speech_tts_engine_by_language``).
    ChatModel(
        id="speech-tts-kokoro-model",
        label="Kokoro TTS",
        model="hexgrad/kokoro-82m",
        provider=ROUTER,
        api_key_field=OPENROUTER_KEY,
        selectable=False,
        description="Listen and live talk in English, Spanish, French, Hindi and Portuguese.",
        speaks_languages=frozenset({"en", "es", "fr", "hi", "pt"}),
        usd_per_m_chars=4.0,
    ),
    # Gemini 3.8 Flash-Lite TTS (GA) reads every app language, Amharic included: Russian,
    # Turkish and Amharic, a text in no clear language, and any clip Kokoro fails. First
    # audio 0.35-0.40 s from Google, 0.46-0.52 s through OpenRouter, which serves it here
    # (measured 2026-12-15 and 2026-12-18). Billed
    # $6 per 1M audio tokens at 25 tokens a second of audio, about $0.009 a minute of
    # speech, or some 840 characters: $11 per 1M characters. Google's price doubles on
    # 2027-01-01 ($12 per 1M audio tokens): raise this to 22 then.
    ChatModel(
        id="speech-tts-gemini-lite-model",
        label="Gemini TTS",
        model="google/gemini-3.8-flash-lite-tts",
        provider="gemini",
        api_key_field="openrouter_api_key",
        selectable=False,
        description="Listen and live talk in any language.",
        usd_per_m_chars=11.0,
    ),
    # The backup when Flash-Lite TTS fails: the full Flash TTS, about twice as slow (first
    # audio 0.68-0.74 s) at $9 per 1M audio tokens (about $0.0136 a minute, $16.5 per 1M
    # characters; it doubles on 2027-01-01 too).
    ChatModel(
        id="speech-tts-gemini-model",
        label="Gemini TTS (Flash)",
        model="google/gemini-3.8-flash-tts",
        provider="gemini",
        api_key_field="openrouter_api_key",
        selectable=False,
        description="The backup voice when Gemini Flash-Lite TTS fails.",
        usd_per_m_chars=16.5,
    ),
)

_BY_ID: dict[str, ChatModel] = {m.id: m for m in CATALOG}


def get(model_id: str) -> ChatModel:
    """Resolve a known product alias. Unknown ids raise — never silent fallback.

    Callers check ``known_ids()`` first; request schemas read an alias the catalog
    removed as Auto and refuse any other unknown name (``model_removal``).
    """
    try:
        return _BY_ID[model_id]
    except KeyError as exc:
        raise KeyError(f"Unknown model alias: {model_id!r}") from exc


def backups_after(model_id: str, aliases: Iterable[str]) -> list[str]:
    """``aliases`` in order, one for each provider model, none running ``model_id``'s own: a
    second name of a model that just failed is no backup, and it cut short the wait for the
    real one (review of #3286)."""
    tried = {get(model_id).model}
    kept: list[str] = []
    for alias in aliases:
        if (model := get(alias).model) not in tried:
            tried.add(model)
            kept.append(alias)
    return kept


def openrouter_slug(model_id: str) -> str:
    """Return the raw OpenRouter model id (no ``openrouter/`` prefix) for a
    product alias. Used by direct-HTTP gateways (speech, image generation)
    that talk to OpenRouter without going through LiteLLM.
    """
    model = get(model_id).model
    prefix = "openrouter/"
    return model[len(prefix) :] if model.startswith(prefix) else model


def known_ids() -> frozenset[str]:
    return frozenset(_BY_ID.keys())


def company(model_id: str | None) -> str | None:
    """The company that made the model behind ``model_id`` (each entry names it as its
    ``provider``); None for an unknown alias or one served only by the router. Two
    readings are independent only between two companies, so an alias with none never
    counts as another company's (``services.formal.readers``)."""
    if not model_id or model_id not in _BY_ID:
        return None
    provider = _BY_ID[model_id].provider
    return None if provider == ROUTER else provider


def auto_fast_alias() -> str:
    return ROUTING.everyday


def auto_smart_alias() -> str:
    return ROUTING.hard


def auto_math_alias() -> str:
    return ROUTING.math


def vision_alias() -> str:
    return ROUTING.vision


def vision_backup_alias() -> str:
    return ROUTING.vision_backup


def structured_fallback_for(primary: str) -> str | None:
    """The model a structured call on ``primary`` asks once when it fails: the structured
    fallback, or the background lane's when ``primary`` runs on the fallback's own model
    (the fast reads on Claude Haiku 5.5), so the second try reaches another provider. None
    for the fallback itself, and when no lane runs on another model."""
    fallback = ROUTING.structured_fallback
    route = _BY_ID.get(primary)
    if primary == fallback:
        return None
    if route is None or route.model != get(fallback).model:
        return fallback
    other = ROUTING.background
    return None if get(other).model == route.model else other


def speaks(model_id: str, language: str | None) -> bool:
    """Whether a voice model reads ``language`` (None: a text whose language is unclear)."""
    model = get(model_id)
    if not model.speaks_languages:
        return True
    return language is not None and language in model.speaks_languages


def read_aloud_aliases(language: str | None) -> tuple[str, ...]:
    """The voice models for a text in ``language`` (None: unclear), first choice first: the
    engine the settings name for it (``speech_tts_engine_by_language``, else the default
    engine), then each backup in turn (``ROUTING.read_aloud_backups``); only models that
    speak it. The default engine reads any language, so this is never empty."""
    from app.core.config import get_settings

    settings = get_settings()
    first = settings.speech_tts_engine_by_language.get(language or "")
    if first is None or not speaks(first, language):
        first = settings.speech_tts_engine_default
    chain: list[str] = []
    alias: str | None = first
    while alias is not None and alias not in chain:
        if speaks(alias, language):
            chain.append(alias)
        alias = ROUTING.read_aloud_backups.get(alias)
    return tuple(chain)


def reads_images(model_id: str) -> bool:
    """True when the alias is known and its model takes image input."""
    model = _BY_ID.get(model_id)
    return model is not None and model.supports_vision


def tool_selector_aliases() -> tuple[str, ...]:
    """The tool-selection models in order, each one able to call tools."""
    return tuple(alias for alias in ROUTING.tool_selectors if _BY_ID[alias].supports_tools)


def is_reasoning_alias(model_id: str) -> bool:
    """True for models that may think silently before the first token (R1, etc.)."""
    tier = get(model_id).tier
    return tier in {"smart", "max"}


def quota_multiplier(model_id: str) -> float:
    """Tokens charged against the daily quota (R1 and max tier cost more)."""
    return get(model_id).quota_multiplier


def estimate_cost_usd(
    model_id: str,
    *,
    input_tokens: int,
    output_tokens: int,
) -> float | None:
    """Estimated provider spend in USD from catalog prices and raw token counts.

    Returns ``None`` when the alias is unknown or both prices are unset (so
    callers can log "unknown" rather than silently recording 0).
    """
    try:
        model = get(model_id)
    except KeyError:
        return None
    if model.input_price_per_m is None and model.output_price_per_m is None:
        return None
    input_price = model.input_price_per_m or 0.0
    output_price = model.output_price_per_m or 0.0
    return (input_tokens / 1_000_000.0) * input_price + (output_tokens / 1_000_000.0) * output_price


# An entry with no list price (an open model whose price is not backfilled yet, likely
# cheap) sorts among its tier by a per-tier estimate: one worst-case number for every
# unpriced model ranked a fast model as the priciest in the pool. "max" keeps the
# worst case, since that tier is the priciest by design.
_TIER_PRICE_FALLBACK = {"fast": 0.5, "standard": 1.5, "smart": 5.0, "max": 999.0}
_DEFAULT_PRICE_FALLBACK = 999.0
_TIER_RANK = {"fast": 0, "standard": 1, "smart": 2, "max": 3}


def tier_rank(model: ChatModel) -> int:
    """Capability rank for Auto routing and chat fallbacks. Unknown → standard."""
    return _TIER_RANK.get(model.tier, 1)


def price_sort_key(model: ChatModel) -> tuple[float, float, str]:
    fallback = _TIER_PRICE_FALLBACK.get(model.tier, _DEFAULT_PRICE_FALLBACK)
    input_price = model.input_price_per_m if model.input_price_per_m is not None else fallback
    output_price = model.output_price_per_m if model.output_price_per_m is not None else fallback
    return (input_price, output_price, model.id)


def selectable_models() -> list[ChatModel]:
    return [m for m in CATALOG if m.selectable]
