"""The aliases routing picks by job: data, changed here and not in routing code.

``app.models.model_catalog`` serves Auto's, the photo and the tool lanes
(``auto_fast_alias``, ``vision_alias``, ``tool_selector_aliases``, ...); a background
job reads its own lane (``ROUTING.background``). ``test_model_catalog`` checks each lane
against the capability its job needs, so a lane can't point at a model that can't do it,
and the API and the worker refuse to start while one names a model the catalog dropped
(``model_removal.check_routing_lanes``).
"""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from types import MappingProxyType


@dataclass(frozen=True)
class RoutingLanes:
    """One product alias per job (Auto's three lanes, photos, tools, background calls)."""

    # DeepSeek V4.1 Flash 1214, the one model of chat and homework on every plan (owner,
    # 2026-12-28; the measurements are at its catalog entry). HY4 Flash held this lane before: it
    # could not think and stay quick, and without thinking it told a user to walk to a car wash.
    everyday: str
    # Auto's everyday lane on a plan with a stronger one
    # (``entitlements.has_strong_everyday_model``; off on every plan since 2026-12-10).
    everyday_strong: str
    # Auto's everyday lane for a message plainly written in one of these languages (an ISO 639-1
    # code, ``services/text/text_language``). Amharic stays on Claude Haiku 5.5 (owner, 2026-12-14):
    # DeepSeek 1214 took 5 to 9 s for a short Amharic reply, Haiku 2 to 4 s (2026-12-28). Russian
    # and Turkish came back to the lane with it.
    everyday_by_language: Mapping[str, str]
    # The everyday lane's first backup when its model fails, from another company: Claude Haiku
    # 5.5 (owner, 2026-12-10 and 2026-12-28).
    everyday_backup: str
    hard: str
    # An everyday "Try again" (a regenerate the turn's read calls neither hard nor maths,
    # physics or chemistry), thinking off, on every plan: the owner (2026-12-14) narrowed
    # MODEL-02 (2026-11-13), which moved every regenerate to the plan's thinking model at its
    # escalate level. A history question's regenerate waited 24.8 s for its first word on
    # DeepSeek at high (QA chat, 2026-12-13); Claude Haiku 5.5 with no thinking answered in
    # 1.3 to 1.8 s, another model's answer to the same question. Hard and STEM regenerates
    # still escalate (``model_routing.choice.resolve_regenerate_model``).
    regenerate_everyday: str
    # Maths, physics and chemistry: 45 of 45 homework questions right with light thinking
    # (2026-12-28). A hard one thinks more on the same lane.
    math: str
    # The maths lane on a plan without ``math`` (Free): the same model, under its everyday name.
    math_free: str
    # Each maths lane's first backup, from another company: Claude Haiku 5.5, which thinks too.
    math_backups: Mapping[str, str]
    # A turn that shows the model a photo, when its own model cannot read one,
    # and the second photo reader (another company) when the first fails.
    vision: str
    vision_backup: str
    # The tool-selection round, in order: one fast tool-capable model, then one
    # from another company when the first fails (DeepSeek behind Claude Haiku 5.5).
    tool_selectors: tuple[str, ...]
    # A background structured call (memory, titles, word problems) asks this once when
    # its own model fails or answers out of shape. It must do JSON mode. A lane on this
    # model's own model (the fast reads on Claude Haiku 5.5) asks ``background`` instead
    # (``model_catalog.structured_fallback_for``).
    structured_fallback: str
    # Background jobs: memory's facts and sections, a chat's summary, the follow-up
    # questions under a reply, and which earlier chat a message means. JSON mode.
    background: str
    # A new chat's title.
    titles: str
    # A word problem turned into equations, and the maths read when the rules find none.
    # Both run before the reply's first text, so a fast model (Claude Haiku 5.5 since GPT-6
    # Luna's removal on 2026-12-06, at the same price); its output is only a
    # candidate (number grounding and SymPy check it). JSON mode. ``math_extract`` also
    # reads what picture a maths question asks to see (``math.figure.read``), beside the
    # reply; its numbers are grounded in the question the same way.
    word_problems: str
    math_extract: str
    # A chart of the user's own numbers, read beside the reply (``modules/charts``): its
    # output is only a candidate, held label by label and number by number to the user's
    # words. JSON mode, fast: the reply waits for it at most two seconds.
    chart_read: str
    # A physics question written down as maths beside the reply (``physics.formal_read``):
    # JSON mode. smart-chat read faster (median 1.0 s) and better than GPT-6 Luna (1.9 s),
    # since removed.
    # It also reads which picture a physics question is taught from
    # (``physics.scene_drawing.figure_read``), beside the reply.
    physics_setup: str
    # The second reader, from another company: of a checked physics answer
    # (``physics.cross_check``) when the server could not solve the first reading and its
    # model's own arithmetic disagrees (5 of 279 checked answers, 2026-11-23), and of a worked
    # maths or physics card the first reading contests (``chat.formal_tiebreak``).
    physics_setup_second: str
    # A third company's reader, for the tie-break alone: DeepSeek writes the reply and Claude
    # Haiku 5.5 contests it, so neither can settle it (``services.formal.readers``).
    physics_setup_third: str
    # The one compound a chemistry question is about, read beside the reply when no one asked
    # to see it (``chemistry.figure``): a name only, held to the user's words, its structure
    # PubChem's. JSON mode, fast: the reply waits for it at most two seconds.
    compound_read: str
    # The chat's money request written down when no word rule read it (``money.model_read``):
    # the prompt waits on it, so a fast JSON-mode model; every value is held to the chat.
    money_read: str
    # How to handle a message (``chat.decision.turn_decision``): live facts, subject, effort,
    # picture and follow-up. The reply waits on it, so a fast JSON-mode model (DeepSeek
    # 1017 answers JSON in about 0.4 s on its fastest hosts, 2026-12-28).
    live_read: str
    # The read again when its model refuses at once (an upstream rate limit, 15-40% of calls
    # at busy hours on 2026-11-10), inside the same wait. Claude Haiku 5.5 read the decider
    # corpus with the lane's subject on 94% and the effort on 94%, p95 0.82 s; Qwen3.7 Flash
    # and GPT-6 Luna both failed on 8-16% of calls in the same hour.
    live_read_backup: str
    # How to handle a message, answered as probabilities (``chat.decision.decider_read``): subject,
    # effort, picture, follow-up, live facts. The text read above writes the search query and
    # answers when it fails.
    decider: str
    # Which earlier message "draw it" or "show it" means (``chat.decision.referent_read``): the turn
    # waits on it, so the same fast JSON-mode model.
    referent_read: str
    # Auto's lane for a turn the read decided, by its subject: the lane for effort none, low
    # and high, one of "everyday", "hard" and "math" above. Data, so routing names no model.
    # A subject not here (money: its calculator card holds the numbers) keeps the word
    # rules' lane. Only a hard question goes to the strong lane on a plan that has it (the
    # owner's call, 2026-11-10): a low one, code too, stays on the everyday lane (a git how-to
    # read as low code waited 7.8 s on DeepSeek), which thinks a
    # little. STEM nothing
    # verified goes to the maths lane, hard or not (the owner's call, 2026-11-11).
    decided: Mapping[str, tuple[str, str, str]]
    # The voice model that reads a clip when another fails it (Listen and live talk): the
    # first choice by language is a setting (``speech_tts_engine_by_language``); a clip its
    # engine fails goes down this chain, to models that speak its language.
    read_aloud_backups: Mapping[str, str]


