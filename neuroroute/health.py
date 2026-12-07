"""Runtime provider health: a small circuit breaker per model provider."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

# Consecutive qualifying failures that open the circuit, the first cooldown and
# its upper bound. Loopback providers restart in seconds, so cooldowns are short.
FAILURES = 3
COOLDOWN_SECONDS = 10.0
MAX_COOLDOWN_SECONDS = 60.0
# A provider avoided for its saved failure rate is tried again after this long.
REPROBE_SECONDS = 60.0


@dataclass
class Circuit:
    last_attempt: float
    failures: int = 0
    cooldown: float = 0.0
    retry_at: float | None = None
    probing: bool = False
    calls: int = 0
    failed: int = 0
    latency_ms: float | None = None
    last_failure: str | None = None
    recovered_at: float | None = None


class ProviderHealth:
    """closed -> open after repeated failures -> one half-open probe -> closed."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.started = clock()
        self.circuits: dict[str, Circuit] = {}

    def circuit(self, provider: str) -> Circuit:
        return self.circuits.setdefault(provider, Circuit(self.started))

    def state(self, provider: str) -> str:
        circuit = self.circuit(provider)
        if circuit.retry_at is None:
            return "closed"
        if circuit.probing or self.clock() >= circuit.retry_at:
            return "half_open"
        return "open"

    def available(self, provider: str) -> bool:
        """False while the circuit is open or another request is probing it."""
        return self.state(provider) != "open" and not self.circuit(provider).probing

    def reprobe_due(self, provider: str) -> bool:
        return self.clock() - self.circuit(provider).last_attempt >= REPROBE_SECONDS

    def claim(self, provider: str) -> bool:
        """Reserve the single recovery probe. True only when this is a probe."""
        circuit = self.circuit(provider)
        if circuit.retry_at is None:
            return False
        circuit.probing = True
        return True

    def release(self, provider: str) -> None:
        """Give an unused probe back, for example after a cancellation."""
        self.circuit(provider).probing = False

    def success(self, provider: str, elapsed_ms: float) -> None:
        circuit = self.circuit(provider)
        if circuit.retry_at is not None:
            circuit.recovered_at = self.clock()
        circuit.calls += 1
        circuit.last_attempt = self.clock()
        circuit.failures = 0
        circuit.cooldown = 0.0
        circuit.retry_at = None
        circuit.probing = False
        circuit.latency_ms = (
            elapsed_ms
            if circuit.latency_ms is None
            else 0.7 * circuit.latency_ms + 0.3 * elapsed_ms
        )

    def failure(self, provider: str, kind: str) -> None:
        circuit = self.circuit(provider)
        circuit.calls += 1
        circuit.failed += 1
        circuit.last_attempt = self.clock()
        circuit.failures += 1
        circuit.last_failure = kind
        if circuit.probing or circuit.failures >= FAILURES:
            circuit.cooldown = min(
                MAX_COOLDOWN_SECONDS, circuit.cooldown * 2 or COOLDOWN_SECONDS
            )
            circuit.retry_at = self.clock() + circuit.cooldown
        circuit.probing = False

    def snapshot(self, provider: str) -> dict[str, object]:
        circuit = self.circuit(provider)
        now = self.clock()
        state = self.state(provider)
        return {
            "state": state,
            "eligible": self.available(provider),
            "calls": circuit.calls,
            "failures": circuit.failed,
            "consecutive_failures": circuit.failures,
            "recent_latency_ms": None
            if circuit.latency_ms is None
            else round(circuit.latency_ms, 1),
            "last_failure": circuit.last_failure,
            "retry_in_seconds": round(max(0.0, circuit.retry_at - now), 1)
            if state == "open" and circuit.retry_at is not None
            else None,
            "recovered_seconds_ago": None
            if circuit.recovered_at is None
            else round(now - circuit.recovered_at, 1),
        }
