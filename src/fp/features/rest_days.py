from __future__ import annotations

from datetime import date

from fp.canonical.schemas import CanonicalMatch


def rest_days(previous_match_date: date | None, kickoff_date: date) -> int | None:
    if previous_match_date is None:
        return None
    return max(0, (kickoff_date - previous_match_date).days)


def build_rest_day_features(matches: list[CanonicalMatch]) -> list[dict[str, object]]:
    last_played: dict[str, object] = {}
    rows: list[dict[str, object]] = []
    for match in sorted(matches, key=lambda item: item.kickoff_utc):
        home_previous = last_played.get(match.home_team_id)
        away_previous = last_played.get(match.away_team_id)
        max_input = max([d for d in (home_previous, away_previous) if d is not None], default=None)
        rows.append(
            {
                "canonical_match_id": match.canonical_match_id,
                "kickoff_utc": match.kickoff_utc,
                "home_rest_days": None
                if home_previous is None
                else float((match.kickoff_utc - home_previous).days),
                "away_rest_days": None
                if away_previous is None
                else float((match.kickoff_utc - away_previous).days),
                "max_input_kickoff_utc": max_input,
            }
        )
        if match.is_finished:
            last_played[match.home_team_id] = match.kickoff_utc
            last_played[match.away_team_id] = match.kickoff_utc
    return rows
