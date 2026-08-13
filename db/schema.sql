-- ============================================================================
-- Football Player Valuation Database — PostgreSQL schema
-- A sustainable player valuation database (not just scraped site data).
--
-- Design principles:
--   1. players have an INTERNAL surrogate key (never key by name)
--   2. external IDs live in player_identity_map (per provider)
--   3. market values are (player, date, provider, type) — never a single field
--   4. club membership is a history table (player_club_history)
--   5. real transfers are separate from market valuations (transfers)
-- ============================================================================

BEGIN;

-- ── competitions ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS competitions (
    id              BIGSERIAL PRIMARY KEY,
    name            VARCHAR(150) NOT NULL,
    short_name      VARCHAR(80),
    country         VARCHAR(80),
    type            VARCHAR(50),           -- league / cup / international
    logo_url        TEXT,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (name, country)
);

-- ── clubs ───────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS clubs (
    id              BIGSERIAL PRIMARY KEY,
    name            VARCHAR(150) NOT NULL,
    short_name      VARCHAR(80),
    country         VARCHAR(80),
    founded_year    INTEGER,
    stadium         VARCHAR(150),
    logo_url        TEXT,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (name, country)
);

-- ── club_external_ids ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS club_external_ids (
    id                  BIGSERIAL PRIMARY KEY,
    club_id             BIGINT NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
    provider            VARCHAR(50) NOT NULL,      -- api_football / opta / tm ...
    provider_club_id    VARCHAR(100) NOT NULL,
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (provider, provider_club_id)
);
CREATE INDEX IF NOT EXISTS idx_club_ext_club ON club_external_ids(club_id);

