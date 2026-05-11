from __future__ import annotations

from io import StringIO

from fp.data_sources.football_data_co_uk import parse_csv
from fp.features.matchup import build_matchup_features
from fp.features.set_pieces import build_set_piece_profiles
from fp.features.team_style import build_team_style_profiles


def test_set_piece_profiles_mark_unavailable_until_prior_corner_data_exists() -> None:
    csv_text = """Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HC,AC
E0,01/08/2023,15:00,Alpha,Beta,1,0,H,5,2
E0,08/08/2023,15:00,Beta,Alpha,0,2,A,3,7
"""
    matches = parse_csv(StringIO(csv_text), season_label="2023-2024")
    profiles = build_set_piece_profiles(matches)

    first_match_profiles = [profile for profile in profiles if profile.as_of_match_id == matches[0].canonical_match_id]
    second_alpha = [
        profile
        for profile in profiles
        if profile.as_of_match_id == matches[1].canonical_match_id and profile.team_id == matches[1].away_team_id
    ][0]
    assert all(not profile.available for profile in first_match_profiles)
    assert second_alpha.available
    assert second_alpha.corners_won == 5.0
    assert second_alpha.corner_defense_weakness == 2.0


def test_style_profiles_and_matchup_are_pre_match() -> None:
    csv_text = """Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HS,AS,HC,AC
E0,01/08/2023,15:00,Alpha,Beta,2,0,H,11,4,6,2
E0,08/08/2023,15:00,Gamma,Delta,1,3,A,6,12,1,8
E0,15/08/2023,15:00,Alpha,Delta,0,0,D,9,8,5,5
"""
    matches = parse_csv(StringIO(csv_text), season_label="2023-2024")
    profiles = build_team_style_profiles(matches)
    target_id = matches[2].canonical_match_id
    target_profiles = [profile for profile in profiles if profile.as_of_match_id == target_id]
    home_profile = [profile for profile in target_profiles if profile.team_id == matches[2].home_team_id][0]
    away_profile = [profile for profile in target_profiles if profile.team_id == matches[2].away_team_id][0]
    matchup = build_matchup_features(home_profile, away_profile)

    assert home_profile.sample_size == 1
    assert away_profile.sample_size == 1
    assert matchup["canonical_match_id"] == target_id
    assert matchup["set_piece_edge_home"] == 5.0
