"""
Valuation data importers — load Transfermarkt / CIES / KPMG values from CSV/Excel.

These valuation sources do NOT expose public REST APIs (Transfermarkt is behind
AWS CAPTCHA; CIES/Football Benchmark/KPMG are commercial reports). Their data is
imported from CSV/Excel exports.

Player matching order:
  1. transfermarkt player id (tm_id column) → player_external_ids
  2. Chinese name (name_zh) exact match
  3. normalized English name (names_match)
  4. birth date / nationality disambiguation

Run:  python -m etl.importers --file values.csv --provider TM
"""

import argparse
import csv
from datetime import date

from sqlalchemy import select

from db import models
from db.connection import get_session
from etl.normalize import names_match


# ── resolution helpers ───────────────────────────────────────────────────────
def _resolve_by_tm_id(session, tm_id: str):
    ext = session.execute(
        select(models.PlayerIdentityMap).where(
            models.PlayerIdentityMap.provider == "transfermarkt",
            models.PlayerIdentityMap.provider_player_id == str(tm_id),
        )
    ).scalar_one_or_none()
    return ext.player_id if ext else None


def _resolve_by_zh(session, name_zh: str):
    p = session.execute(
        select(models.Player).where(models.Player.name_zh == name_zh.strip())
    ).scalars().first()
    return p.id if p else None


def _resolve_by_name(session, name: str, date_of_birth=None, nationality=None):
    """Match by normalized name, disambiguating with birth date / nationality."""
    rows = session.execute(
        select(models.Player.id, models.Player.full_name,
               models.Player.date_of_birth, models.Player.nationality)
    ).all()
    matches = [r for r in rows if names_match(r.full_name, name)]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0].id
    if date_of_birth:
        for m in matches:
            if m.date_of_birth and str(m.date_of_birth)[:10] == str(date_of_birth)[:10]:
                return m.id
    if nationality:
        for m in matches:
            if m.nationality and m.nationality.lower() == str(nationality).lower():
                return m.id
    return matches[0].id


def resolve_player(session, row: dict, tm_id_column: str = None) -> int | None:
    """Resolve a CSV row to an internal player id."""
    # 1. transfermarkt id
    if tm_id_column and row.get(tm_id_column):
        pid = _resolve_by_tm_id(session, row[tm_id_column])
        if pid:
            return pid
    # 2. Chinese name
    zh = row.get("name_zh") or row.get("中文名")
    if zh:
        pid = _resolve_by_zh(session, zh)
        if pid:
            return pid
    # 3. English name
    name = row.get("player_name") or row.get("name") or row.get("球员")
    if name:
        pid = _resolve_by_name(
            session, name,
            date_of_birth=row.get("birth_date") or row.get("date_of_birth"),
            nationality=row.get("nationality"),
        )
        if pid:
            return pid
    return None


# ── value parsing ────────────────────────────────────────────────────────────
def parse_value_eur(row: dict) -> float | None:
    """Parse a monetary value from various column names / formats (e.g. '50M')."""
    for col in ["value_eur", "value", "market_value", "transfer_value", "估值", "身价"]:
        raw = row.get(col)
        if raw is None or raw == "":
            continue
        try:
            return float(raw)
        except (ValueError, TypeError):
            pass
        # "50M" / "50m" / "€50m" → 50_000_000
        s = str(raw).replace("€", "").replace("£", "").replace("$", "").strip()
        try:
            num = float(s.rstrip("mM"))
            return num * 1_000_000
        except ValueError:
            pass
        try:
            num = float(s.rstrip("kK"))
            return num * 1_000
        except ValueError:
            pass
    return None


# ── main import ──────────────────────────────────────────────────────────────
def import_market_values_csv(
    path: str,
    provider: str,
    valuation_type: str = "market_value",
    tm_id_column: str = "tm_id",
) -> dict:
    """Import a CSV of market values. Returns {imported, skipped, no_match}."""
    stats = {"imported": 0, "skipped": 0, "no_match": 0}

    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        with get_session() as session:
            for row in reader:
                player_id = resolve_player(session, row, tm_id_column=tm_id_column)
                if not player_id:
                    stats["no_match"] += 1
                    print(f"  [no match] {row.get('player_name') or row.get('name_zh') or row}")
                    continue

                value = parse_value_eur(row)
                if value is None:
                    stats["skipped"] += 1
                    continue

                val_date_str = row.get("valuation_date") or row.get("date") or str(date.today())
                try:
                    val_date = date.fromisoformat(val_date_str)
                except ValueError:
                    val_date = date.today()

                existing = session.execute(
                    select(models.PlayerMarketValue).where(
                        models.PlayerMarketValue.player_id == player_id,
                        models.PlayerMarketValue.valuation_date == val_date,
                        models.PlayerMarketValue.provider == provider.upper(),
                        models.PlayerMarketValue.valuation_type == valuation_type,
                    )
                ).scalar_one_or_none()

                if existing:
                    existing.value_eur = value
                else:
                    session.add(models.PlayerMarketValue(
                        player_id=player_id,
                        valuation_date=val_date,
                        provider=provider.upper(),
                        valuation_type=valuation_type,
                        value_eur=value,
                        currency=row.get("currency", "EUR"),
                        source_url=row.get("source_url"),
                    ))
                stats["imported"] += 1

    return stats


def main():
    parser = argparse.ArgumentParser(description="Import market valuations from CSV.")
    parser.add_argument("--file", required=True, help="Path to CSV file")
    parser.add_argument("--provider", required=True,
                        help="Valuation provider: TM / CIES / KPMG / Football Benchmark")
    parser.add_argument("--type", default="market_value",
                        help="Valuation type (default: market_value)")
    parser.add_argument("--tm-id-column", default="tm_id",
                        help="Column name holding the Transfermarkt player id (default: tm_id)")
    args = parser.parse_args()

    stats = import_market_values_csv(
        args.file, args.provider, args.type, args.tm_id_column
    )
    print(f"\nImport complete: {stats}")


if __name__ == "__main__":
    main()
