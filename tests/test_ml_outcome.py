from fp.api.services import ProductReadService
from fp.models.ml_outcome import MLOutcomeModel
from fp.sample_data import sample_training_rows


def test_ml_outcome_fallback_probability_vector() -> None:
    rows = sample_training_rows()
    model = MLOutcomeModel().fit(rows)
    prediction = model.predict_1x2({"home_team_id": "a", "away_team_id": "b"})
    assert set(prediction.probabilities) == {"HOME", "DRAW", "AWAY"}
    assert abs(sum(prediction.probabilities.values()) - 1) < 0.00001


def test_service_training_includes_ml_outcome() -> None:
    payload = ProductReadService().train_baseline()
    assert "ml_outcome" in payload["models"]
    assert "ml_outcome" in payload["sample_prediction"]


def test_benchmark_includes_ml_outcome() -> None:
    payload = ProductReadService().educational_benchmark()
    assert "ml_outcome" in payload["metrics"]


def test_ml_prediction_does_not_read_target_match_goals() -> None:
    rows = [
        {
            "kickoff_utc": f"2025-01-{index:02d}",
            "home_team_id": "A" if index % 2 else "B",
            "away_team_id": "B" if index % 2 else "A",
            "home_goals": index % 4,
            "away_goals": (index + 1) % 3,
        }
        for index in range(1, 13)
    ]
    model = MLOutcomeModel().fit(rows)
    base = {"home_team_id": "A", "away_team_id": "B"}
    with_goals = base | {"home_goals": 9, "away_goals": 0}

    assert model.predict_1x2(base).probabilities == model.predict_1x2(with_goals).probabilities
