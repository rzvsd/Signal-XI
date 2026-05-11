from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fp.canonical.ids import canonical_competition_id, canonical_match_id, canonical_season_id
from fp.canonical.schemas import CanonicalMatch
from fp.canonical.team_identity import resolve_team_identity


def football_data_org_matches_to_canonical(payload: dict[str, Any], raw_snapshot_path: str | None = None) -> list[CanonicalMatch]:
    matches = []
    for item in payload.get("matches", []):
        competition = item.get("competition") or payload.get("competition") or {}
        season = item.get("season") or payload.get("season") or {}
        area = item.get("area") or competition.get("area") or {}
        country = str(area.get("code") or area.get("name") or "unknown")
        competition_name = str(competition.get("name") or competition.get("code") or "league")
        season_label = _season_label(season)
        kickoff = _parse_utc(str(item["utcDate"]))
        home = item.get("homeTeam") or {}
        away = item.get("awayTeam") or {}
        home_name = str(home.get("name") or home.get("shortName") or home.get("tla") or "Home")
        away_name = str(away.get("name") or away.get("shortName") or away.get("tla") or "Away")
        competition_id = canonical_competition_id(country, competition_name)
        season_id = canonical_season_id(season_label)
        home_team_id = resolve_team_identity(
            home_name,
            country,
            provider="football-data.org",
            provider_team_id=home.get("id"),
        ).canonical_team_id
        away_team_id = resolve_team_identity(
            away_name,
            country,
            provider="football-data.org",
            provider_team_id=away.get("id"),
        ).canonical_team_id
        score = item.get("score") or {}
        full_time = score.get("fullTime") or {}
        home_goals = _optional_int(full_time.get("home"))
        away_goals = _optional_int(full_time.get("away"))
        status = _map_status(str(item.get("status") or "SCHEDULED"), home_goals, away_goals)
        matches.append(
            CanonicalMatch(
                canonical_match_id=canonical_match_id(competition_id, season_id, kickoff, home_team_id, away_team_id),
                competition_id=competition_id,
                season_id=season_id,
                kickoff_utc=kickoff,
                home_team_id=home_team_id,
                away_team_id=away_team_id,
                home_team_name=home_name,
                away_team_name=away_name,
                home_goals=home_goals,
                away_goals=away_goals,
                status=status,
                source_system="football-data.org",
                source_match_id=f"football-data.org:{item.get('id')}",
                raw_snapshot_path=raw_snapshot_path,
            )
        )
    return matches


def api_football_fixtures_to_canonical(payload: dict[str, Any], raw_snapshot_path: str | None = None) -> list[CanonicalMatch]:
    matches = []
    for item in payload.get("response", []):
        fixture = item.get("fixture") or {}
        league = item.get("league") or {}
        teams = item.get("teams") or {}
        goals = item.get("goals") or {}
        home = teams.get("home") or {}
        away = teams.get("away") or {}
        country = str(league.get("country") or "unknown")
        competition_name = str(league.get("name") or league.get("id") or "league")
        season_label = str(league.get("season") or _parse_utc(str(fixture["date"])).year)
        kickoff = _parse_utc(str(fixture["date"]))
        home_name = str(home.get("name") or "Home")
        away_name = str(away.get("name") or "Away")
        competition_id = canonical_competition_id(country, competition_name)
        season_id = canonical_season_id(season_label)
        home_team_id = resolve_team_identity(
            home_name,
            country,
            provider="api-football",
            provider_team_id=home.get("id"),
        ).canonical_team_id
        away_team_id = resolve_team_identity(
            away_name,
            country,
            provider="api-football",
            provider_team_id=away.get("id"),
        ).canonical_team_id
        home_goals = _optional_int(goals.get("home"))
        away_goals = _optional_int(goals.get("away"))
        status_raw = str((fixture.get("status") or {}).get("short") or (fixture.get("status") or {}).get("long") or "NS")
        status = _map_status(status_raw, home_goals, away_goals)
        matches.append(
            CanonicalMatch(
                canonical_match_id=canonical_match_id(competition_id, season_id, kickoff, home_team_id, away_team_id),
                competition_id=competition_id,
                season_id=season_id,
                kickoff_utc=kickoff,
                home_team_id=home_team_id,
                away_team_id=away_team_id,
                home_team_name=home_name,
                away_team_name=away_name,
                home_goals=home_goals,
                away_goals=away_goals,
                status=status,
                source_system="api-football",
                source_match_id=f"api-football:{fixture.get('id')}",
                raw_snapshot_path=raw_snapshot_path,
                stats={"api_football_status": status_raw},
            )
        )
    return matches


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _season_label(season: dict[str, Any]) -> str:
    start = str(season.get("startDate") or "")
    end = str(season.get("endDate") or "")
    if start and end:
        return f"{start[:4]}-{end[:4]}"
    if start:
        return start[:4]
    return str(season.get("id") or "unknown")


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def _map_status(status: str, home_goals: int | None, away_goals: int | None):
    normalized = status.upper()
    if normalized in {"FINISHED", "FT", "AET", "PEN"} or (home_goals is not None and away_goals is not None):
        return "FINISHED"
    if normalized in {"POSTPONED", "PST"}:
        return "POSTPONED"
    if normalized in {"CANCELLED", "CANCELED", "CANC"}:
        return "CANCELLED"
    return "SCHEDULED"
