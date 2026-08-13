"""
SQLAlchemy ORM models — mirror db/schema.sql.
"""

from datetime import datetime, date

from sqlalchemy import (
    BigInteger, Boolean, Column, Date, DateTime, ForeignKey, Integer,
    Numeric, String, Text, UniqueConstraint, Index, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from db.connection import Base


class Competition(Base):
    __tablename__ = "competitions"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(150), nullable=False)      # official_name
    short_name = Column(String(80))
    code = Column(String(30))                        # stable internal id (e.g. ENG_NL_1)
    country = Column(String(80))                     # country name
    country_code = Column(String(3))                 # ISO (e.g. ENG)
    federation = Column(String(80))                  # e.g. The FA / DFB
    pyramid_level = Column(Integer)                  # 1-5
    type = Column(String(50))                        # league / cup / international
    gender = Column(String(10))                      # men / women
    coverage_priority = Column(String(1))            # A / B / C
    required_metrics = Column(Integer)               # metrics to reach full coverage
    status = Column(String(20))                      # active / inactive
    logo_url = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("name", "country", name="uq_competition_name_country"),
        Index("idx_competition_code", "code", unique=True),
    )


class CompetitionExternalId(Base):
    """Maps an internal competition to its provider-native league id."""

    __tablename__ = "competition_external_ids"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    competition_id = Column(BigInteger, ForeignKey("competitions.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(50), nullable=False)
    provider_competition_id = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("provider", "provider_competition_id", name="uq_comp_ext_provider_id"),
        Index("idx_comp_ext_competition", "competition_id"),
    )


class Club(Base):
    __tablename__ = "clubs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(150), nullable=False)
    short_name = Column(String(80))
    country = Column(String(80))
    founded_year = Column(Integer)
    stadium = Column(String(150))
    logo_url = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    external_ids = relationship("ClubExternalId", back_populates="club", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("name", "country", name="uq_club_name_country"),)


class ClubExternalId(Base):
    __tablename__ = "club_external_ids"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    club_id = Column(BigInteger, ForeignKey("clubs.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(50), nullable=False)
    provider_club_id = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    club = relationship("Club", back_populates="external_ids")

    __table_args__ = (
        UniqueConstraint("provider", "provider_club_id", name="uq_club_ext_provider_id"),
        Index("idx_club_ext_club", "club_id"),
    )


class Player(Base):
    __tablename__ = "players"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    full_name = Column(String(150), nullable=False)
    name_zh = Column(String(100))   # common Simplified Chinese name
    first_name = Column(String(80))
    last_name = Column(String(80))
    date_of_birth = Column(Date)
    nationality = Column(String(80))
    position = Column(String(50))
    preferred_foot = Column(String(20))
    height_cm = Column(Integer)
    photo_url = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    external_ids = relationship("PlayerIdentityMap", back_populates="player", cascade="all, delete-orphan")
    club_history = relationship("PlayerClubHistory", back_populates="player", cascade="all, delete-orphan")
    market_values = relationship("PlayerMarketValue", back_populates="player", cascade="all, delete-orphan")
    stats = relationship("PlayerStats", back_populates="player", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_players_name", "full_name"),
        Index("idx_players_nationality", "nationality"),
    )


class PlayerIdentityMap(Base):
    __tablename__ = "player_identity_map"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(50), nullable=False)
    provider_player_id = Column(String(100), nullable=False)
    provider_player_name = Column(String(150))
    confidence = Column(Numeric(5, 4))       # identity match confidence (0-1)
    match_method = Column(String(50))        # exact_id / name_fuzzy / manual
    verified = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    player = relationship("Player", back_populates="external_ids")

    __table_args__ = (
        UniqueConstraint("provider", "provider_player_id", name="uq_player_ext_provider_id"),
        Index("idx_player_ext_player", "player_id"),
        Index("idx_player_ext_provider", "provider", "provider_player_id"),
    )


class PlayerClubHistory(Base):
    __tablename__ = "player_club_history"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    club_id = Column(BigInteger, ForeignKey("clubs.id", ondelete="CASCADE"), nullable=False)
    start_date = Column(Date)
    end_date = Column(Date)
    contract_start = Column(Date)
    contract_end = Column(Date)
    shirt_number = Column(Integer)
    is_current = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    player = relationship("Player", back_populates="club_history")
    club = relationship("Club")

    __table_args__ = (
        Index("idx_pch_player", "player_id"),
        Index("idx_pch_club", "club_id"),
        Index("idx_pch_current", "is_current", postgresql_where=is_current.is_(True)),
    )


class PlayerMarketValue(Base):
    __tablename__ = "player_market_values"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    valuation_date = Column(Date, nullable=False)
    provider = Column(String(50), nullable=False)        # TM / CIES / KPMG / MODEL
    valuation_type = Column(String(50), nullable=False)  # market_value / transfer_value / ...
    value_eur = Column(Numeric(15, 2))
    currency = Column(String(10), default="EUR")
    confidence = Column(Numeric(5, 4))
    source_url = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    player = relationship("Player", back_populates="market_values")

    __table_args__ = (
        UniqueConstraint("player_id", "valuation_date", "provider", "valuation_type",
                         name="uq_market_value"),
        Index("idx_pmv_player_date", "player_id", "valuation_date"),
        Index("idx_pmv_provider", "provider", "valuation_date"),
    )


class Transfer(Base):
    __tablename__ = "transfers"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="SET NULL"))
    from_club_id = Column(BigInteger, ForeignKey("clubs.id", ondelete="SET NULL"))
    to_club_id = Column(BigInteger, ForeignKey("clubs.id", ondelete="SET NULL"))
    transfer_date = Column(Date)
    transfer_fee_eur = Column(Numeric(15, 2))
    fee_type = Column(String(50))
    loan = Column(Boolean, default=False)
    loan_end_date = Column(Date)
    source_url = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    player = relationship("Player")
    from_club = relationship("Club", foreign_keys=[from_club_id])
    to_club = relationship("Club", foreign_keys=[to_club_id])

    __table_args__ = (
        Index("idx_transfers_player", "player_id"),
        Index("idx_transfers_date", "transfer_date"),
    )


