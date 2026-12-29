"""The provider seam every model call goes through: a model's route, its LiteLLM
arguments, the call itself (``acompletion``), and the error a failed model raises.

The streamed reply (``litellm_gateway``) and each completion kind (structured, text,
tools, vision) call the provider through this module's names, so a test fakes the
provider once, here (``provider_call.acompletion``).
"""

from typing import Any, Self

# Called through this module (``provider_call.acompletion``): the one seam a test patches.
from litellm import acompletion as acompletion

from app.core.config import Settings
from app.gateways.openrouter_privacy import provider_preferences
from app.gateways.reasoning import reasoning_body
from app.gateways.stream_signals import REQUEST_FAULT
from app.models import model_catalog
from app.models.model_catalog import ChatModel


class ModelUnavailableError(Exception):
    """Primary (and optional fallback) chat models could not stream."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "model_unavailable",
        failed_alias: str | None = None,
        cause: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.failed_alias = failed_alias
        # Why the model call failed (``stream_signals.StreamAttempt.cause``).
        self.cause = cause

    @classmethod
    def for_alias(
        cls, alias: str, *, code: str = "model_unavailable", cause: str | None = None
    ) -> Self:
        """The user-facing "model isn't responding" error for one failed alias."""
        return cls(_CHAT_MODEL_UNAVAILABLE_MSG, code=code, failed_alias=alias, cause=cause)


# There is no model picker in the composer: another model is chosen in Settings (MODEL-13).
_CHAT_MODEL_UNAVAILABLE_MSG = (
    "That model isn't responding right now. Try again, or choose another model in "
    "Settings > Models."
)


# A maths, physics or chemistry reply on a model that allows it (``stem_hosts_by_price``): one
# cheap, reliable host first, then a second, then any other. A host that raises its price past
# ``max_price`` (USD per 1M tokens) is passed over by itself, the named two included. Never one
# serving the model at fp4 (or lower), which may slip on the arithmetic a worked answer is
# about. A named host keeps the prompt's cached start: by price alone OpenRouter moved between
# six hosts, and 1,000 replies cost $0.14 against Pareto's $0.05, as right and as soon to end
# (2026-12-29: 40 of 40 right at 10 at a time, up 100% of the day; Baidu, cheaper still,
# refused 8 of 18).
STEM_HOSTS: dict[str, object] = {
    "order": ["pareto-inference/fp8", "ornn/fp8"],
    "quantizations": ["fp8", "fp16", "bf16", "fp32"],
    "max_price": {"prompt": 0.08, "completion": 0.30},
}


def resolve_route(alias: str) -> ChatModel:
    """The catalog's route (provider model, key, capabilities) for one alias."""
    return model_catalog.get(alias)


def litellm_kwargs(
    settings: Settings,
    route: ChatModel,
    *,
    latency_sensitive: bool = False,
    thinking: bool | str | None = None,
    stem: bool = False,
) -> dict[str, Any]:
    # No retries inside LiteLLM or the provider SDK: the fallback policy here is the only one.
    kwargs: dict[str, Any] = {"num_retries": 0, "max_retries": 0}
    api_key = getattr(settings, route.api_key_field, "")
    if not api_key:
        raise ModelUnavailableError.for_alias(route.id, cause=REQUEST_FAULT)
    kwargs["api_key"] = api_key
    if route.api_base:
        kwargs["api_base"] = route.api_base
    if route.model.startswith("openrouter/"):
        kwargs.setdefault(
            "extra_headers",
            {
                "HTTP-Referer": "https://github.com/bennnnnn/recall",
                "X-Title": "Raylem",
            },
        )
        # OpenRouter's default route is price-weighted. The user-visible token
        # stream values TTFT more than small provider-price differences, so ask
        # OpenRouter to prefer the endpoint with the lowest observed latency.
        # Background jobs keep the default routing; tool selection is also
        # on the critical path before the user-visible stream. Every call asks
        # for providers that keep no data (``openrouter_privacy``).
        # A STEM reply on a model that allows it goes to ``STEM_HOSTS`` instead.
        # A model with a price cap always takes its fastest host under it, and one with
        # ``first_hosts`` tries those first (OpenRouter goes on to the others when they fail).
        cap = route.host_price_cap
        routing: dict[str, object] = {"sort": "latency"} if latency_sensitive or cap else {}
        if cap:
            routing["max_price"] = {"prompt": cap[0], "completion": cap[1]}
        if latency_sensitive and route.first_hosts:
            routing = {"order": list(route.first_hosts)}
        if stem and route.stem_hosts_by_price:
            routing = dict(STEM_HOSTS)
        kwargs["extra_body"] = {"provider": provider_preferences(**routing)}
    # Ordinary questions must not wait on a thinking pass; a hard one gets the
    # cheapest level that thinks, and a disputed answer one level more. Each
    # value is one the model lists, so an unsupported level is never sent.
    reasoning = reasoning_body(route, thinking)
    if reasoning is not None:
        kwargs.setdefault("extra_body", {})
        kwargs["extra_body"]["reasoning"] = reasoning
    return kwargs
