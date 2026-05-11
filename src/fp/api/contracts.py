"""Shared API contracts for the product surface.

These contracts intentionally avoid depending on model, data, or feature internals.
Those layers can later provide adapters that populate the same response shapes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any


class UpstreamStatus(StrEnum):
    READY = "READY"
    UNAVAILABLE = "UNAVAILABLE"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


@dataclass(frozen=True)
class ServiceState:
    status: str
    version: str
    generated_at: str
    upstream_status: dict[str, str]

    @classmethod
    def current(cls, version: str, upstream_status: dict[str, UpstreamStatus]) -> "ServiceState":
        return cls(
            status="ok",
            version=version,
            generated_at=datetime.now(UTC).isoformat(),
            upstream_status={key: value.value for key, value in upstream_status.items()},
        )


@dataclass(frozen=True)
class MatchSummary:
    canonical_match_id: str
    home_team: str
    away_team: str
    kickoff_utc: str | None
    competition: str | None
    source: str
    data_status: str


@dataclass(frozen=True)
class PredictionResponse:
    canonical_match_id: str
    recommendation_flag: str
    probabilities: dict[str, float | None]
    explanation: dict[str, list[str]]
    model_status: str
    data_status: str


@dataclass(frozen=True)
class ModelHealthResponse:
    status: str
    metrics: dict[str, Any]
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ReviewResponse:
    canonical_match_id: str
    review_status: str
    labels: list[str]
    notes: list[str]


def today_iso() -> str:
    return date.today().isoformat()