ROUTING = RoutingLanes(
    everyday="everyday-chat",
    everyday_strong="free-chat",
    everyday_backup="free-chat",
    everyday_by_language=MappingProxyType({"am": "free-chat"}),
    hard="smart-chat",
    regenerate_everyday="free-chat",
    math="smart-chat",
    math_free="everyday-chat",
    math_backups=MappingProxyType({"smart-chat": "free-chat", "everyday-chat": "free-chat"}),
    vision="vision-chat",
    vision_backup="fallback-vision-model",
    tool_selectors=("free-chat", "everyday-chat"),
    structured_fallback="fallback-memory-model",
    background="memory-model",
    titles="title-model",
    word_problems="free-chat",
    math_extract="free-chat",
    chart_read="free-chat",
    physics_setup="smart-chat",
    physics_setup_second="free-chat",
    physics_setup_third="tiebreak-model",
    compound_read="free-chat",
    money_read="free-chat",
    live_read="title-model",
    live_read_backup="free-chat",
    decider="decider-model",
    referent_read="title-model",
    decided=MappingProxyType(
        {
            "everyday": ("everyday", "everyday", "hard"),
            "code": ("everyday", "everyday", "hard"),
            "maths": ("math", "math", "math"),
            "physics": ("math", "math", "math"),
            "chemistry": ("math", "math", "math"),
        }
    ),
    read_aloud_backups=MappingProxyType(
        {
            "speech-tts-kokoro-model": "speech-tts-gemini-lite-model",
            "speech-tts-gemini-lite-model": "speech-tts-gemini-model",
        }
    ),
)


def lane_aliases(lanes: RoutingLanes) -> tuple[tuple[str, str], ...]:
    """Every model alias the lanes name, each with where: a lane, a tool selector, a maths
    lane and its backup. ``decided`` names lanes, not models, so it is not here."""
    named: list[tuple[str, str]] = []
    for field in fields(lanes):
        value = getattr(lanes, field.name)
        if field.name == "decided":
            continue
        if field.name == "everyday_by_language":
            # Its keys are languages, not models.
            named.extend((f"{field.name}[{code!r}]", alias) for code, alias in value.items())
            continue
        if isinstance(value, str):
            named.append((field.name, value))
        elif isinstance(value, tuple):
            named.extend((f"{field.name}[{index}]", alias) for index, alias in enumerate(value))
        elif isinstance(value, Mapping):
            for lane, backup in value.items():
                named.extend(((f"{field.name} key", lane), (f"{field.name}[{lane!r}]", backup)))
        else:
            # A new kind of lane field must say how it names models, or the startup check
            # would read it wrongly: fail at boot with the field named.
            raise TypeError(
                f"RoutingLanes.{field.name} is a {type(value).__name__}; lane_aliases reads a "
                "model alias, a tuple of them or a mapping of them"
            )
    return tuple(named)
