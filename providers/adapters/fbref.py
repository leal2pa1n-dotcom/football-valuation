"""
FBref provider adapter (static CSV import).

FBref is Cloudflare-gated for bots, so it is ingested from manually-exported
CSV files (data/fbref/{shooting,passing,defense,possession,misc}.csv). This is
the same static-import path the spec prescribes for FBref (Bootstrap/Recovery),
NOT a production live feed.

`fetch` reads the local CSVs; `parse` maps FBref's abbreviated column names to
canonical metrics.
"""

import csv
import os

from providers.base import CanonicalMetric, FootballDataProvider, RawSnapshot

DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data", "fbref",
)

# filename → {CSV column (= canonical metric_name): (canonical metric_name, is_pct)}
# The scraper (etl/fbref_scraper.py) writes canonical names directly. Reflects
# the actual 2025-2026 FBref schema: recoveries / aerial_duels_won are gone from
# the misc table, and progressive passes/carries counts became distance (PrgDist).
FILE_COLUMN_MAPS = {
    "shooting": {"shots": ("shots", False), "shots_on_target": ("shots_on_target", False)},
    "passing": {"pass_completion_pct": ("pass_completion_pct", True),
                "passes_into_final_third": ("passes_into_final_third", False),
                "progressive_pass_distance": ("progressive_pass_distance", False)},
    "defense": {"tackles": ("tackles", False), "interceptions": ("interceptions", False),
                "blocks": ("blocks", False), "clearances": ("clearances", False)},
    "possession": {"take_ons": ("take_ons", False), "take_on_attempts": ("take_on_attempts", False),
                   "carries_into_final_third": ("carries_into_final_third", False),
                   "progressive_carry_distance": ("progressive_carry_distance", False)},
}
TABLE_FILES = ["shooting", "passing", "defense", "possession"]


def _to_float(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class FbrefProvider(FootballDataProvider):
    name = "fbref"
    priority = 1
    type = "html_csv"
    base_url = "https://fbref.com"
    supported_metrics = sorted({m for mp in FILE_COLUMN_MAPS.values() for m, _ in mp.values()})
    supported_competitions = ["Premier League"]

    def __init__(self):
        pass

    def get_available_competitions(self) -> list[dict]:
        return [{"id": 9, "name": "Premier League", "country": "England"}]

    def get_available_seasons(self, competition: dict) -> list[dict]:
        return [{"id": None, "label": "2025/26", "start_year": 2025, "end_year": 2026}]

    def fetch(self, competition: dict, season: dict, dataset: str | None = None) -> RawSnapshot:
        payload = {}
        n_rows = 0
        for table in TABLE_FILES:
            path = os.path.join(DATA_DIR, f"{table}.csv")
            if not os.path.exists(path):
                continue
            with open(path, "r", encoding="utf-8-sig") as f:
                reader = csv.reader(f)
                header = next(reader)
                rows = [r for r in reader if r]
                payload[table] = {"header": header, "rows": rows}
                n_rows += len(rows)
        return RawSnapshot(
            provider=self.name,
            competition=competition.get("name") if competition else None,
            season=season.get("label") if season else None,
            dataset=dataset,
            row_count=n_rows,
            raw_payload=payload,
            parser_version="v1.0",
        )

    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]:
        out: list[CanonicalMetric] = []
        for table, data in raw.raw_payload.items():
            col_map = FILE_COLUMN_MAPS.get(table, {})
            header = data["header"]
            # index of "Player" column and target columns (first occurrence)
            name_idx = next((i for i, h in enumerate(header) if h.strip() == "Player"), None)
            col_idx = {}
            for i, h in enumerate(header):
                h = h.strip()
                if h in col_map and h not in col_idx:
                    col_idx[h] = i

            for row in data["rows"]:
                if name_idx is None or name_idx >= len(row):
                    continue
                name = row[name_idx].strip()
                if not name:
                    continue
                for fbref_col, idx in col_idx.items():
                    if idx >= len(row):
                        continue
                    metric_name, _is_pct = col_map[fbref_col]
                    v = _to_float(row[idx])
                    if v is None:
                        continue
                    out.append(CanonicalMetric(
                        metric_name=metric_name, value=v,
                        source_provider=self.name, source_type="DIRECT",
                        player_name=name,
                    ))
        return out