-- ── players ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS players (
    id              BIGSERIAL PRIMARY KEY,
    full_name       VARCHAR(150) NOT NULL,
    name_zh         VARCHAR(100),       -- common Simplified Chinese name (简中常用名)
    first_name      VARCHAR(80),
    last_name       VARCHAR(80),
    date_of_birth   DATE,
    nationality     VARCHAR(80),
    position        VARCHAR(50),
    preferred_foot  VARCHAR(20),
    height_cm       INTEGER,
    photo_url       TEXT,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_players_name ON players(full_name);
CREATE INDEX IF NOT EXISTS idx_players_nationality ON players(nationality);

-- ── player_identity_map ─────────────────────────────────────────────────────
-- Maps a player to their IDs across providers (API-Football, Opta, Wyscout,
-- Sofascore, Transfermarkt, CIES ...). Never mix provider IDs into `players`.
CREATE TABLE IF NOT EXISTS player_identity_map (
    id                  BIGSERIAL PRIMARY KEY,
    player_id           BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    provider            VARCHAR(50) NOT NULL,
    provider_player_id  VARCHAR(100) NOT NULL,
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (provider, provider_player_id)
);
CREATE INDEX IF NOT EXISTS idx_player_ext_player ON player_identity_map(player_id);
CREATE INDEX IF NOT EXISTS idx_player_ext_provider ON player_identity_map(provider, provider_player_id);

-- ── player_club_history ─────────────────────────────────────────────────────
-- Tracks WHERE a player was at any point in time (contract membership).
CREATE TABLE IF NOT EXISTS player_club_history (
    id              BIGSERIAL PRIMARY KEY,
    player_id       BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    club_id         BIGINT NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
    start_date      DATE,
    end_date        DATE,
    contract_start  DATE,
    contract_end    DATE,
    shirt_number    INTEGER,
    is_current      BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_pch_player ON player_club_history(player_id);
CREATE INDEX IF NOT EXISTS idx_pch_club ON player_club_history(club_id);
CREATE INDEX IF NOT EXISTS idx_pch_current ON player_club_history(is_current) WHERE is_current;

-- ── player_market_values ────────────────────────────────────────────────────
-- The core valuation table. One row per (player, date, provider, type).
-- providers: TM (Transfermarkt), CIES, KPMG, Football Benchmark, MODEL
-- types:    market_value, transfer_value, player_valuation, estimated_value
CREATE TABLE IF NOT EXISTS player_market_values (
    id              BIGSERIAL PRIMARY KEY,
    player_id       BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    valuation_date  DATE NOT NULL,
    provider        VARCHAR(50) NOT NULL,
    valuation_type  VARCHAR(50) NOT NULL,
    value_eur       NUMERIC(15,2),
    currency        VARCHAR(10) DEFAULT 'EUR',
    confidence      NUMERIC(5,4),
    source_url      TEXT,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, valuation_date, provider, valuation_type)
);
CREATE INDEX IF NOT EXISTS idx_pmv_player_date ON player_market_values(player_id, valuation_date DESC);
CREATE INDEX IF NOT EXISTS idx_pmv_provider ON player_market_values(provider, valuation_date DESC);

-- ── transfers ───────────────────────────────────────────────────────────────
-- REAL transfers (fees actually paid), distinct from market valuations.
CREATE TABLE IF NOT EXISTS transfers (
    id              BIGSERIAL PRIMARY KEY,
    player_id       BIGINT REFERENCES players(id) ON DELETE SET NULL,
    from_club_id    BIGINT REFERENCES clubs(id) ON DELETE SET NULL,
    to_club_id      BIGINT REFERENCES clubs(id) ON DELETE SET NULL,
    transfer_date   DATE,
    transfer_fee_eur NUMERIC(15,2),
    fee_type        VARCHAR(50),           -- fixed / variable / add-ons
    loan            BOOLEAN DEFAULT FALSE,
    loan_end_date   DATE,
    source_url      TEXT,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_transfers_player ON transfers(player_id);
CREATE INDEX IF NOT EXISTS idx_transfers_date ON transfers(transfer_date DESC);

-- ── player_stats ────────────────────────────────────────────────────────────
-- Per-season performance stats (the input features for a valuation model).
CREATE TABLE IF NOT EXISTS player_stats (
    id              BIGSERIAL PRIMARY KEY,
    player_id       BIGINT REFERENCES players(id) ON DELETE CASCADE,
    club_id         BIGINT REFERENCES clubs(id) ON DELETE SET NULL,
    competition_id  BIGINT REFERENCES competitions(id) ON DELETE SET NULL,
    season          VARCHAR(20),
    appearances     INTEGER,
    starts          INTEGER,
    minutes         INTEGER,
    goals           INTEGER,
    assists         INTEGER,
    shots           INTEGER,
    shots_on_target INTEGER,
    xg              NUMERIC(8,3),
    xa              NUMERIC(8,3),
    key_passes      INTEGER,
    tackles         INTEGER,
    interceptions   INTEGER,
    progressive_passes  INTEGER,
    progressive_carries INTEGER,
    duels_won       INTEGER,
    saves           INTEGER,
    clean_sheets    INTEGER,
    goals_conceded  INTEGER,
    recoveries      INTEGER,
    clearances_blocks_interceptions INTEGER,
    influence       NUMERIC(6,2),
    creativity      NUMERIC(6,2),
    threat          NUMERIC(6,2),
    pass_completion NUMERIC(5,2),
    blocks          INTEGER,
    clearances      INTEGER,
    take_ons        INTEGER,
    take_on_attempts INTEGER,
    pressures       INTEGER,
    aerial_duels_won INTEGER,
    rating          NUMERIC(5,2),
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, club_id, competition_id, season)
);
CREATE INDEX IF NOT EXISTS idx_stats_player_season ON player_stats(player_id, season);

-- ── player_consensus_values ─────────────────────────────────────────────────
-- Aggregated/consensus valuation across providers, plus a model estimate.
CREATE TABLE IF NOT EXISTS player_consensus_values (
    id                  BIGSERIAL PRIMARY KEY,
    player_id           BIGINT REFERENCES players(id) ON DELETE CASCADE,
    valuation_date      DATE,
    tm_value_eur        NUMERIC(15,2),
    cies_value_eur      NUMERIC(15,2),
    kpmg_value_eur      NUMERIC(15,2),
    consensus_value_eur NUMERIC(15,2),
    model_value_eur     NUMERIC(15,2),
    confidence          NUMERIC(5,4),
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, valuation_date)
);
CREATE INDEX IF NOT EXISTS idx_consensus_player_date ON player_consensus_values(player_id, valuation_date DESC);

