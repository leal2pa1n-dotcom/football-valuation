"""
Phase 15/D — API tests (fastapi.testclient against the running PostgreSQL).
Covers happy paths, 404s, and filter/sort params across the main endpoints.
"""

import unittest

from fastapi.testclient import TestClient

from api.main import app


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_root_serves_html(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers["content-type"])

    def test_health(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "healthy")

    def test_ratings_list_has_new_fields(self):
        r = self.client.get("/ratings?limit=5")
        self.assertEqual(r.status_code, 200)
        rows = r.json()
        self.assertGreater(len(rows), 0)
        for field in ("overall_score", "ability_score", "potential_score",
                      "club", "age", "goals", "is_formal"):
            self.assertIn(field, rows[0])

    def test_ratings_sort_by_goals(self):
        r = self.client.get("/ratings?limit=50&sort_by=goals")
        self.assertEqual(r.status_code, 200)
        goals = [p["goals"] for p in r.json() if p["goals"] is not None]
        self.assertEqual(goals, sorted(goals, reverse=True))

    def test_ratings_filter_position(self):
        r = self.client.get("/ratings?position=GK&limit=20")
        self.assertEqual(r.status_code, 200)
        for p in r.json():
            self.assertEqual(p["position"], "GK")

    def test_ratings_filter_club(self):
        r = self.client.get("/ratings?club=Arsenal&limit=20")
        self.assertEqual(r.status_code, 200)
        for p in r.json():
            self.assertEqual(p["club"], "Arsenal")

    def test_player_not_found(self):
        r = self.client.get("/players/99999999")
        self.assertEqual(r.status_code, 404)

    def test_player_radar(self):
        r = self.client.get("/players/2636/radar")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("dimensions", body)
        self.assertIn("data_coverage", body)

    def test_player_metrics(self):
        r = self.client.get("/players/2636/metrics")
        self.assertEqual(r.status_code, 200)
        self.assertIn("metrics", r.json())

    def test_player_sources(self):
        r = self.client.get("/players/2636/sources")
        self.assertEqual(r.status_code, 200)
        self.assertIn("sources", r.json())

    def test_player_history(self):
        r = self.client.get("/players/2636/history")
        self.assertEqual(r.status_code, 200)
        self.assertIn("history", r.json())

    def test_player_attributes_fm(self):
        r = self.client.get("/players/2636/attributes/fm")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("normalized", body[0])

    def test_providers_health(self):
        r = self.client.get("/providers/health")
        self.assertEqual(r.status_code, 200)
        self.assertIn("summary", r.json())


if __name__ == "__main__":
    unittest.main()
