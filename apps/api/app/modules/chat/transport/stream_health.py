"""What one turn's model stream tells model health: a sample for each model it tried
(recorded once the reply ends, over every model call it made), and the probe it claims
before it tries a recovering model."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.redis import REDIS_FAILURES
from app.gateways.stream_signals import StreamAttempt
from app.services import model_health as model_health_service
from app.services.model_health import HealthSample

logger = logging.getLogger(__name__)

# A model whose STEM hosts (``provider_call.STEM_HOSTS``) were at fault in a turn, before its
# text or after, is asked on its usual hosts for a while: else each STEM turn (and each later
# call of the same reply) waits out the first-reply cap on a stalled pool first (review of
# #3147). The rest starts when the gateway sees the fault, not when that reply ends.
STEM_HOSTS_REST_SECONDS = 180
_STEM_HOSTS_RESTING = "stem_hosts:resting:{alias}"


@dataclass(frozen=True)
class StreamEnd:
    """How the turn's stream ended, as the pipeline saw it."""

    # The model the turn ended on (the one that answered, or the last one tried).
    model: str
    # A model sent at least one token.
    answered: bool
    # The model call itself failed (no model answered, or one failed partway).
    failed: bool
    # The user stopped the turn.
    stopped: bool
    elapsed_ms: float
    first_token_ms: float | None


def health_samples(attempts: Sequence[StreamAttempt], end: StreamEnd) -> list[HealthSample]:
    """A failed try is its own model's failure, whatever ended the turn; the model
    that answered is a success. A try the provider refused over the request (a
    4xx: too large, a policy) says nothing about the model, nor does a Stop, nor any
    try on a STEM reply's cheapest hosts, failed or answered (``StreamAttempt.model_failed``):
    routing and the breaker go by the model's usual hosts, which that try never asked. A
    failure there rests those hosts instead (``StemHostsGate.rest``, the moment the gateway
    sees it), and a model whose breaker is not closed never answers there
    (``StemHostsGate``).

    A model call that reports no tries (the mock model, a test double) counts as
    one try by the turn's model.
    """
    if not attempts:
        failed = end.failed or (not end.answered and not end.stopped)
        attempts = [StreamAttempt(end.model, failed=failed)]
    samples: list[HealthSample] = []
    for attempt in attempts:
        if attempt.failed:
            if not attempt.model_failed:
                continue
            latency = _first(attempt.elapsed_ms, end.elapsed_ms)
            samples.append(
                HealthSample(attempt.alias, latency_ms=latency, success=False, cause=attempt.cause)
            )
        elif not end.stopped and not attempt.stem_hosts:
            latency = _first(attempt.first_delta_ms, end.first_token_ms, end.elapsed_ms)
            samples.append(HealthSample(attempt.alias, latency_ms=latency, success=True))
    return samples


def _first(*values: float | None) -> float:
    """The first measured value (the last one is always measured)."""
    return next((value for value in values if value is not None), 0.0)


@dataclass
class ProbeGate:
    """Before a recovering model is tried, claim its probe: one turn at a time
    tries it, and only a turn that does uses the probe up. A probe this turn holds
    stays its own for the reply's next model call (``holds``)."""

    redis: Redis
    settings: Settings
    probe_models: frozenset[str]
    claimed: set[str] = field(default_factory=set)

    async def __call__(self, alias: str) -> bool:
        if alias not in self.probe_models or alias in self.claimed:
            return True
        if not await model_health_service.claim_probe(self.redis, self.settings, alias):
            return False
        self.claimed.add(alias)
        return True

    def holds(self, alias: str) -> bool:
        return alias in self.claimed


def probe_gate(redis: Redis, settings: Settings, probe_models: frozenset[str]) -> ProbeGate | None:
    """The turn's probe gate, or None when it has no recovering model to probe."""
    if not isinstance(probe_models, frozenset) or not probe_models:
        return None
    return ProbeGate(redis, settings, probe_models)


@dataclass
class ReplyHealth:
    """What the reply's model calls tell model health, recorded once when it ends."""

    started: float = field(default_factory=time.perf_counter)
    first_token_ms: float | None = None
    attempts: list[StreamAttempt] = field(default_factory=list)
    failed: bool = False

    def first_token(self) -> None:
        if self.first_token_ms is None:
            self.first_token_ms = (time.perf_counter() - self.started) * 1000

    async def record(self, redis: Redis, model: str, *, stopped: bool) -> None:
        end = StreamEnd(
            model=model,
            answered=self.first_token_ms is not None,
            failed=self.failed,
            stopped=stopped,
            elapsed_ms=(time.perf_counter() - self.started) * 1000,
            first_token_ms=self.first_token_ms,
        )
        if samples := health_samples(self.attempts, end):
            await model_health_service.record_samples(redis, samples)


@dataclass
class StemHostsGate:
    """Whether a STEM reply's call may ask ``alias``'s cheapest hosts (call it): not for a
    model whose breaker is open or half-open (``recovering``: its next sample, the one that
    closes or keeps the breaker, must come from the usual hosts it goes by, claimed probe or
    not), not once they failed this reply (its next call, a tool round or a repair, goes to
    the usual hosts at once), nor while they rest after failing another turn
    (``STEM_HOSTS_REST_SECONDS``). Each model is asked about on its own. Redis down asks them,
    as before. ``rest`` starts a model's rest the moment the gateway finds its cheapest hosts
    at fault (``litellm_gateway._StemHosts``), not when the reply ends."""

    redis: Redis
    health: ReplyHealth
    probes: ProbeGate | None = None
    recovering: frozenset[str] = frozenset()
    _resting: dict[str, bool] = field(default_factory=dict)

    async def __call__(self, alias: str) -> bool:
        if alias in self.recovering or (self.probes is not None and self.probes.holds(alias)):
            return False
        if any(a.alias == alias and a.stem_hosts_failed for a in self.health.attempts):
            return False
        if alias not in self._resting:
            try:
                key = _STEM_HOSTS_RESTING.format(alias=alias)
                self._resting[alias] = bool(await self.redis.exists(key))
            except REDIS_FAILURES:
                logger.debug("STEM hosts rest not read", exc_info=True)
                self._resting[alias] = False
        return not self._resting[alias]

    async def rest(self, alias: str) -> None:
        self._resting[alias] = True
        try:
            key = _STEM_HOSTS_RESTING.format(alias=alias)
            await self.redis.set(key, "1", ex=STEM_HOSTS_REST_SECONDS)
        except REDIS_FAILURES:
            logger.debug("STEM hosts rest not recorded", exc_info=True)


def stem_hosts_gate(
    redis: Redis,
    health: ReplyHealth,
    probes: ProbeGate | None = None,
    recovering: frozenset[str] = frozenset(),
) -> StemHostsGate:
    """The reply's gate over its models' cheapest hosts (``StemHostsGate``)."""
    return StemHostsGate(redis, health, probes, recovering)