-- ── player_ratings ─────────────────────────────────────────────────────────
-- Position-specific rating model output (0-100 overall + per-dimension scores).
CREATE TABLE IF NOT EXISTS player_ratings (
    id              BIGSERIAL PRIMARY KEY,
    player_id       BIGINT REFERENCES players(id) ON DELETE CASCADE,
    rating_date     DATE NOT NULL,
    position        VARCHAR(20),
    overall_rating  NUMERIC(5,2),
    dimensions      JSONB,              -- {"SCORING": 75.5, "CREATING": ...}
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, rating_date)
);
CREATE INDEX IF NOT EXISTS idx_ratings_player_date ON player_ratings(player_id, rating_date DESC);
CREATE INDEX IF NOT EXISTS idx_ratings_overall ON player_ratings(overall_rating DESC);

-- ── player_dimension_scores ────────────────────────────────────────────────
-- 8 dimension scores + overall + coverage + confidence (per the 100-field model).
CREATE TABLE IF NOT EXISTS player_dimension_scores (
    id                  BIGSERIAL PRIMARY KEY,
    player_id           BIGINT REFERENCES players(id) ON DELETE CASCADE,
    season              VARCHAR(20) NOT NULL,
    position            VARCHAR(20),
    scoring_score       NUMERIC(5,2),
    creating_score      NUMERIC(5,2),
    progression_score   NUMERIC(5,2),
    ball_control_score  NUMERIC(5,2),
    dribbling_score     NUMERIC(5,2),
    defending_score     NUMERIC(5,2),
    pressing_proxy_score NUMERIC(5,2),
    aerial_score        NUMERIC(5,2),
    overall_score       NUMERIC(5,2),
    data_coverage       NUMERIC(5,4),   -- fraction of position weights covered by real data
    confidence          NUMERIC(5,4),   -- overall confidence
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, season)
);
CREATE INDEX IF NOT EXISTS idx_dim_scores_overall ON player_dimension_scores(overall_score DESC);

