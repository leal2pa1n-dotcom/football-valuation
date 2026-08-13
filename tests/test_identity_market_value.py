"""
Phase 15 — Identity resolution + the standalone market-value & ability models.
"""

import unittest

from etl.normalize import names_match, name_match_confidence
from rating.market_value import (
    compute_market_value, base_value, contract_multiplier, international_multiplier,
    minutes_multiplier, club_level_multiplier,
)
from rating.ability import (
    normalize_ca, normalize_sofifa, game_ability_score, game_potential_score,
    ability_rating, potential_rating, normalize_fm_attribute, min_coverage,
)


class TestIdentityResolution(unittest.TestCase):
    def test_names_match_full_vs_last(self):
        self.assertTrue(names_match("Erling Haaland", "Haaland"))

    def test_names_match_ordered_subset(self):
        self.assertTrue(names_match("David Raya", "David Raya Martín"))

    def test_names_do_not_match_different_people(self):
        self.assertFalse(names_match("David Silva", "Bernardo Silva"))

    def test_confidence_higher_for_exact(self):
        self.assertGreater(
            name_match_confidence("Erling Haaland", "Erling Haaland"),
            name_match_confidence("Erling Haaland", "Haaland"),
        )


class TestAbilityModel(unittest.TestCase):
    def test_normalize_ca(self):
        self.assertEqual(normalize_ca(200), 100.0)
        self.assertEqual(normalize_ca(100), 50.0)
        self.assertIsNone(normalize_ca(None))
        self.assertIsNone(normalize_ca(0))

    def test_normalize_sofifa(self):
        self.assertEqual(normalize_sofifa(99), 100.0)
        self.assertAlmostEqual(normalize_sofifa(88), 88.89, places=1)

    def test_ability_blends_fm_and_sofifa_weighted(self):
        # FM 0.6 / Sofifa 0.4 (A3)
        a = game_ability_score(fm_ca=180, sofifa_overall=90)
        self.assertAlmostEqual(a, 90.0 * 0.6 + 90.91 * 0.4, places=1)

    def test_min_coverage_threshold(self):
        self.assertEqual(min_coverage(), 0.6)

    def test_potential_from_fm_only(self):
        self.assertEqual(game_potential_score(fm_pa=200), 100.0)

    def test_ability_rating_blends_performance(self):
        self.assertEqual(ability_rating(70.0, None), 70.0)
        self.assertEqual(ability_rating(None, 90.0), 90.0)
        self.assertAlmostEqual(ability_rating(70.0, 90.0), 80.0, places=1)

    def test_potential_rating_age_curve(self):
        young = potential_rating(88.0, 65.0, 20)
        old = potential_rating(88.0, 65.0, 31)
        self.assertGreater(young, old)

    def test_normalize_fm_attribute(self):
        # spec §17: (raw - 1) / 19 * 100
        self.assertEqual(normalize_fm_attribute(20), 100.0)
        self.assertEqual(normalize_fm_attribute(1), 0.0)
        self.assertAlmostEqual(normalize_fm_attribute(10), 47.4, places=1)
        self.assertIsNone(normalize_fm_attribute(None))


class TestMarketValueModel(unittest.TestCase):
    def test_contract_multiplier_short_vs_long(self):
        self.assertLess(contract_multiplier(0), contract_multiplier(5))
        self.assertEqual(contract_multiplier(None), 1.0)

    def test_international_multiplier_elite_vs_minnow(self):
        self.assertGreater(international_multiplier("Brazil"), international_multiplier("San Marino"))
        self.assertEqual(international_multiplier(None), 1.0)

    def test_market_value_uses_all_factors(self):
        short = compute_market_value({"rating": 80, "age": 24, "league": "Premier League",
                                      "position": "ST", "contract_years": 0, "nationality": "Brazil"})
        long = compute_market_value({"rating": 80, "age": 24, "league": "Premier League",
                                     "position": "ST", "contract_years": 5, "nationality": "Brazil"})
        self.assertLess(short["market_value_eur"], long["market_value_eur"])

    def test_base_value_monotonic_in_rating(self):
        self.assertLess(base_value(50), base_value(80))

    def test_market_value_uses_ability_potential(self):
        perf_only = compute_market_value({"rating": 80, "age": 24, "position": "ST"})
        with_ability = compute_market_value({"rating": 80, "ability": 90, "potential": 92,
                                             "age": 24, "position": "ST"})
        self.assertGreater(with_ability["market_value_eur"], perf_only["market_value_eur"])

    def test_minutes_multiplier(self):
        self.assertLess(minutes_multiplier(400), minutes_multiplier(2500))
        self.assertEqual(minutes_multiplier(None), 1.0)

    def test_club_level_multiplier(self):
        self.assertGreater(club_level_multiplier("Man City"), club_level_multiplier("Bournemouth"))
        self.assertEqual(club_level_multiplier(None), 1.0)


if __name__ == "__main__":
    unittest.main()
