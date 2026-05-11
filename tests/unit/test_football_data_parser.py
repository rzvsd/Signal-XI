from __future__ import annotations

from io import StringIO

from fp.data_sources.football_data_co_uk import parse_csv


def test_parse_football_data_csv_to_canonical_matches() -> None:
    csv_text = """Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HS,AS,HST,AST,HC,AC,B365H,B365D,B365A
E0,11/08/2023,20:00,Burnley,Man City,0,3,A,6,17,1,8,6,5,8.00,5.00,1.33
E0,12/08/2023,15:00,Arsenal,Nott'm Forest,2,1,H,15,6,7,2,8,3,1.18,7.00,15.00
"""
    matches = parse_csv(StringIO(csv_text), season_label="2023-2024")

    assert len(matches) == 2
    first = matches[0]
    assert first.competition_id == "competition:eng:premier-league"
    assert first.season_id == "season:2023-2024"
    assert first.status == "FINISHED"
    assert first.away_team_id == "team:eng:manchester-city"
    assert first.home_goals == 0
    assert first.away_goals == 3
    assert first.kickoff_utc.isoformat() == "2023-08-11T20:00:00+00:00"
    assert first.stats["home_corners"] == 6.0
    assert first.odds == {"home": 8.0, "draw": 5.0, "away": 1.33}


def test_parse_scheduled_match_without_final_score() -> None:
    csv_text = """Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR
E0,20/08/2023,14:00,Aston Villa,Everton,,,
"""
    match = parse_csv(StringIO(csv_text), season_label="2023-2024")[0]

    assert match.status == "SCHEDULED"
    assert match.home_goals is None
    assert match.away_goals is None
