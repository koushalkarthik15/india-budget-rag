"""Retry primitives shared by crawl and download stages."""

from __future__ import annotations

import logging
import time
from typing import Callable, TypeVar

from scraper.models import RetryPolicy

T = TypeVar("T")


class RetryableHttpError(RuntimeError):
    """Raised when an HTTP status should trigger a retry."""


def retry(
    operation: Callable[[], T],
    *,
    policy: RetryPolicy,
    operation_name: str,
    retry_exceptions: tuple[type[BaseException], ...],
    logger: logging.Logger | None = None,
) -> T:
    """Retry an operation with exponential backoff."""

    delay = max(0.0, policy.initial_backoff_seconds)
    last_error: BaseException | None = None

    for attempt in range(1, policy.attempts + 1):
        try:
            return operation()
        except retry_exceptions as exc:
            last_error = exc
            if attempt >= policy.attempts:
                raise

            if logger:
                logger.warning(
                    "%s failed on attempt %s/%s: %s. Retrying in %.2fs.",
                    operation_name,
                    attempt,
                    policy.attempts,
                    exc,
                    delay,
                )

            time.sleep(delay)
            delay = min(
                max(delay * policy.backoff_multiplier, policy.initial_backoff_seconds),
                policy.max_backoff_seconds,
            )

    assert last_error is not None
    raise last_error
