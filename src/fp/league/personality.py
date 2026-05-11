from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from statistics import mean, pstdev

from fp.canonical.schemas import CanonicalMatch


@dataclass(frozen=True)
class LeaguePersonalityProfile:
    competition_id: str
    season_id: str
    avg_home_goals: float
    avg_away_goals: float
    home_win_rate: float
    draw_rate: float
    away_win_rate: float
    over_2_5_rate: float
    btts_rate: float
    favorite_win_rate: float | None
    upset_rate: float | None
    home_advantage_factor: float
    goal_volatility: float
    calibration_gap: float | None
    market_efficiency_score: float | None
    sample_size: int
    profile_version: str
    as_of_date: datetime


def build_league_profiles(
    matches: list[CanonicalMatch],
    *,
    as_of: datetime | None = None,
    min_sample_size: int = 1,
    profile_version: str = "offline-mvp-v1",
) -> list[LeaguePersonalityProfile]:
    if as_of is None:
        as_of = datetime.now(UTC)
    eligible = [match for match in matches if match.is_finished and match.kickoff_utc < as_of]
    grouped: dict[tuple[str, str], list[CanonicalMatch]] = defaultdict(list)
    for match in eligible:
        grouped[(match.competition_id, match.season_id)].append(match)
    return [
        _profile(group_matches, as_of=as_of, profile_version=profile_version)
        for group_matches in grouped.values()
        if len(group_matches) >= min_sample_size
    ]


def build_league_profile(matches: list[dict], competition_id: str = "league") -> dict[str, float | str | int]:
    """Small dict-based helper for offline samples and smoke tests."""
    finished = [
        match
        for match in matches
        if match.get("home_goals") is not None and match.get("away_goals") is not None
    ]
    sample = len(finished)
    if sample == 0:
        return {
            "competition_id": competition_id,
            "avg_home_goals": 1.4,
            "avg_away_goals": 1.1,
            "draw_rate": 0.25,
            "over_2_5_rate": 0.5,
            "btts_rate": 0.5,
            "goal_volatility": 0.0,
            "sample_size": 0,
            "profile_version": "league_personality_v1",
        }
    home_goals = [int(match["home_goals"]) for match in finished]
    away_goals = [int(match["away_goals"]) for match in finished]
    totals = [home + away for home, away in zip(home_goals, away_goals, strict=True)]
    return {
        "competition_id": competition_id,
        "avg_home_goals": sum(home_goals) / sample,
        "avg_away_goals": sum(away_goals) / sample,
        "home_win_rate": sum(home > away for home, away in zip(home_goals, away_goals, strict=True)) / sample,
        "draw_rate": sum(home == away for home, away in zip(home_goals, away_goals, strict=True)) / sample,
        "away_win_rate": sum(home < away for home, away in zip(home_goals, away_goals, strict=True)) / sample,
        "over_2_5_rate": sum(total > 2.5 for total in totals) / sample,
        "btts_rate": sum(home > 0 and away > 0 for home, away in zip(home_goals, away_goals, strict=True)) / sample,
        "goal_volatility": max(totals) - min(totals) if totals else 0,
        "sample_size": sample,
        "profile_version": "league_personality_v1",
    }


def build_pre_match_league_profile_rows(matches: list[CanonicalMatch], *, min_sample_size: int = 1) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for match in sorted(matches, key=lambda item: item.kickoff_utc):
        prior = [
            candidate
            for candidate in matches
            if candidate.competition_id == match.competition_id
            and candidate.season_id == match.season_id
            and candidate.is_finished
            and candidate.kickoff_utc < match.kickoff_utc
        ]
        profile = _profile(prior, as_of=match.kickoff_utc, profile_version="offline-mvp-v1") if len(prior) >= min_sample_size else None
        rows.append(
            {
                "canonical_match_id": match.canonical_match_id,
                "kickoff_utc": match.kickoff_utc,
                "max_input_kickoff_utc": max((item.kickoff_utc for item in prior), default=None),
                "league_profile": profile,
            }
        )
    return rows


def _profile(matches: list[CanonicalMatch], *, as_of: datetime, profile_version: str) -> LeaguePersonalityProfile:
    home_goals = [match.home_goals for match in matches if match.home_goals is not None]
    away_goals = [match.away_goals for match in matches if match.away_goals is not None]
    goal_totals = [home + away for home, away in zip(home_goals, away_goals)]
    favorite_results = [_favorite_result(match) for match in matches]
    favorite_results = [result for result in favorite_results if result is not None]
    favorite_win_rate = _rate(favorite_results, "favorite") if favorite_results else None
    upset_rate = _rate(favorite_results, "underdog") if favorite_results else None
    odds_coverage = sum(1 for match in matches if {"home", "draw", "away"} <= match.odds.keys()) / len(matches)
    return LeaguePersonalityProfile(
        competition_id=matches[0].competition_id,
        season_id=matches[0].season_id,
        avg_home_goals=float(mean(home_goals)),
        avg_away_goals=float(mean(away_goals)),
        home_win_rate=sum(1 for match in matches if match.home_goals > match.away_goals) / len(matches),
        draw_rate=sum(1 for match in matches if match.home_goals == match.away_goals) / len(matches),
        away_win_rate=sum(1 for match in matches if match.home_goals < match.away_goals) / len(matches),
        over_2_5_rate=sum(1 for total in goal_totals if total > 2.5) / len(goal_totals),
        btts_rate=sum(1 for match in matches if match.home_goals and match.away_goals and match.home_goals > 0 and match.away_goals > 0) / len(matches),
        favorite_win_rate=favorite_win_rate,
        upset_rate=upset_rate,
        home_advantage_factor=float(mean(home_goals) - mean(away_goals)),
        goal_volatility=float(pstdev(goal_totals)) if len(goal_totals) > 1 else 0.0,
        calibration_gap=None,
        market_efficiency_score=float(odds_coverage) if favorite_results else None,
        sample_size=len(matches),
        profile_version=profile_version,
        as_of_date=as_of,
    )


def _favorite_result(match: CanonicalMatch) -> str | None:
    if not {"home", "draw", "away"} <= match.odds.keys() or match.home_goals is None or match.away_goals is None:
        return None
    favorite = min(("home", "draw", "away"), key=lambda key: match.odds[key])
    if match.home_goals > match.away_goals:
        actual = "home"
    elif match.home_goals < match.away_goals:
        actual = "away"
    else:
        actual = "draw"
    if favorite == actual:
        return "favorite"
    if actual == "draw":
        return "draw"
    return "underdog"


def _rate(values: list[str], target: str) -> float:
    return sum(1 for value in values if value == target) / len(values)