class PlayerStats(Base):
    __tablename__ = "player_stats"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"))
    club_id = Column(BigInteger, ForeignKey("clubs.id", ondelete="SET NULL"))
    competition_id = Column(BigInteger, ForeignKey("competitions.id", ondelete="SET NULL"))
    season = Column(String(20))
    appearances = Column(Integer)
    starts = Column(Integer)
    minutes = Column(Integer)
    goals = Column(Integer)
    assists = Column(Integer)
    shots = Column(Integer)
    shots_on_target = Column(Integer)
    xg = Column(Numeric(8, 3))
    xa = Column(Numeric(8, 3))
    key_passes = Column(Integer)
    tackles = Column(Integer)
    interceptions = Column(Integer)
    progressive_passes = Column(Integer)
    progressive_carries = Column(Integer)
    duels_won = Column(Integer)
    saves = Column(Integer)
    clean_sheets = Column(Integer)
    goals_conceded = Column(Integer)
    recoveries = Column(Integer)
    clearances_blocks_interceptions = Column(Integer)
    influence = Column(Numeric(6, 2))
    creativity = Column(Numeric(6, 2))
    threat = Column(Numeric(6, 2))
    pass_completion = Column(Numeric(5, 2))
    blocks = Column(Integer)
    clearances = Column(Integer)
    take_ons = Column(Integer)
    take_on_attempts = Column(Integer)
    pressures = Column(Integer)
    aerial_duels_won = Column(Integer)
    rating = Column(Numeric(5, 2))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    player = relationship("Player", back_populates="stats")
    club = relationship("Club")
    competition = relationship("Competition")

    __table_args__ = (
        UniqueConstraint("player_id", "club_id", "competition_id", "season",
                         name="uq_player_stats"),
        Index("idx_stats_player_season", "player_id", "season"),
    )


class PlayerRating(Base):
    __tablename__ = "player_ratings"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    rating_date = Column(Date, nullable=False)
    position = Column(String(20))
    overall_rating = Column(Numeric(5, 2))
    dimensions = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    player = relationship("Player")

    __table_args__ = (
        UniqueConstraint("player_id", "rating_date", name="uq_player_rating"),
        Index("idx_ratings_player_date", "player_id", "rating_date"),
        Index("idx_ratings_overall", "overall_rating"),
    )


