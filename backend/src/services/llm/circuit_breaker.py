"""In-memory per-(provider, model) circuit breaker for resilient LLM routing.

Tracks consecutive transient failures (429 rate-limit, 5xx gateway, timeout,
connection drops) and trips open after ``failure_threshold`` failures for
``cooldown_seconds`` so multi-agent runs fail over immediately to configured
cross-vendor fallback targets instead of wasting minutes on a broken upstream.
Supports half-open probing once the cooldown expires.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Literal

CircuitState = Literal["closed", "open", "half_open"]

DEFAULT_FAILURE_THRESHOLD = 3
DEFAULT_COOLDOWN_SECONDS = 90.0


@dataclass
class _Entry:
    consecutive_failures: int = 0
    total_failures: int = 0
    total_successes: int = 0
    opened_at: float | None = None
    last_error: str = ""
    last_failure_at: float | None = None
    last_success_at: float | None = None
    half_open_probe_inflight: bool = False


class ProviderCircuitBreaker:
    """Thread-safe circuit breaker keyed by ``(provider, model)``."""

    def __init__(
        self,
        *,
        failure_threshold: int = DEFAULT_FAILURE_THRESHOLD,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
        clock: Any = None,
    ) -> None:
        self._failure_threshold = max(1, int(failure_threshold))
        self._cooldown_seconds = max(1.0, float(cooldown_seconds))
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str], _Entry] = {}

    def _now(self) -> float:
        return float(self._clock())

    def _state_of(self, entry: _Entry, now: float) -> CircuitState:
        if entry.opened_at is None:
            return "closed"
        if now - entry.opened_at >= self._cooldown_seconds:
            return "half_open"
        return "open"

    def allow_request(self, provider: str, model: str) -> bool:
        """Return True if a call to ``(provider, model)`` should be attempted."""
        key = (provider, model)
        now = self._now()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return True
            state = self._state_of(entry, now)
            if state == "closed":
                return True
            if state == "open":
                return False
            # half_open: allow a single probe request at a time
            if entry.half_open_probe_inflight:
                return False
            entry.half_open_probe_inflight = True
            return True

    def record_success(self, provider: str, model: str) -> None:
        """Close the circuit and reset consecutive failure count on success."""
        key = (provider, model)
        now = self._now()
        with self._lock:
            entry = self._entries.setdefault(key, _Entry())
            entry.consecutive_failures = 0
            entry.opened_at = None
            entry.half_open_probe_inflight = False
            entry.total_successes += 1
            entry.last_success_at = now

    def record_failure(
        self, provider: str, model: str, error: str = ""
    ) -> CircuitState:
        """Record a transient failure and trip open when threshold is reached."""
        key = (provider, model)
        now = self._now()
        with self._lock:
            entry = self._entries.setdefault(key, _Entry())
            was_half_open = entry.half_open_probe_inflight
            entry.half_open_probe_inflight = False
            entry.consecutive_failures += 1
            entry.total_failures += 1
            entry.last_error = (error or "")[:240]
            entry.last_failure_at = now
            if was_half_open or entry.consecutive_failures >= self._failure_threshold:
                entry.opened_at = now
                return "open"
            return "closed"

    def get_state(self, provider: str, model: str) -> CircuitState:
        key = (provider, model)
        now = self._now()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return "closed"
            return self._state_of(entry, now)

    def reset(self, provider: str | None = None, model: str | None = None) -> None:
        with self._lock:
            if provider is None:
                self._entries.clear()
                return
            if model is not None:
                self._entries.pop((provider, model), None)
                return
            for key in [k for k in self._entries if k[0] == provider]:
                self._entries.pop(key, None)

    def snapshot(self) -> list[dict[str, Any]]:
        """Public health summary for API & ModelsPage status badges."""
        now = self._now()
        out: list[dict[str, Any]] = []
        with self._lock:
            for (provider, model), entry in sorted(self._entries.items()):
                state = self._state_of(entry, now)
                cooldown_remaining = 0.0
                if state == "open" and entry.opened_at is not None:
                    cooldown_remaining = max(
                        0.0, self._cooldown_seconds - (now - entry.opened_at)
                    )
                out.append(
                    {
                        "provider": provider,
                        "model": model,
                        "state": state,
                        "consecutive_failures": entry.consecutive_failures,
                        "total_failures": entry.total_failures,
                        "total_successes": entry.total_successes,
                        "cooldown_remaining_s": round(cooldown_remaining, 1),
                        "last_error": entry.last_error,
                    }
                )
        return out

    def provider_health_map(self) -> dict[str, dict[str, Any]]:
        """Aggregate circuit state per provider for ProviderCard badges."""
        summary: dict[str, dict[str, Any]] = {}
        for item in self.snapshot():
            pid = str(item["provider"])
            cur = summary.setdefault(
                pid,
                {
                    "state": "closed",
                    "open_models": [],
                    "half_open_models": [],
                    "total_failures": 0,
                    "cooldown_remaining_s": 0.0,
                },
            )
            cur["total_failures"] = int(cur["total_failures"]) + int(
                item["total_failures"]
            )
            st = item["state"]
            if st == "open":
                cur["state"] = "open"
                cur["open_models"].append(item["model"])
                cur["cooldown_remaining_s"] = max(
                    float(cur["cooldown_remaining_s"]),
                    float(item["cooldown_remaining_s"]),
                )
            elif st == "half_open":
                if cur["state"] != "open":
                    cur["state"] = "half_open"
                cur["half_open_models"].append(item["model"])
        return summary


_DEFAULT_BREAKER = ProviderCircuitBreaker()


def get_circuit_breaker() -> ProviderCircuitBreaker:
    return _DEFAULT_BREAKER
