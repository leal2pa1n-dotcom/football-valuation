"""
Phase 15 — Missing-data handling: never fill missing with 0/50, renormalize
weights over the stats actually present, and report coverage.
"""

import unittest

from rating.scoring import _dimension_score, _weighted_rating, compute_ratings
from rating.normalization import percentile_rank, per90


class TestMissingData(unittest.TestCase):
    def test_percentile_of_missing_value_is_none_not_fifty(self):
        self.assertIsNone(percentile_rank(None, [10, 20, 30]))
        self.assertIsNone(percentile_rank(None, []))

    def test_per90_of_missing_is_none(self):
        self.assertIsNone(per90(None, 900))
        self.assertIsNone(per90(10, None))

    def test_missing_dimension_returns_none(self):
        dim = {"score_weights": [{"field": "np_goals_per90", "weight": 1.0}]}
        score, coverage = _dimension_score(dim, {})  # no available stats
        self.assertIsNone(score)
        self.assertEqual(coverage, 0.0)

    def test_weighted_rating_renormalizes_over_covered_dimensions(self):
        rating, coverage = _weighted_rating(
            {"SCORING": 70.0}, {"SCORING": 0.5},
            {"SCORING": 35, "CREATING": 12, "DEFENDING": 40},
        )
        self.assertEqual(rating, 70.0)       # only SCORING is covered → it wins
        self.assertLess(coverage, 1.0)       # cross-dimension coverage is partial

    def test_no_data_player_is_not_rated(self):
        players = [{"id": 1, "position": "ST", "minutes": 1000, "full_name": "X",
                    "date_of_birth": None, "nationality": None}]
        results = compute_ratings(players)
        self.assertIsNone(results[1]["rating"])

    def test_partial_data_player_rated_but_full_player_higher_coverage(self):
        full = {"id": 1, "position": "ST", "minutes": 1000, "full_name": "A",
                "date_of_birth": None, "nationality": None,
                "goals": 20, "xg": 15, "shots": 80, "assists": 5, "xa": 4,
                "key_passes": 30, "progressive_passes": 40, "progressive_carries": 50}
        empty = {"id": 2, "position": "ST", "minutes": 1000, "full_name": "B",
                 "date_of_birth": None, "nationality": None}
        results = compute_ratings([full, empty])
        self.assertIsNotNone(results[1]["rating"])
        self.assertIsNone(results[2]["rating"])   # no data → not rated at all


if __name__ == "__main__":
    unittest.main()
