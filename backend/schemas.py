from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class FixtureCreate(BaseModel):
    league_id: int = Field(gt=0)
    league_name: str = Field(min_length=1, max_length=160)
    season: int | None = None

    home_team: str = Field(min_length=1, max_length=160)
    away_team: str = Field(min_length=1, max_length=160)

    kickoff: str = Field(min_length=10, max_length=40)


class OddsCreate(BaseModel):
    fixture_id: int = Field(gt=0)

    bookmaker: str = Field(min_length=1, max_length=120)
    market: str = Field(min_length=1, max_length=50)
    selection: str = Field(min_length=1, max_length=80)

    decimal_odds: float = Field(gt=1.0, le=1000.0)


class ResultCreate(BaseModel):
    home_goals: int = Field(ge=0, le=30)
    away_goals: int = Field(ge=0, le=30)


class FixtureOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_id: str | None
    league_id: int
    league_name: str
    season: int | None
    home_team: str
    away_team: str
    kickoff: str
    status: str
    home_goals: int | None
    away_goals: int | None


class RecommendationLegOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fixture_id: int
    market: str
    selection: str
    odds: float
    probability: float
    result: str


class RecommendationOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recommendation_date: str
    status: str
    total_odds: float | None
    estimated_probability: float | None
    expected_value: float | None
    model_version: str
    bookmaker: str | None
    note: str | None
    published_at: datetime
    legs: list[RecommendationLegOutput] = []
