from __future__ import annotations

from datetime import UTC, datetime

from fp.canonical.ids import canonical_match_id, canonical_team_id
from fp.canonical.schemas import CanonicalMatch


COMPETITION_ID = "competition:eng:sample-premier-league"
SEASON_ID = "season:2025-2026"


def sample_matches() -> list[CanonicalMatch]:
    teams = {
        name: canonical_team_id(name, "ENG")
        for name in ("Arsenal", "Brighton", "Liverpool", "Tottenham", "Chelsea", "Everton")
    }
    raw = [
        ("2025-08-01T15:00:00+00:00", "Arsenal", "Brighton", 2, 0, 8, 3),
        ("2025-08-02T15:00:00+00:00", "Liverpool", "Tottenham", 3, 1, 7, 4),
        ("2025-08-09T15:00:00+00:00", "Brighton", "Chelsea", 1, 1, 5, 5),
        ("2025-08-10T15:00:00+00:00", "Everton", "Arsenal", 0, 2, 2, 6),
        ("2025-08-16T15:00:00+00:00", "Tottenham", "Chelsea", 2, 2, 6, 4),
        ("2025-08-17T15:00:00+00:00", "Liverpool", "Everton", 2, 0, 9, 2),
    ]
    matches: list[CanonicalMatch] = []
    for index, (kickoff_raw, home, away, hg, ag, hc, ac) in enumerate(raw, start=1):
        kickoff = datetime.fromisoformat(kickoff_raw)
        home_id = teams[home]
        away_id = teams[away]
        matches.append(
            CanonicalMatch(
                canonical_match_id=canonical_match_id(COMPETITION_ID, SEASON_ID, kickoff, home_id, away_id),
                competition_id=COMPETITION_ID,
                season_id=SEASON_ID,
                kickoff_utc=kickoff,
                home_team_id=home_id,
                away_team_id=away_id,
                home_team_name=home,
                away_team_name=away,
                home_goals=hg,
                away_goals=ag,
                status="FINISHED",
                source_system="sample",
                source_match_id=f"sample:{index}",
                stats={
                    "home_corners": float(hc),
                    "away_corners": float(ac),
                    "home_shots": float(hc + hg + 3),
                    "away_shots": float(ac + ag + 2),
                },
                odds={"home": 1.95, "draw": 3.4, "away": 4.2},
            )
        )
    upcoming_kickoff = datetime(2026, 8, 15, 15, tzinfo=UTC)
    matches.append(
        CanonicalMatch(
            canonical_match_id="sample-match-1",
            competition_id=COMPETITION_ID,
            season_id="season:2026-2027",
            kickoff_utc=upcoming_kickoff,
            home_team_id=teams["Arsenal"],
            away_team_id=teams["Brighton"],
            home_team_name="Arsenal",
            away_team_name="Brighton",
            home_goals=None,
            away_goals=None,
            status="SCHEDULED",
            source_system="sample",
            source_match_id="sample:upcoming:1",
            odds={"home": 1.92, "draw": 3.55, "away": 4.4},
        )
    )
    return matches


def sample_training_rows() -> list[dict[str, object]]:
    return [
        {
            "kickoff_utc": match.kickoff_utc,
            "home_team_id": match.home_team_id,
            "away_team_id": match.away_team_id,
            "home_team": match.home_team_name,
            "away_team": match.away_team_name,
            "home_goals": match.home_goals,
            "away_goals": match.away_goals,
            "home_shots": match.stats.get("home_shots"),
            "away_shots": match.stats.get("away_shots"),
            "home_corners": match.stats.get("home_corners"),
            "away_corners": match.stats.get("away_corners"),
            "date": match.kickoff_utc.isoformat(),
        }
        for match in sample_matches()
        if match.is_finished
    ]