class PlayerDimensionScore(Base):
    __tablename__ = "player_dimension_scores"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    season = Column(String(20), nullable=False)
    position = Column(String(20))
    scoring_score = Column(Numeric(5, 2))
    creating_score = Column(Numeric(5, 2))
    progression_score = Column(Numeric(5, 2))
    ball_control_score = Column(Numeric(5, 2))
    dribbling_score = Column(Numeric(5, 2))
    defending_score = Column(Numeric(5, 2))
    pressing_proxy_score = Column(Numeric(5, 2))
    aerial_score = Column(Numeric(5, 2))
    overall_score = Column(Numeric(5, 2))
    data_coverage = Column(Numeric(5, 4))
    confidence = Column(Numeric(5, 4))
    ability_score = Column(Numeric(5, 2))       # Phase 10: game ability (FM CA/Sofifa overall → 0-100)
    potential_score = Column(Numeric(5, 2))     # development score (base potential × age curve)
    base_potential_score = Column(Numeric(5, 2))  # raw unified potential (FM 60% + Sofifa 40%, unchanged by age)
    calculation_version = Column(String(20))    # Phase 31/B3: rating config version
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    player = relationship("Player")

    __table_args__ = (
        UniqueConstraint("player_id", "season", name="uq_player_dim_score"),
        Index("idx_dim_scores_overall", "overall_score"),
    )


class StatProvenance(Base):
    __tablename__ = "stat_provenance"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    season = Column(String(20), nullable=False)
    metric = Column(String(100), nullable=False)
    value = Column(Numeric(15, 3))
    source = Column(String(50))
    source_type = Column(String(20))
    source_url = Column(Text)
    calculation_method = Column(Text)
    calculation_version = Column(String(20))
    quality = Column(String(5))
    confidence = Column(Numeric(5, 4))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    player = relationship("Player")

    __table_args__ = (
        Index("idx_provenance_player_metric", "player_id", "metric"),
    )


class SourceStatus(Base):
    __tablename__ = "source_status"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    source = Column(String(50), nullable=False, unique=True)
    status = Column(String(30), nullable=False)
    checked_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    detail = Column(Text)
    retry_count = Column(Integer, default=0)
    content_hash = Column(String(64))

    __table_args__ = (
        Index("idx_source_status", "source", "status"),
    )


class PlayerConsensusValue(Base):
    __tablename__ = "player_consensus_values"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"))
    valuation_date = Column(Date)
    tm_value_eur = Column(Numeric(15, 2))
    cies_value_eur = Column(Numeric(15, 2))
    kpmg_value_eur = Column(Numeric(15, 2))
    consensus_value_eur = Column(Numeric(15, 2))
    model_value_eur = Column(Numeric(15, 2))
    confidence = Column(Numeric(5, 4))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    player = relationship("Player")

    __table_args__ = (
        UniqueConstraint("player_id", "valuation_date", name="uq_consensus_value"),
        Index("idx_consensus_player_date", "player_id", "valuation_date"),
    )


# ══════════════════════════════════════════════════════════════════════════════
# Canonical architecture (Phase 2) — Provider-agnostic data layer.
# Added incrementally alongside the legacy player_stats table (three-stage
# refactor: add → switch scoring to canonical → retire player_stats).
# ══════════════════════════════════════════════════════════════════════════════

class Season(Base):
    __tablename__ = "seasons"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    competition_id = Column(BigInteger, ForeignKey("competitions.id", ondelete="CASCADE"))
    label = Column(String(20), nullable=False)      # "2025/26"
    start_year = Column(Integer)
    end_year = Column(Integer)
    active = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("competition_id", "label", name="uq_season_comp_label"),
    )


class CompetitionSeason(Base):
    __tablename__ = "competition_seasons"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    competition_id = Column(BigInteger, ForeignKey("competitions.id", ondelete="CASCADE"), nullable=False)
    season_id = Column(BigInteger, ForeignKey("seasons.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(50))
    provider_season_id = Column(String(100))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("competition_id", "season_id", "provider",
                         name="uq_comp_season_provider"),
    )


class ProviderRegistry(Base):
    __tablename__ = "provider_registry"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(50), nullable=False, unique=True)
    status = Column(String(30), nullable=False, default="ACTIVE")
    priority = Column(Integer, default=99)
    type = Column(String(30))                 # official_api/open_data/html_csv/unofficial_api/llm/static_import
    base_url = Column(Text)
    supported_metrics = Column(JSONB)
    supported_competitions = Column(JSONB)
    enabled = Column(Boolean, default=True)
    coverage = Column(Numeric(5, 4))
    last_success_at = Column(DateTime(timezone=True))
    last_failure_at = Column(DateTime(timezone=True))
    failure_count = Column(Integer, default=0)
    detail = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class RawStat(Base):
    __tablename__ = "raw_stats"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    provider = Column(String(50), nullable=False)
    competition = Column(String(100))
    season = Column(String(20))
    dataset = Column(String(50))
    retrieved_at = Column(DateTime(timezone=True), server_default=func.now())
    content_hash = Column(String(64))
    row_count = Column(Integer)
    status = Column(String(30), default="NEW")   # NEW / PARSED / FAILED / SKIPPED
    parser_version = Column(String(20))
    raw_payload = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("idx_snapshot_source_season", "provider", "competition", "season", "dataset"),
    )


