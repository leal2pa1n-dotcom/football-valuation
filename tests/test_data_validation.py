"""
Phase 15/D — data validation edge cases (spec §32): zero minutes, small sample,
malformed values, out-of-range percentages.
"""

import unittest

from rating.normalization import per90, percentile_rank
from providers.mapper import validate_value


class TestDataValidation(unittest.TestCase):
    # ── per-90 ────────────────────────────────────────────────────────────────
    def test_per90_zero_minutes_is_none(self):
        self.assertIsNone(per90(10, 0))
        self.assertIsNone(per90(10, None))

    def test_per90_negative_minutes_is_none(self):
        self.assertIsNone(per90(10, -5))

    def test_per90_normal(self):
        self.assertEqual(per90(2, 90), 2.0)

    # ── percentile ────────────────────────────────────────────────────────────
    def test_percentile_missing_value_is_none(self):
        self.assertIsNone(percentile_rank(None, [10, 20]))

    def test_percentile_empty_population_is_none(self):
        self.assertIsNone(percentile_rank(5, []))

    def test_percentile_single_sample_is_50(self):
        # mid-rank of a single value is the median (50)
        self.assertEqual(percentile_rank(5, [5]), 50.0)

    def test_percentile_monotonic(self):
        # higher value → higher percentile (mid-rank: max of 3 → 83.33, min → 16.67)
        self.assertAlmostEqual(percentile_rank(20, [5, 10, 20]), 83.33, places=1)
        self.assertAlmostEqual(percentile_rank(5, [5, 10, 20]), 16.67, places=1)
        self.assertGreater(percentile_rank(20, [5, 10, 20]), percentile_rank(10, [5, 10, 20]))

    # ── value validation ──────────────────────────────────────────────────────
    def test_validate_negative(self):
        ok, reason = validate_value("goals", -1)
        self.assertFalse(ok)
        self.assertEqual(reason, "negative")

    def test_validate_pct_over_100(self):
        ok, reason = validate_value("pass_completion_pct", 150)
        self.assertFalse(ok)

    def test_validate_null(self):
        ok, _ = validate_value("goals", None)
        self.assertFalse(ok)

    def test_validate_valid(self):
        ok, _ = validate_value("goals", 15)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
