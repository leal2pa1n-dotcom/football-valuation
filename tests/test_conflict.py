"""
Phase 15 — Source-conflict detection (CanonicalMapper, spec §24).
"""

import unittest

from providers.mapper import CanonicalMapper


class TestConflictDetection(unittest.TestCase):
    def setUp(self):
        self.mapper = CanonicalMapper(relative_threshold=0.25, absolute_floor=1.0)

    def test_large_relative_spread_is_conflict(self):
        # FPL recoveries ≈ 2× FBref — a semantic conflict, not noise.
        self.assertTrue(self.mapper._is_conflict("recoveries", 50.0, {"fpl": 100.0, "fbref": 50.0}))

    def test_small_absolute_spread_is_not_conflict(self):
        self.assertFalse(self.mapper._is_conflict("goals", 0.5, {"fpl": 10.0, "fbref": 10.5}))

    def test_single_source_is_not_conflict(self):
        self.assertFalse(self.mapper._is_conflict("goals", 0.0, {"fpl": 10.0}))

    def test_small_relative_spread_on_large_values_is_not_conflict(self):
        # 100 vs 105 is 5% relative spread → below 25% threshold.
        self.assertFalse(self.mapper._is_conflict("xg", 5.0, {"fpl": 100.0, "fbref": 105.0}))


if __name__ == "__main__":
    unittest.main()
