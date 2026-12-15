from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint
)
from sqlalchemy.orm import relationship

from backend.database import Base


def utc_now():
    return datetime.now(timezone.utc)


class Fixture(Base):
    __tablename__ = "fixtures"

    id = Column(Integer, primary_key=True, index=True)

    external_id = Column(String(80), unique=True, nullable=True, index=True)

    league_id = Column(Integer, index=True)
    league_name = Column(String(160), nullable=False)
    season = Column(Integer, nullable=True)

    home_team = Column(String(160), nullable=False)
    away_team = Column(String(160), nullable=False)

    kickoff = Column(String(40), nullable=False, index=True)

    status = Column(String(30), default="scheduled", index=True)

    home_goals = Column(Integer, nullable=True)
    away_goals = Column(Integer, nullable=True)

    source = Column(String(40), default="manual")

    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now
    )

    odds = relationship(
        "Odds",
        back_populates="fixture",
        cascade="all, delete-orphan"
    )

    recommendation_legs = relationship(
        "RecommendationLeg",
        back_populates="fixture"
    )

    __table_args__ = (
        Index(
            "ix_fixture_league_kickoff",
            "league_id",
            "kickoff"
        ),
    )


class Odds(Base):
    __tablename__ = "odds"

    id = Column(Integer, primary_key=True, index=True)

    fixture_id = Column(
        Integer,
        ForeignKey("fixtures.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    bookmaker = Column(String(120), nullable=False)
    market = Column(String(50), nullable=False)
    selection = Column(String(80), nullable=False)

    decimal_odds = Column(Float, nullable=False)

    source = Column(String(40), default="manual")
    captured_at = Column(DateTime(timezone=True), default=utc_now)

    fixture = relationship("Fixture", back_populates="odds")

    __table_args__ = (
        UniqueConstraint(
            "fixture_id",
            "bookmaker",
            "market",
            "selection",
            name="uq_fixture_bookmaker_market_selection"
        ),
    )


class Recommendation(Base):
    __tablename__ = "recommendations"

    id = Column(Integer, primary_key=True, index=True)

    recommendation_date = Column(
        String(10),
        unique=True,
        nullable=False,
        index=True
    )

    status = Column(String(20), default="pending", index=True)

    total_odds = Column(Float, nullable=True)
    estimated_probability = Column(Float, nullable=True)
    expected_value = Column(Float, nullable=True)

    model_version = Column(String(50), default="poisson-1.0")

    bookmaker = Column(String(120), nullable=True)

    note = Column(Text, nullable=True)

    published_at = Column(DateTime(timezone=True), default=utc_now)

    settled_at = Column(DateTime(timezone=True), nullable=True)

    legs = relationship(
        "RecommendationLeg",
        back_populates="recommendation",
        cascade="all, delete-orphan"
    )


class RecommendationLeg(Base):
    __tablename__ = "recommendation_legs"

    id = Column(Integer, primary_key=True, index=True)

    recommendation_id = Column(
        Integer,
        ForeignKey("recommendations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    fixture_id = Column(
        Integer,
        ForeignKey("fixtures.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    market = Column(String(50), nullable=False)
    selection = Column(String(80), nullable=False)

    odds = Column(Float, nullable=False)
    probability = Column(Float, nullable=False)

    result = Column(String(20), default="pending")

    recommendation = relationship(
        "Recommendation",
        back_populates="legs"
    )

    fixture = relationship(
        "Fixture",
        back_populates="recommendation_legs"
    )


class SyncLog(Base):
    __tablename__ = "sync_logs"

    id = Column(Integer, primary_key=True, index=True)

    provider = Column(String(60), nullable=False)
    operation = Column(String(100), nullable=False)

    status = Column(String(20), nullable=False)
    message = Column(Text, nullable=True)

    records_processed = Column(Integer, default=0)

    created_at = Column(DateTime(timezone=True), default=utc_now)


class DailyRun(Base):
    __tablename__ = "daily_runs"

    id = Column(Integer, primary_key=True, index=True)

    run_date = Column(String(10), unique=True, nullable=False, index=True)

    status = Column(String(30), nullable=False)
    message = Column(Text, nullable=True)

    started_at = Column(DateTime(timezone=True), default=utc_now)
    completed_at = Column(DateTime(timezone=True), nullable=True)
