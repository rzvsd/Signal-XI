from fp.data_sources.live_normalizers import api_football_fixtures_to_canonical, football_data_org_matches_to_canonical


def test_football_data_org_matches_to_canonical() -> None:
    payload = {
        "matches": [
            {
                "id": 1,
                "utcDate": "2026-05-10T15:00:00Z",
                "status": "TIMED",
                "area": {"code": "ENG"},
                "competition": {"name": "Premier League"},
                "season": {"startDate": "2025-08-01", "endDate": "2026-05-31"},
                "homeTeam": {"name": "Arsenal FC"},
                "awayTeam": {"name": "Brighton & Hove Albion FC"},
                "score": {"fullTime": {"home": None, "away": None}},
            }
        ]
    }

    matches = football_data_org_matches_to_canonical(payload, "raw.json")

    assert len(matches) == 1
    assert matches[0].status == "SCHEDULED"
    assert matches[0].raw_snapshot_path == "raw.json"
    assert matches[0].competition_id == "competition:eng:premier-league"
    assert matches[0].away_team_id == "team:eng:brighton-and-hove-albion"


def test_api_football_fixtures_to_canonical_finished() -> None:
    payload = {
        "response": [
            {
                "fixture": {
                    "id": 42,
                    "date": "2026-05-10T15:00:00+00:00",
                    "status": {"short": "FT"},
                },
                "league": {"name": "Premier League", "country": "England", "season": 2025},
                "teams": {"home": {"name": "Man Utd"}, "away": {"name": "Brighton"}},
                "goals": {"home": 2, "away": 1},
            }
        ]
    }

    matches = api_football_fixtures_to_canonical(payload, "api.json")

    assert len(matches) == 1
    assert matches[0].status == "FINISHED"
    assert matches[0].home_goals == 2
    assert matches[0].away_goals == 1
    assert matches[0].source_match_id == "api-football:42"
    assert matches[0].home_team_id == "team:eng:manchester-united"
    assert matches[0].away_team_id == "team:eng:brighton-and-hove-albion"
