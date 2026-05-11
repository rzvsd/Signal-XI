from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from fp.canonical.ids import canonical_match_id, canonical_team_id
from fp.canonical.schemas import CanonicalMatch
from fp.canonical.validators import ValidationError, validate_match


def _match() -> CanonicalMatch:
    home = canonical_team_id("Home FC", "ENG")
    away = canonical_team_id("Away FC", "ENG")
    kickoff = datetime(2024, 1, 1, 15, tzinfo=UTC)
    return CanonicalMatch(
        canonical_match_id=canonical_match_id("competition:eng:test", "season:2023-2024", kickoff, home, away),
        competition_id="competition:eng:test",
        season_id="season:2023-2024",
        kickoff_utc=kickoff,
        home_team_id=home,
        away_team_id=away,
        home_team_name="Home FC",
        away_team_name="Away FC",
        home_goals=1,
        away_goals=0,
        status="FINISHED",
        source_system="test",
        source_match_id="test:1",
    )


def test_validate_match_accepts_clean_finished_match() -> None:
    validate_match(_match())


def test_validate_match_rejects_finished_match_without_goals() -> None:
    with pytest.raises(ValidationError):
        validate_match(replace(_match(), home_goals=None))


def test_validate_match_rejects_same_team() -> None:
    match = _match()
    with pytest.raises(ValidationError):
        validate_match(replace(match, away_team_id=match.home_team_id))

