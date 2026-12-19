"""Shared transient-error retry helper for LLM and agent invocations."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable

import structlog

logger = structlog.get_logger()

DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_DELAY = 2.0
DEFAULT_MAX_DELAY = 30.0
DEFAULT_JITTER_FACTOR = 0.25

RETRYABLE_ERROR_KEYWORDS: tuple[str, ...] = (
    "ssl",
    "certificate",
    "connection",
    "timeout",
    "max retries",
    "eof occurred",
    "rate limit",
    "too many requests",
    "429",
    "service unavailable",
    "bad gateway",
    "gateway timeout",
    "502",
    "503",
    "504",
)


def is_retryable_llm_error(exc: BaseException) -> bool:
    """Return True when exc looks like a transient transport or provider failure."""
    if isinstance(exc, TimeoutError | asyncio.TimeoutError):
        return True
    err_str = str(exc).lower()
    return any(keyword in err_str for keyword in RETRYABLE_ERROR_KEYWORDS)


async def retry_transient_async[
    T
](
    operation: Callable[[], Awaitable[T]],
    *,
    operation_name: str,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay: float = DEFAULT_BASE_DELAY,
    max_delay: float = DEFAULT_MAX_DELAY,
    jitter_factor: float = DEFAULT_JITTER_FACTOR,
    log_context: dict[str, object] | None = None,
) -> T:
    """Run an async operation with exponential backoff + jitter on transient errors."""
    ctx = dict(log_context or {})
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            result = await operation()
            if attempt > 0:
                logger.info(
                    f"{operation_name}_retry_succeeded",
                    attempt=attempt + 1,
                    recovery_after_retries=attempt,
                    **ctx,
                )
            return result
        except Exception as exc:
            last_exc = exc
            retryable = is_retryable_llm_error(exc)
            if not retryable or attempt == max_retries - 1:
                logger.error(
                    f"{operation_name}_failed",
                    attempt=attempt + 1,
                    max_retries=max_retries,
                    error=str(exc),
                    error_type=type(exc).__name__,
                    is_retryable=retryable,
                    **ctx,
                )
                raise
            base_wait = min(base_delay * (2**attempt), max_delay)
            jitter = random.uniform(0, jitter_factor * base_wait)
            delay = base_wait + jitter
            logger.warning(
                f"{operation_name}_retry_scheduled",
                attempt=attempt + 1,
                max_retries=max_retries,
                remaining_attempts=max_retries - attempt - 1,
                error=str(exc),
                error_type=type(exc).__name__,
                retry_delay_seconds=round(delay, 2),
                **ctx,
            )
            await asyncio.sleep(delay)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"{operation_name} failed without capturing an exception")
