from __future__ import annotations

from collections import defaultdict, deque
from statistics import mean

from fp.canonical.schemas import CanonicalMatch


def rolling_team_form(matches: list[dict], team: str, before_date: str, window: int = 5) -> dict[str, float]:
    prior = [
        m
        for m in matches
        if m.get("date", "") < before_date and team in {m.get("home_team"), m.get("away_team")}
    ][-window:]
    points = goals_for = goals_against = 0
    for match in prior:
        home = match["home_team"] == team
        gf = int(match["home_goals"] if home else match["away_goals"])
        ga = int(match["away_goals"] if home else match["home_goals"])
        goals_for += gf
        goals_against += ga
        points += 3 if gf > ga else 1 if gf == ga else 0
    count = len(prior) or 1
    return {
        f"last_{window}_points_per_match": points / count,
        f"last_{window}_goals_for": goals_for / count,
        f"last_{window}_goals_against": goals_against / count,
        "sample_size": len(prior),
    }


def build_rolling_features(matches: list[CanonicalMatch], windows: tuple[int, ...] = (5, 10)) -> list[dict[str, object]]:
    """Build pre-match rolling goal/form features using only prior finished matches."""
    history: dict[str, deque[dict[str, object]]] = defaultdict(deque)
    rows: list[dict[str, object]] = []
    for match in sorted(matches, key=lambda item: item.kickoff_utc):
        row: dict[str, object] = {
            "canonical_match_id": match.canonical_match_id,
            "kickoff_utc": match.kickoff_utc,
            "max_input_kickoff_utc": None,
            "input_match_ids": [],
        }
        input_dates = []
        input_ids = []
        for side, team_id in (("home", match.home_team_id), ("away", match.away_team_id)):
            team_history = list(history[team_id])
            for window in windows:
                recent = team_history[-window:]
                prefix = f"{side}_last_{window}"
                row[f"{prefix}_matches"] = len(recent)
                row[f"{prefix}_goals_for"] = _avg(recent, "goals_for")
                row[f"{prefix}_goals_against"] = _avg(recent, "goals_against")
                row[f"{prefix}_points"] = _avg(recent, "points")
            venue_recent = [item for item in team_history if item["venue"] == side][-max(windows) :]
            row[f"{side}_{side}_split_matches"] = len(venue_recent)
            row[f"{side}_{side}_split_goals_for"] = _avg(venue_recent, "goals_for")
            row[f"{side}_{side}_split_goals_against"] = _avg(venue_recent, "goals_against")
            input_dates.extend(item["kickoff_utc"] for item in team_history[-max(windows) :])
            input_ids.extend(item["canonical_match_id"] for item in team_history[-max(windows) :])
        if input_dates:
            row["max_input_kickoff_utc"] = max(input_dates)
            row["input_match_ids"] = sorted(set(input_ids))
        rows.append(row)
        if match.is_finished:
            _append_result(history, match)
    return rows


def _append_result(history: dict[str, deque[dict[str, object]]], match: CanonicalMatch) -> None:
    assert match.home_goals is not None and match.away_goals is not None
    home_points, away_points = _points(match.home_goals, match.away_goals)
    history[match.home_team_id].append(
        {
            "canonical_match_id": match.canonical_match_id,
            "kickoff_utc": match.kickoff_utc,
            "venue": "home",
            "goals_for": match.home_goals,
            "goals_against": match.away_goals,
            "points": home_points,
        }
    )
    history[match.away_team_id].append(
        {
            "canonical_match_id": match.canonical_match_id,
            "kickoff_utc": match.kickoff_utc,
            "venue": "away",
            "goals_for": match.away_goals,
            "goals_against": match.home_goals,
            "points": away_points,
        }
    )


def _points(home_goals: int, away_goals: int) -> tuple[int, int]:
    if home_goals > away_goals:
        return 3, 0
    if home_goals < away_goals:
        return 0, 3
    return 1, 1


def _avg(rows: list[dict[str, object]], key: str) -> float | None:
    if not rows:
        return None
    return float(mean(float(row[key]) for row in rows))
