from fp.data_sources.odds_normalizers import odds_api_events_to_normalized


def test_odds_api_events_to_normalized_best_prices_and_clean_probabilities() -> None:
    payload = [
        {
            "id": "event-1",
            "sport_key": "soccer_epl",
            "commence_time": "2026-05-10T15:00:00Z",
            "home_team": "Arsenal",
            "away_team": "Brighton",
            "bookmakers": [
                {
                    "key": "book-a",
                    "markets": [
                        {
                            "key": "h2h",
                            "outcomes": [
                                {"name": "Arsenal", "price": 2.1},
                                {"name": "Draw", "price": 3.4},
                                {"name": "Brighton", "price": 3.8},
                            ],
                        }
                    ],
                },
                {
                    "key": "book-b",
                    "markets": [
                        {
                            "key": "h2h",
                            "outcomes": [
                                {"name": "Arsenal", "price": 2.2},
                                {"name": "Draw", "price": 3.3},
                                {"name": "Brighton", "price": 3.9},
                            ],
                        }
                    ],
                },
            ],
        }
    ]

    events = odds_api_events_to_normalized(payload, "raw/odds.json")

    assert len(events) == 1
    assert events[0].best_decimal_odds == {"HOME": 2.2, "DRAW": 3.4, "AWAY": 3.9}
    assert events[0].best_bookmakers == {"HOME": "book-b", "DRAW": "book-a", "AWAY": "book-b"}
    assert abs(sum(events[0].clean_probabilities.values()) - 1.0) < 0.00001
    assert events[0].bookmaker_count == 2
    assert events[0].raw_snapshot_path == "raw/odds.json"
