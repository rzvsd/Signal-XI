from fp.backtest.ensemble_optimizer import optimize_bluebook_ensemble
from fp.models.bluebook_ensemble import BluebookMarketEnsemble


def test_optimizer_runs_epochs_without_changing_production_weights() -> None:
    rows = []
    teams = ["team:eng:a", "team:eng:b", "team:eng:c", "team:eng:d"]
    scores = [(2, 1), (1, 1), (0, 2), (3, 1), (1, 0), (2, 2)]
    for index in range(18):
        home_goals, away_goals = scores[index % len(scores)]
        rows.append(
            {
                "canonical_match_id": f"match:{index}",
                "kickoff_utc": f"2024-08-{index + 1:02d}T15:00:00Z",
                "competition_id": "competition:test",
                "season_id": "season:test",
                "home_team_id": teams[index % len(teams)],
                "away_team_id": teams[(index + 1) % len(teams)],
                "home_goals": home_goals,
                "away_goals": away_goals,
                "odds_home": 2.0,
                "odds_draw": 3.2,
                "odds_away": 3.7,
            }
        )

    report = optimize_bluebook_ensemble(
        rows,
        markets=["1X2", "BTTS"],
        season_ids=["season:test"],
        competition_id="competition:test",
        epochs=5,
        min_train_matches=6,
        seed=7,
    )

    assert report["run_status"] == "READY"
    assert report["research_only"] is True
    assert report["markets"]["1X2"]["epochs_evaluated"] == 5
    assert report["markets"]["1X2"]["best"]["weights"]
    assert report["markets"]["1X2"]["baseline"]["weight_source"] == "production_baseline_holdout"
    assert report["markets"]["1X2"]["tested_games"] == 12
    assert report["markets"]["1X2"]["optimization_games"] == 8
    assert report["markets"]["1X2"]["holdout_games"] == 4
    assert report["markets"]["1X2"]["best_optimization"]["weights"]
    assert report["markets"]["1X2"]["accuracy_lean"]["status"] in {"ACCURACY_LEAN_ONLY", "NO_ACCURACY_LEAN"}
    assert report["markets"]["1X2"]["accuracy_lean"]["candidates"]
    assert report["markets"]["BTTS"]["accuracy_lean"] is None
    assert report["markets"]["BTTS"]["best"]["roi"] is None


def test_optimizer_reports_no_data_when_limits_remove_all_games() -> None:
    rows = [
        {
            "canonical_match_id": f"match:{index}",
            "kickoff_utc": f"2024-08-{index + 1:02d}T15:00:00Z",
            "competition_id": "competition:test",
            "season_id": "season:test",
            "home_team_id": "team:eng:a",
            "away_team_id": "team:eng:b",
            "home_goals": 1,
            "away_goals": 0,
        }
        for index in range(8)
    ]

    report = optimize_bluebook_ensemble(
        rows,
        markets=["1X2"],
        season_ids=["season:test"],
        competition_id="competition:test",
        epochs=3,
        min_train_matches=2,
        max_test_matches=0,
    )

    assert report["run_status"] == "NO_DATA"
    assert report["markets"]["1X2"]["run_status"] == "NO_DATA"
    assert report["markets"]["1X2"]["tested_games"] == 0


def test_bluebook_ensemble_includes_new_1x2_statistical_channels() -> None:
    rows = []
    teams = ["team:eng:a", "team:eng:b", "team:eng:c", "team:eng:d"]
    scores = [(2, 1), (1, 1), (0, 2), (3, 1), (1, 0), (2, 2)]
    for index in range(16):
        home_goals, away_goals = scores[index % len(scores)]
        rows.append(
            {
                "canonical_match_id": f"match:{index}",
                "kickoff_utc": f"2024-08-{index + 1:02d}T15:00:00Z",
                "competition_id": "competition:test",
                "season_id": "season:test",
                "home_team_id": teams[index % len(teams)],
                "away_team_id": teams[(index + 1) % len(teams)],
                "home_goals": home_goals,
                "away_goals": away_goals,
                "home_shots": 10 + home_goals + (index % 3),
                "away_shots": 8 + away_goals + (index % 2),
                "home_corners": 4 + (index % 4),
                "away_corners": 3 + (index % 3),
            }
        )

    result = BluebookMarketEnsemble().fit(rows[:-1]).predict(rows[-1]).markets["1X2"]

    assert result.channels["skellam"].status == "READY"
    assert result.channels["davidson"].status == "READY"
    assert result.channels["dirichlet_result_rates"].status == "READY"
    assert result.channels["venue_split_form"].status == "READY"
    assert result.channels["rest_context"].status == "READY_PROXY"
    assert result.channels["chance_balance"].status == "READY_PROXY"
    for channel_name in (
        "skellam",
        "davidson",
        "dirichlet_result_rates",
        "venue_split_form",
        "rest_context",
        "chance_balance",
    ):
        probabilities = result.channels[channel_name].probabilities
        assert probabilities is not None
        assert set(probabilities) == {"HOME", "DRAW", "AWAY"}
        assert round(sum(probabilities.values()), 7) == 1.0
