from __future__ import annotations

from datetime import UTC, datetime
from io import StringIO

from fp.data_sources.football_data_co_uk import parse_csv
from fp.league.personality import build_league_profiles, build_pre_match_league_profile_rows
from fp.league.profiles import profile_to_feature_dict


def test_build_league_personality_profile_from_finished_history() -> None:
    csv_text = """Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,B365H,B365D,B365A
E0,01/08/2023,15:00,Alpha,Beta,2,0,H,1.80,3.50,4.50
E0,08/08/2023,15:00,Gamma,Delta,1,1,D,2.10,3.20,3.80
E0,15/08/2023,15:00,Eta,Theta,0,3,A,2.00,3.40,4.00
"""
    matches = parse_csv(StringIO(csv_text), season_label="2023-2024")
    profile = build_league_profiles(matches, as_of=datetime(2023, 9, 1, tzinfo=UTC))[0]
    features = profile_to_feature_dict(profile)

    assert profile.sample_size == 3
    assert profile.avg_home_goals == 1.0
    assert profile.avg_away_goals == 4 / 3
    assert profile.home_win_rate == 1 / 3
    assert profile.draw_rate == 1 / 3
    assert profile.away_win_rate == 1 / 3
    assert profile.over_2_5_rate == 1 / 3
    assert profile.btts_rate == 1 / 3
    assert profile.favorite_win_rate == 1 / 3
    assert profile.upset_rate == 1 / 3
    assert features["league_sample_size"] == 3


def test_pre_match_league_rows_do_not_use_target_match() -> None:
    csv_text = """Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR
E0,01/08/2023,15:00,Alpha,Beta,2,0,H
E0,08/08/2023,15:00,Gamma,Delta,1,1,D
"""
    matches = parse_csv(StringIO(csv_text), season_label="2023-2024")
    rows = build_pre_match_league_profile_rows(matches)

    assert rows[0]["league_profile"] is None
    assert rows[0]["max_input_kickoff_utc"] is None
    assert rows[1]["league_profile"].sample_size == 1
    assert rows[1]["max_input_kickoff_utc"] < rows[1]["kickoff_utc"]
