from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import mean

from fp.canonical.schemas import CanonicalMatch


def set_piece_features(row: dict) -> dict[str, float | bool | str | None]:
    available = any(key in row for key in ("corners_won", "corners_conceded", "set_piece_goals_for"))
    return {
        "set_piece_data_available": available,
        "corners_won": row.get("corners_won"),
        "corners_conceded": row.get("corners_conceded"),
        "set_piece_goals_for": row.get("set_piece_goals_for"),
        "set_piece_goals_against": row.get("set_piece_goals_against"),
    }


@dataclass(frozen=True)
class SetPieceProfile:
    team_id: str
    as_of_match_id: str
    available: bool
    sample_size: int
    corners_won: float | None = None
    corners_conceded: float | None = None
    corner_defense_weakness: float | None = None
    data_notes: tuple[str, ...] = ()


def build_set_piece_profiles(matches: list[CanonicalMatch]) -> list[SetPieceProfile]:
    history: dict[str, list[dict[str, float]]] = defaultdict(list)
    profiles: list[SetPieceProfile] = []
    for match in sorted(matches, key=lambda item: item.kickoff_utc):
        for team_id in (match.home_team_id, match.away_team_id):
            profiles.append(_profile(team_id, match.canonical_match_id, history[team_id]))
        if match.is_finished and {"home_corners", "away_corners"} <= match.stats.keys():
            history[match.home_team_id].append(
                {"corners_won": match.stats["home_corners"], "corners_conceded": match.stats["away_corners"]}
            )
            history[match.away_team_id].append(
                {"corners_won": match.stats["away_corners"], "corners_conceded": match.stats["home_corners"]}
            )
    return profiles


def _profile(team_id: str, as_of_match_id: str, prior: list[dict[str, float]]) -> SetPieceProfile:
    if not prior:
        return SetPieceProfile(
            team_id=team_id,
            as_of_match_id=as_of_match_id,
            available=False,
            sample_size=0,
            data_notes=("corner data unavailable from prior matches",),
        )
    corners_won = mean(item["corners_won"] for item in prior)
    corners_conceded = mean(item["corners_conceded"] for item in prior)
    return SetPieceProfile(
        team_id=team_id,
        as_of_match_id=as_of_match_id,
        available=True,
        sample_size=len(prior),
        corners_won=float(corners_won),
        corners_conceded=float(corners_conceded),
        corner_defense_weakness=float(corners_conceded),
    )
