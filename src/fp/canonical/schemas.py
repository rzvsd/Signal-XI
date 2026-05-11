from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal


MatchStatus = Literal["SCHEDULED", "FINISHED", "POSTPONED", "CANCELLED"]


@dataclass(frozen=True)
class TeamAlias:
    source_system: str
    source_team_id: str
    source_team_name: str
    canonical_team_id: str
    confidence: float = 1.0


@dataclass(frozen=True)
class CanonicalTeam:
    canonical_team_id: str
    display_name: str
    country_code: str | None = None


@dataclass(frozen=True)
class CanonicalMatch:
    canonical_match_id: str
    competition_id: str
    season_id: str
    kickoff_utc: datetime
    home_team_id: str
    away_team_id: str
    home_team_name: str
    away_team_name: str
    home_goals: int | None
    away_goals: int | None
    status: MatchStatus
    source_system: str
    source_match_id: str
    raw_snapshot_path: str | None = None
    stats: dict[str, Any] = field(default_factory=dict)
    odds: dict[str, float] = field(default_factory=dict)

    @property
    def is_finished(self) -> bool:
        return self.status == "FINISHED"

    @property
    def goal_total(self) -> int | None:
        if self.home_goals is None or self.away_goals is None:
            return None
        return self.home_goals + self.away_goals

    def goals_for(self, team_id: str) -> int | None:
        if self.home_goals is None or self.away_goals is None:
            return None
        if team_id == self.home_team_id:
            return self.home_goals
        if team_id == self.away_team_id:
            return self.away_goals
        raise ValueError(f"team {team_id!r} did not play match {self.canonical_match_id}")

    def goals_against(self, team_id: str) -> int | None:
        if self.home_goals is None or self.away_goals is None:
            return None
        if team_id == self.home_team_id:
            return self.away_goals
        if team_id == self.away_team_id:
            return self.home_goals
        raise ValueError(f"team {team_id!r} did not play match {self.canonical_match_id}")

    def venue_for(self, team_id: str) -> Literal["home", "away"]:
        if team_id == self.home_team_id:
            return "home"
        if team_id == self.away_team_id:
            return "away"
        raise ValueError(f"team {team_id!r} did not play match {self.canonical_match_id}")

