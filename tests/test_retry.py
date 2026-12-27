from __future__ import annotations

import unittest

from scraper.models import RetryPolicy
from scraper.retry import retry


class RetryTests(unittest.TestCase):
    def test_retries_until_success(self) -> None:
        attempts = {"count": 0}

        def flaky_operation() -> str:
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise ValueError("temporary failure")
            return "ok"

        result = retry(
            flaky_operation,
            policy=RetryPolicy(
                attempts=3,
                initial_backoff_seconds=0.0,
                backoff_multiplier=1.0,
                max_backoff_seconds=0.0,
            ),
            operation_name="flaky operation",
            retry_exceptions=(ValueError,),
        )

        self.assertEqual(result, "ok")
        self.assertEqual(attempts["count"], 3)


if __name__ == "__main__":
    unittest.main()
