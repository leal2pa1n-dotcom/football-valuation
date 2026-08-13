"""
Phase 15 — Recovery: the pipeline survives a transient source failure (retry +
cooldown), and metric resolution falls back to the next source in the priority
chain instead of halting.
"""

import unittest
from unittest.mock import patch

import httpx

from providers.ratelimiter import RateLimiter
from providers.mapper import source_chain, validate_value, DEFAULT_CHAIN


class TestRecovery(unittest.TestCase):
    def test_ratelimiter_retries_then_recovers(self):
        rl = RateLimiter(default_min_interval=0, default_max_retries=2, default_cooldown=0.01)
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise httpx.ConnectError("transient network error")
            return "ok"

        with patch("time.sleep", return_value=None):
            result = rl.call("test", flaky)
        self.assertEqual(result, "ok")
        self.assertEqual(len(calls), 3)  # initial + 2 retries

    def test_ratelimiter_enters_cooldown_on_persistent_failure(self):
        rl = RateLimiter(default_min_interval=0, default_max_retries=1, default_cooldown=30.0)

        def always_fail():
            raise httpx.HTTPError("boom")

        with patch("time.sleep", return_value=None):
            with self.assertRaises(httpx.HTTPError):
                rl.call("test", always_fail)
        self.assertIn("test", rl._cooldown_until)  # marked for cooldown

    def test_unknown_metric_falls_back_to_default_chain(self):
        chain = source_chain("not_a_real_metric")
        self.assertTrue(chain)
        self.assertIn("fpl", chain)
        # only stat providers, never game-ability models
        self.assertNotIn("fm", chain)
        self.assertNotIn("sofifa", chain)

    def test_recoveries_chain_prefers_fpl(self):
        chain = source_chain("recoveries")
        self.assertEqual(chain[0], "fpl")

    def test_invalid_values_are_dropped_so_next_source_wins(self):
        ok, _ = validate_value("goals", -3)             # negative → invalid
        self.assertFalse(ok)
        ok, _ = validate_value("pass_completion_pct", 150)  # >100 pct → invalid
        self.assertFalse(ok)
        ok, _ = validate_value("goals", 15)              # valid
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
