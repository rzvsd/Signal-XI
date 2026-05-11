from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any


class MarketType(StrEnum):
    ONE_X_TWO = "1X2"
    TOTAL_GOALS_2_5 = "TOTAL_GOALS_2_5"
    BTTS = "BTTS"


class SelectionKey(StrEnum):
    HOME = "HOME"
    DRAW = "DRAW"
    AWAY = "AWAY"
    OVER_2_5 = "OVER_2_5"
    UNDER_2_5 = "UNDER_2_5"
    YES = "YES"
    NO = "NO"


class RecommendationFlag(StrEnum):
    NO_ODDS = "NO_ODDS"
    NO_SIGNAL = "NO_SIGNAL"
    WATCH = "WATCH"
    VALUE_CANDIDATE = "VALUE_CANDIDATE"
    HIGH_VALUE_CANDIDATE = "HIGH_VALUE_CANDIDATE"
    BLOCKED_DATA_STALE = "BLOCKED_DATA_STALE"
    BLOCKED_MODEL_DRIFT = "BLOCKED_MODEL_DRIFT"
    BLOCKED_MARKET_TOO_EFFICIENT = "BLOCKED_MARKET_TOO_EFFICIENT"
    BLOCKED_DATA_INCOMPLETE = "BLOCKED_DATA_INCOMPLETE"


@dataclass(frozen=True)
class Match:
    match_id: str
    competition_id: str
    season_id: str
    kickoff_utc: datetime
    home_team: str
    away_team: str
    home_goals: int | None = None
    away_goals: int | None = None
    status: str = "SCHEDULED"

    @property
    def is_final(self) -> bool:
        return self.status.upper() in {"FINISHED", "FINAL"} and self.home_goals is not None


@dataclass(frozen=True)
class ProbabilitySet:
    probabilities: dict[str, float]

    def normalized(self) -> "ProbabilitySet":
        total = sum(self.probabilities.values())
        if total <= 0:
            raise ValueError("Cannot normalize empty or non-positive probability set")
        return ProbabilitySet({key: value / total for key, value in self.probabilities.items()})


@dataclass(frozen=True)
class Prediction:
    match_id: str
    model_name: str
    market_type: str
    probabilities: dict[str, float]
    forecast_ts: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    explanation: dict[str, Any] = field(default_factory=dict)

