"""
Centralized RateLimiter (spec §13).

All provider HTTP requests MUST go through here — never fired directly from a
worker. Enforces, per provider: minimum inter-request interval, concurrency
cap, exponential-backoff retries, and a cooldown window after failure.

This is rate limiting + polite pacing, NOT evasion: it does not bypass
Cloudflare, rotate IPs, spoof TLS fingerprints, or otherwise circumvent
access controls.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, TypeVar

import httpx

T = TypeVar("T")


class RateLimiter:
    def __init__(self, default_min_interval: float = 1.0,
                 default_max_retries: int = 3, default_cooldown: float = 30.0):
        self._default_min_interval = default_min_interval
        self._default_max_retries = default_max_retries
        self._default_cooldown = default_cooldown

        self._min_interval: dict[str, float] = {}
        self._max_retries: dict[str, int] = {}
        self._cooldown: dict[str, float] = {}
        self._last_request: dict[str, float] = {}
        self._cooldown_until: dict[str, float] = {}
        self._sems: dict[str, threading.BoundedSemaphore] = {}
        self._lock = threading.Lock()

    # ── configuration ────────────────────────────────────────────────────────
    def configure(self, provider: str, *, min_interval: float | None = None,
                  max_retries: int | None = None, cooldown: float | None = None,
                  concurrency: int = 1) -> None:
        with self._lock:
            self._min_interval[provider] = (
                min_interval if min_interval is not None else self._default_min_interval
            )
            self._max_retries[provider] = (
                max_retries if max_retries is not None else self._default_max_retries
            )
            self._cooldown[provider] = (
                cooldown if cooldown is not None else self._default_cooldown
            )
            self._sems[provider] = threading.BoundedSemaphore(concurrency)

    # ── request ──────────────────────────────────────────────────────────────
    def call(self, provider: str, func: Callable[..., T], *args, **kwargs) -> T:
        """Call `func(*args, **kwargs)` honoring throttle + retry + cooldown.

        Retries on httpx transport errors with exponential backoff (1s, 2s, 4s…),
        then enters a per-provider cooldown window before the final re-raise.
        """
        self._wait_throttle(provider)
        max_retries = self._max_retries.get(provider, self._default_max_retries)
        cooldown = self._cooldown.get(provider, self._default_cooldown)
        sem = self._sems.get(provider)

        for attempt in range(max_retries + 1):
            with self._lock:
                self._last_request[provider] = time.monotonic()
            try:
                if sem is not None:
                    with sem:
                        return func(*args, **kwargs)
                return func(*args, **kwargs)
            except (httpx.TimeoutException, httpx.HTTPError) as exc:
                if attempt == max_retries:
                    with self._lock:
                        self._cooldown_until[provider] = time.monotonic() + cooldown
                    raise
                time.sleep(2 ** attempt)  # 1s, 2s, 4s, …

        raise RuntimeError("unreachable")

    def _wait_throttle(self, provider: str) -> None:
        interval = self._min_interval.get(provider, self._default_min_interval)
        with self._lock:
            last = self._last_request.get(provider, 0.0)
            cooldown_until = self._cooldown_until.get(provider, 0.0)
        now = time.monotonic()
        wait = max(0.0, last + interval - now, cooldown_until - now)
        if wait > 0:
            time.sleep(wait)
