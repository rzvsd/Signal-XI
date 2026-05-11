from datetime import datetime, timezone

import pytest

from fp.canonical.ids import normalize_name, team_id
from fp.features.leakage import assert_pre_match_feature
from fp.features.matchup import style_matchup
from fp.features.rolling import rolling_team_form
from fp.features.team_style import team_style_from_form
from fp.league.personality import build_league_profile


def test_canonical_team_normalization() -> None:
    assert normalize_name("Manchester United FC") == "manchester-united"
    assert team_id("Manchester United FC") == "team:manchester-united"


def test_leakage_rejects_late_forecast() -> None:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        assert_pre_match_feature(now, datetime(2026, 1, 3, tzinfo=timezone.utc), datetime(2026, 1, 2, tzinfo=timezone.utc))


def test_rolling_style_matchup_and_league_profile() -> None:
    matches = [
        {"date": "2024-01-01", "home_team": "A", "away_team": "B", "home_goals": 2, "away_goals": 1},
        {"date": "2024-01-08", "home_team": "B", "away_team": "A", "home_goals": 0, "away_goals": 0},
    ]
    form = rolling_team_form(matches, "A", "2024-02-01")
    style = team_style_from_form(form)
    matchup = style_matchup(style, style)
    profile = build_league_profile(matches)
    assert form["sample_size"] == 2
    assert "home_attack_vs_away_defense" in matchup
    assert profile["sample_size"] == 2