-- ── stat_provenance ─────────────────────────────────────────────────────────
-- Data lineage: which source/version produced each metric value.
CREATE TABLE IF NOT EXISTS stat_provenance (
    id                  BIGSERIAL PRIMARY KEY,
    player_id           BIGINT REFERENCES players(id) ON DELETE CASCADE,
    season              VARCHAR(20) NOT NULL,
    metric              VARCHAR(100) NOT NULL,
    value               NUMERIC(15,3),
    source              VARCHAR(50),        -- api / statsbomb / self / proxy
    source_type         VARCHAR(20),        -- DIRECT / DERIVED / PROXY / MISSING
    source_url          TEXT,
    calculation_method  TEXT,
    calculation_version VARCHAR(20),
    quality             VARCHAR(5),
    confidence          NUMERIC(5,4),
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_provenance_player_metric ON stat_provenance(player_id, metric);

-- ── source_status ──────────────────────────────────────────────────────────
-- Tracks the health of each data source so the pipeline can fail over.
CREATE TABLE IF NOT EXISTS source_status (
    id              BIGSERIAL PRIMARY KEY,
    source          VARCHAR(50) NOT NULL,
    status          VARCHAR(30) NOT NULL,   -- AVAILABLE / RATE_LIMITED / FORBIDDEN /
                                            -- CLOUDFLARE_CHALLENGE / SERVER_ERROR /
                                            -- TIMEOUT / UNKNOWN
    checked_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    detail          TEXT,
    retry_count     INTEGER DEFAULT 0,
    content_hash    VARCHAR(64),            -- hash of last successful fetch
    UNIQUE (source)
);
CREATE INDEX IF NOT EXISTS idx_source_status ON source_status(source, status);

COMMIT;

-- ══════════════════════════════════════════════════════════════════════════════
-- Canonical architecture (Phase 2) — Provider-agnostic data layer.
-- Added incrementally alongside the legacy player_stats table (three-stage
-- refactor: add → switch scoring to canonical → retire player_stats).
-- ══════════════════════════════════════════════════════════════════════════════

-- ── seasons / competition_seasons (multi-league, multi-season) ──────────────
CREATE TABLE IF NOT EXISTS seasons (
    id              BIGSERIAL PRIMARY KEY,
    competition_id  BIGINT REFERENCES competitions(id) ON DELETE CASCADE,
    label           VARCHAR(20) NOT NULL,     -- "2025/26"
    start_year      INTEGER,
    end_year        INTEGER,
    active          BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (competition_id, label)
);

CREATE TABLE IF NOT EXISTS competition_seasons (
    id                  BIGSERIAL PRIMARY KEY,
    competition_id      BIGINT NOT NULL REFERENCES competitions(id) ON DELETE CASCADE,
    season_id           BIGINT NOT NULL REFERENCES seasons(id) ON DELETE CASCADE,
    provider            VARCHAR(50),
    provider_season_id  VARCHAR(100),
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (competition_id, season_id, provider)
);

-- ── provider_registry (supersedes source_status) ────────────────────────────
CREATE TABLE IF NOT EXISTS provider_registry (
    id                  BIGSERIAL PRIMARY KEY,
    name                VARCHAR(50) NOT NULL UNIQUE,
    status              VARCHAR(30) NOT NULL DEFAULT 'ACTIVE',
    priority            INTEGER DEFAULT 99,
    type                VARCHAR(30),          -- official_api/open_data/html_csv/unofficial_api/llm/static_import
    base_url            TEXT,
    supported_metrics   JSONB,
    supported_competitions JSONB,
    enabled             BOOLEAN DEFAULT TRUE,
    coverage            NUMERIC(5,4),
    last_success_at     TIMESTAMP WITH TIME ZONE,
    last_failure_at     TIMESTAMP WITH TIME ZONE,
    failure_count       INTEGER DEFAULT 0,
    detail              TEXT,
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- ── raw_stats (Raw Data Layer: content-hash gated incremental sync) ─────
CREATE TABLE IF NOT EXISTS raw_stats (
    id              BIGSERIAL PRIMARY KEY,
    provider        VARCHAR(50) NOT NULL,
    competition     VARCHAR(100),
    season          VARCHAR(20),
    dataset         VARCHAR(50),
    retrieved_at    TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    content_hash    VARCHAR(64),
    row_count       INTEGER,
    status          VARCHAR(30) DEFAULT 'NEW',   -- NEW/PARSED/FAILED/SKIPPED
    parser_version  VARCHAR(20),
    raw_payload     JSONB,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_snapshot_source_season
    ON raw_stats(provider, competition, season, dataset);

-- ── player_seasons (per-season context, extracted from player_stats) ────────
CREATE TABLE IF NOT EXISTS player_seasons (
    id              BIGSERIAL PRIMARY KEY,
    player_id       BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    season_id       BIGINT REFERENCES seasons(id) ON DELETE CASCADE,
    club_id         BIGINT REFERENCES clubs(id) ON DELETE SET NULL,
    position        VARCHAR(50),
    minutes         INTEGER,
    appearances     INTEGER,
    starts          INTEGER,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, season_id)
);

-- ── metric_provenance (long-format; provider-agnostic metric names) ─────────
CREATE TABLE IF NOT EXISTS metric_provenance (
    id                  BIGSERIAL PRIMARY KEY,
    player_id           BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    season_id           BIGINT REFERENCES seasons(id) ON DELETE CASCADE,
    metric_name         VARCHAR(100) NOT NULL,
    value               NUMERIC(15,3),
    source_provider     VARCHAR(50),       -- lineage only, not part of identity
    source_type         VARCHAR(20),       -- DIRECT/STATSBOMB_DERIVED/SELF_DERIVED/PROXY/ESTIMATED/MISSING
    calculation_version VARCHAR(20),
    confidence          NUMERIC(5,4),
    retrieved_at        TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, season_id, metric_name, source_provider)
);
CREATE INDEX IF NOT EXISTS idx_cm_player_season ON metric_provenance(player_id, season_id);
CREATE INDEX IF NOT EXISTS idx_cm_metric ON metric_provenance(metric_name);

-- ── fm_attributes / sofifa_attributes (game-ability models) ─────────────────
CREATE TABLE IF NOT EXISTS fm_attributes (
    id              BIGSERIAL PRIMARY KEY,
    player_id       BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    edition         VARCHAR(20),           -- "FM2024"
    ca              INTEGER,               -- current ability (raw 1-200)
    pa              INTEGER,               -- potential ability
    position        VARCHAR(50),
    club            VARCHAR(150),
    technical       JSONB,
    mental          JSONB,
    physical        JSONB,
    goalkeeping     JSONB,
    hidden          JSONB,
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, edition)
);

