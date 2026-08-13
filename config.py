"""
Configuration for the football player valuation database.
All secrets come from environment variables (see .env.example).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from project root
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


# ── Database ────────────────────────────────────────────────────────────────
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "football_valuation")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "postgres")

# SQLAlchemy connection URL
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql+psycopg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}",
)

# ── Data sources ────────────────────────────────────────────────────────────
API_FOOTBALL_KEY = os.getenv("API_FOOTBALL_KEY", "")
API_FOOTBALL_BASE = "https://v3.football.api-sports.io"
API_FOOTBALL_HOST = "v3.football.api-sports.io"

SPORTMONKS_API_TOKEN = os.getenv("SPORTMONKS_API_TOKEN", "")

FOOTBALL_DATA_TOKEN = os.getenv("FOOTBALL_DATA_TOKEN", "")

# DeepSeek V4 (LLM valuation)
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
# Model: "deepseek-v4-pro" (higher capability, thinks by default) or
# "deepseek-v4-flash" (faster/cheaper). The legacy deepseek-chat /
# deepseek-reasoner names were deprecated on 2026-07-24.
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
# Thinking mode: "disabled" (recommended for JSON valuation), "enabled", or
# "default" (leave unset — model default).
DEEPSEEK_THINKING = os.getenv("DEEPSEEK_THINKING", "disabled")

# Premier League identifiers (API-Football league IDs)
PREMIER_LEAGUE_ID = 39          # API-Football league id for Premier League
DEFAULT_SEASON = "2025"         # API-Football season format (start year)

# ── Scheduler ────────────────────────────────────────────────────────────────
# Daily update time (24h format, local time)
DAILY_UPDATE_HOUR = int(os.getenv("DAILY_UPDATE_HOUR", "6"))
DAILY_UPDATE_MINUTE = int(os.getenv("DAILY_UPDATE_MINUTE", "15"))

# ── API ──────────────────────────────────────────────────────────────────────
API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8000"))
