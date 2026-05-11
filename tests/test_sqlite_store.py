from pathlib import Path

from fp.config import Settings
from fp.data_sources.odds_normalizers import NormalizedOddsEvent
from fp.sample_data import sample_matches
from fp.storage.sqlite_store import SQLiteStore


def test_sqlite_store_persists_matches_and_payloads(tmp_path: Path) -> None:
    store = SQLiteStore(Settings(database_url=f"sqlite:///{tmp_path / 'signal_xi.db'}"))
    matches = sample_matches()

    store.upsert_matches(matches)
    store.upsert_payload("predictions", "sample-match-1", {"recommendation_flag": "NO_SIGNAL"})
    store.upsert_payload("reviews", "sample-match-1", {"labels": ["GOOD_PREDICTION_GOOD_OUTCOME"]})
    store.upsert_paper_bet(
        {
            "bet_id": "paper:test",
            "canonical_match_id": matches[0].canonical_match_id,
            "selection_key": "HOME",
            "decimal_odds": 2.0,
            "stake_amount": 10.0,
            "model_probability": 0.55,
            "recommendation_flag": "VALUE_CANDIDATE",
            "status": "OPEN",
            "profit_loss": 0.0,
        }
    )
    odds_rows = store.upsert_odds_events(
        provider="the-odds-api",
        observed_at="2026-05-05T12:00:00+00:00",
        events=[
            NormalizedOddsEvent(
                source_event_id="event-1",
                sport_key="soccer_epl",
                commence_time="2026-05-10T15:00:00+00:00",
                home_team="Arsenal",
                away_team="Brighton",
                best_decimal_odds={"HOME": 2.2, "DRAW": 3.4, "AWAY": 3.9},
                best_bookmakers={"HOME": "book-b", "DRAW": "book-a", "AWAY": "book-b"},
                clean_probabilities={"HOME": 0.45, "DRAW": 0.28, "AWAY": 0.27},
                overround=1.03,
                bookmaker_count=2,
                raw_snapshot_path="raw/odds.json",
            )
        ],
    )

    counts = store.counts()
    assert counts["matches"] == len(matches)
    assert counts["predictions"] == 1
    assert counts["reviews"] == 1
    assert counts["paper_bets"] == 1
    assert counts["odds_snapshots"] == 3
    assert odds_rows == 3
    odds_snapshot = store.list_odds_snapshots(limit=1)[0]
    assert odds_snapshot["provider"] == "the-odds-api"
    assert odds_snapshot["selection_key"] in {"HOME", "DRAW", "AWAY"}
    assert len(store.list_matches(status="SCHEDULED")) == 1
    assert store.get_match(matches[0].canonical_match_id).home_team_name == matches[0].home_team_name
    assert store.get_payload("predictions", "sample-match-1")["recommendation_flag"] == "NO_SIGNAL"
    assert store.list_payloads("predictions")[0]["recommendation_flag"] == "NO_SIGNAL"
    assert store.list_teams(search="Arsenal")[0]["team_name"] == "Arsenal"
    assert store.league_summaries()[0]["match_count"] == len(matches) - 1
    assert store.data_quality_summary()["total_matches"] == len(matches)
    assert store.list_paper_bets(status="OPEN")[0]["bet_id"] == "paper:test"
    assert store.paper_bet_summary()["bet_count"] == 1
    assert store.paper_bet_summary_since("2000-01-01T00:00:00+00:00")["bet_count"] == 1
    training_rows = store.training_rows()
    assert len(training_rows) == len(matches) - 1
    assert {"home_team_id", "away_team_id", "home_goals", "away_goals"}.issubset(training_rows[0])
