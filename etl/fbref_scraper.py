"""
FBref live scraper (Cloudflare bypass via ruyipage / Firefox).

Replaces the manual CSV-export step: drives a real Firefox with a smart
fingerprint + webdriver-hide preload, passes the Cloudflare managed challenge,
then parses the per-player stat tables into the CSVs `data/fbref/*.csv` that
`providers.adapters.fbref.FbrefProvider` ingests.

Run:
    python -m etl.fbref_scraper --season "2025-2026"

Note: ruyipage drives Firefox over WebDriver BiDi; the challenge is passed once
per browser session, after which subsequent FBref pages load directly.
"""

from __future__ import annotations

import argparse
import csv
import os
import time

import ruyipage

DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fbref"
)

BASE = "https://fbref.com/en/comps/9"

# table → (url slug, {FBref data-stat → canonical metric name})
# Reflects the actual 2025-2026 FBref schema (recon 2026-08-13):
#   - recoveries / aerial_duels_won are NO LONGER in the misc table
#   - progressive passes/carries counts (PrgP/PrgC) became distance (PrgDist)
TABLE_SPECS = {
    "shooting": (
        "shooting", {
            "shots": "shots",
            "shots_on_target": "shots_on_target",
        },
    ),
    "passing": (
        "passing", {
            "passes_pct": "pass_completion_pct",
            "passes_into_final_third": "passes_into_final_third",
            "passes_progressive_distance": "progressive_pass_distance",
        },
    ),
    "defense": (
        "defense", {
            "tackles": "tackles",
            "interceptions": "interceptions",
            "blocks": "blocks",
            "clearances": "clearances",
        },
    ),
    "possession": (
        "possession", {
            "take_ons_won": "take_ons",           # Succ = successful take-ons
            "take_ons": "take_on_attempts",       # Att = take-on attempts
            "carries_into_final_third": "carries_into_final_third",
            "carries_progressive_distance": "progressive_carry_distance",
        },
    ),
}


def launch_page() -> ruyipage.FirefoxPage:
    opts = ruyipage.FirefoxOptions()
    opts.set_browser_path(r"C:/Program Files/Mozilla Firefox/firefox.exe")
    ctx = opts.smart_fingerprint(require_country="CN", geo_timeout=6, geo_retries=1)
    page = ruyipage.FirefoxPage(opts)
    ctx.apply_emulation(page)
    # Hide navigator.webdriver before any navigation (the one flag that
    # otherwise makes the Cloudflare challenge loop forever).
    page.add_preload_script(r"""() => {
      try { Object.defineProperty(Navigator.prototype, 'webdriver', {get: () => false}); } catch (e) {}
    }""")
    return page


def _js(page, fn: str):
    return page.run_js("(function(){ %s })()" % fn)


def _wait_table(page, table_id: str, timeout: int = 90) -> bool:
    for _ in range(int(timeout / 4)):
        if _js(page, "return !!document.getElementById(%s)" % repr(table_id)):
            return True
        time.sleep(4)
    return False


def _extract_rows(page, table_id: str, columns: dict) -> list[list[str]]:
    """Return [[player, ...values...], ...] for the target data-stat columns."""
    stats = list(columns.keys())
    stats_json = repr(stats)
    rows = _js(page, (
        "var t=document.getElementById(%s);"
        "var stats=%s;"
        "var out=[];"
        "Array.from(t.querySelectorAll('tbody tr')).forEach(function(r){"
        "  var nameEl=r.querySelector('th[data-stat=player]');"
        "  if(!nameEl) return;"
        "  var row=[nameEl.innerText.trim()];"
        "  stats.forEach(function(s){"
        "    var td=r.querySelector('td[data-stat=\"'+s+'\"]');"
        "    row.push(td ? td.innerText.trim() : '');"
        "  });"
        "  out.push(row);"
        "});"
        "return out;"
    ) % (repr(table_id), stats_json))
    return rows or []


def scrape_season(season: str = "2025-2026", out_dir: str = DATA_DIR) -> dict:
    """Scrape the FBref stat tables for a season into data/fbref/*.csv.

    Returns {table: row_count}.
    """
    os.makedirs(out_dir, exist_ok=True)
    page = launch_page()
    result = {}
    try:
        for name, (slug, columns) in TABLE_SPECS.items():
            url = f"{BASE}/{season}/{slug}/{season}-Premier-League-{slug.capitalize()}"
            page.get(url, timeout=60)
            table_id = f"stats_{name}"
            if not _wait_table(page, table_id):
                print(f"[skip] {name}: table {table_id} not found")
                continue
            rows = _extract_rows(page, table_id, columns)
            path = os.path.join(out_dir, f"{name}.csv")
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["Player"] + list(columns.values()))
                w.writerows(rows)
            result[name] = len(rows)
            print(f"[ok] {name}: {len(rows)} rows -> {path}")
    finally:
        page.quit()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape FBref stat tables to CSV.")
    parser.add_argument("--season", default="2025-2026")
    args = parser.parse_args()
    scrape_season(args.season)