class PlayerSeason(Base):
    __tablename__ = "player_seasons"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    season_id = Column(BigInteger, ForeignKey("seasons.id", ondelete="CASCADE"))
    club_id = Column(BigInteger, ForeignKey("clubs.id", ondelete="SET NULL"))
    position = Column(String(50))
    minutes = Column(Integer)
    appearances = Column(Integer)
    starts = Column(Integer)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("player_id", "season_id", name="uq_player_season"),
    )


class MetricProvenance(Base):
    """Long-format canonical metric (provider-agnostic metric name + value + lineage)."""

    __tablename__ = "metric_provenance"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    season_id = Column(BigInteger, ForeignKey("seasons.id", ondelete="CASCADE"))
    metric_name = Column(String(100), nullable=False)
    value = Column(Numeric(15, 3))
    source_provider = Column(String(50))      # fbref/statsbomb/fpl/... (lineage only)
    source_type = Column(String(20))          # DIRECT/STATSBOMB_DERIVED/SELF_DERIVED/PROXY/ESTIMATED/MISSING
    calculation_version = Column(String(20))
    confidence = Column(Numeric(5, 4))
    retrieved_at = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("player_id", "season_id", "metric_name", "source_provider",
                         name="uq_canonical_metric"),
        Index("idx_cm_player_season", "player_id", "season_id"),
        Index("idx_cm_metric", "metric_name"),
    )


class FmAttribute(Base):
    __tablename__ = "fm_attributes"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    edition = Column(String(20))              # "FM2024"
    ca = Column(Integer)                      # current ability (raw 1-200)
    pa = Column(Integer)                      # potential ability
    position = Column(String(50))
    club = Column(String(150))
    technical = Column(JSONB)
    mental = Column(JSONB)
    physical = Column(JSONB)
    goalkeeping = Column(JSONB)
    hidden = Column(JSONB)
    attributes_normalized = Column(JSONB)       # 1-20 → 0-100 (spec §17/B3)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("player_id", "edition", name="uq_fm_attr"),
    )


class SofifaAttribute(Base):
    __tablename__ = "sofifa_attributes"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    edition = Column(String(20))              # "EAFC25"
    overall = Column(Integer)
    potential = Column(Integer)
    pace = Column(Integer)
    shooting = Column(Integer)
    passing = Column(Integer)
    dribbling = Column(Integer)
    defending = Column(Integer)
    physical = Column(Integer)
    attacking = Column(Integer)
    skill = Column(Integer)
    movement = Column(Integer)
    power = Column(Integer)
    mentality = Column(Integer)
    attributes = Column(JSONB)                # full attribute set
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("player_id", "edition", name="uq_sofifa_attr"),
    )


class MetricConflict(Base):
    __tablename__ = "metric_conflicts"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    season_id = Column(BigInteger, ForeignKey("seasons.id", ondelete="CASCADE"))
    metric_name = Column(String(100), nullable=False)
    values = Column(JSONB)                     # {provider: value}
    spread = Column(Numeric(15, 3))
    resolved_value = Column(Numeric(15, 3))
    conflict_detected = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("idx_conflict_player_metric", "player_id", "metric_name"),
    )


class DataQuality(Base):
    __tablename__ = "data_quality"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    season_id = Column(BigInteger, ForeignKey("seasons.id", ondelete="CASCADE"))
    data_coverage = Column(Numeric(5, 4))
    dimension_coverage = Column(JSONB)
    confidence = Column(Numeric(5, 4))
    source_count = Column(Integer)
    conflict_count = Column(Integer)
    stale_metrics = Column(Integer)
    small_sample = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("player_id", "season_id", name="uq_data_quality"),
    )


class DerivedStat(Base):
    """Materialized per-metric percentile (B3) — feeds percentile bar charts."""

    __tablename__ = "derived_stats"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    player_id = Column(BigInteger, ForeignKey("players.id", ondelete="CASCADE"), nullable=False)
    season_id = Column(BigInteger, ForeignKey("seasons.id", ondelete="CASCADE"))
    metric_name = Column(String(100), nullable=False)
    percentile = Column(Numeric(5, 2))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("player_id", "season_id", "metric_name", name="uq_derived_stat"),
        Index("idx_derived_player_season", "player_id", "season_id"),
    )
