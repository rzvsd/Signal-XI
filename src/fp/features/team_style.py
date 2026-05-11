from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import mean

from fp.canonical.schemas import CanonicalMatch


def team_style_from_form(form: dict[str, float]) -> dict[str, float]:
    goals_for = form.get("last_5_goals_for", form.get("last_10_goals_for", 1.0))
    goals_against = form.get("last_5_goals_against", form.get("last_10_goals_against", 1.0))
    points = form.get("last_5_points_per_match", 1.0)
    return {
        "attack_volume_proxy": goals_for,
        "defensive_stability": max(0.0, 3.0 - goals_against),
        "high_scoring_tendency": goals_for + goals_against,
        "underdog_resilience": points / 3.0,
    }


@dataclass(frozen=True)
class TeamStyleProfile:
    team_id: str
    as_of_match_id: str
    sample_size: int
    attack_volume: float | None
    defensive_stability: float | None
    home_attacking_directness: float | None
    away_defensive_weakness: float | None
    high_scoring_tendency: float | None
    low_block_tendency: float | None
    comeback_resilience: float | None
    favorite_pressure_handling: float | None
    underdog_spoiler_tendency: float | None
    set_piece_strength: float | None
    set_piece_weakness: float | None


def build_team_style_profiles(matches: list[CanonicalMatch]) -> list[TeamStyleProfile]:
    history: dict[str, list[dict[str, float | str]]] = defaultdict(list)
    profiles: list[TeamStyleProfile] = []
    for match in sorted(matches, key=lambda item: item.kickoff_utc):
        for team_id in (match.home_team_id, match.away_team_id):
            profiles.append(_style(team_id, match.canonical_match_id, history[team_id]))
        if match.is_finished:
            _append_style_inputs(history, match)
    return profiles


def _append_style_inputs(history: dict[str, list[dict[str, float | str]]], match: CanonicalMatch) -> None:
    assert match.home_goals is not None and match.away_goals is not None
    home_shots = match.stats.get("home_shots")
    away_shots = match.stats.get("away_shots")
    home_corners = match.stats.get("home_corners")
    away_corners = match.stats.get("away_corners")
    total_goals = match.home_goals + match.away_goals
    history[match.home_team_id].append(
        {
            "venue": "home",
            "goals_for": float(match.home_goals),
            "goals_against": float(match.away_goals),
            "shots_for": home_shots if home_shots is not None else float(match.home_goals),
            "corners_for": home_corners if home_corners is not None else 0.0,
            "corners_against": away_corners if away_corners is not None else 0.0,
            "total_goals": float(total_goals),
        }
    )
    history[match.away_team_id].append(
        {
            "venue": "away",
            "goals_for": float(match.away_goals),
            "goals_against": float(match.home_goals),
            "shots_for": away_shots if away_shots is not None else float(match.away_goals),
            "corners_for": away_corners if away_corners is not None else 0.0,
            "corners_against": home_corners if home_corners is not None else 0.0,
            "total_goals": float(total_goals),
        }
    )


def _style(team_id: str, as_of_match_id: str, rows: list[dict[str, float | str]]) -> TeamStyleProfile:
    if not rows:
        return TeamStyleProfile(team_id, as_of_match_id, 0, None, None, None, None, None, None, None, None, None, None, None)
    home_rows = [row for row in rows if row["venue"] == "home"]
    away_rows = [row for row in rows if row["venue"] == "away"]
    goals_against = _mean(rows, "goals_against")
    return TeamStyleProfile(
        team_id=team_id,
        as_of_match_id=as_of_match_id,
        sample_size=len(rows),
        attack_volume=_mean(rows, "shots_for"),
        defensive_stability=None if goals_against is None else 1 / (1 + goals_against),
        home_attacking_directness=_mean(home_rows, "goals_for"),
        away_defensive_weakness=_mean(away_rows, "goals_against"),
        high_scoring_tendency=_share(rows, lambda row: float(row["total_goals"]) > 2.5),
        low_block_tendency=_share(rows, lambda row: float(row["total_goals"]) <= 2.0),
        comeback_resilience=None,
        favorite_pressure_handling=None,
        underdog_spoiler_tendency=None,
        set_piece_strength=_mean(rows, "corners_for"),
        set_piece_weakness=_mean(rows, "corners_against"),
    )


def _mean(rows: list[dict[str, float | str]], key: str) -> float | None:
    if not rows:
        return None
    values = [float(row[key]) for row in rows if row.get(key) is not None]
    return float(mean(values)) if values else None


def _share(rows: list[dict[str, float | str]], predicate) -> float | None:
    if not rows:
        return None
    return sum(1 for row in rows if predicate(row)) / len(rows)