CREATE TABLE IF NOT EXISTS sofifa_attributes (
    id              BIGSERIAL PRIMARY KEY,
    player_id       BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    edition         VARCHAR(20),           -- "EAFC25"
    overall         INTEGER,
    potential       INTEGER,
    pace            INTEGER,
    shooting        INTEGER,
    passing         INTEGER,
    dribbling       INTEGER,
    defending       INTEGER,
    physical        INTEGER,
    attacking       INTEGER,
    skill           INTEGER,
    movement        INTEGER,
    power           INTEGER,
    mentality       INTEGER,
    attributes      JSONB,                 -- full attribute set
    created_at      TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, edition)
);

-- ── metric_conflicts / data_quality ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS metric_conflicts (
    id                  BIGSERIAL PRIMARY KEY,
    player_id           BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    season_id           BIGINT REFERENCES seasons(id) ON DELETE CASCADE,
    metric_name         VARCHAR(100) NOT NULL,
    values              JSONB,             -- {provider: value}
    spread              NUMERIC(15,3),
    resolved_value      NUMERIC(15,3),
    conflict_detected   BOOLEAN DEFAULT FALSE,
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_conflict_player_metric ON metric_conflicts(player_id, metric_name);

CREATE TABLE IF NOT EXISTS data_quality (
    id                  BIGSERIAL PRIMARY KEY,
    player_id           BIGINT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    season_id           BIGINT REFERENCES seasons(id) ON DELETE CASCADE,
    data_coverage       NUMERIC(5,4),
    dimension_coverage  JSONB,
    confidence          NUMERIC(5,4),
    source_count        INTEGER,
    conflict_count      INTEGER,
    stale_metrics       INTEGER,
    small_sample        BOOLEAN DEFAULT FALSE,
    created_at          TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (player_id, season_id)
);

-- ── identity-map extension (player_identity_map → player_identity_map) ──────
ALTER TABLE player_identity_map ADD COLUMN IF NOT EXISTS provider_player_name VARCHAR(150);
ALTER TABLE player_identity_map ADD COLUMN IF NOT EXISTS confidence NUMERIC(5,4);
ALTER TABLE player_identity_map ADD COLUMN IF NOT EXISTS match_method VARCHAR(50);
ALTER TABLE player_identity_map ADD COLUMN IF NOT EXISTS verified BOOLEAN DEFAULT FALSE;
