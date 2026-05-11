from fp.models.poisson import PoissonGoalModel


def test_poisson_prediction_probabilities_are_valid() -> None:
    model = PoissonGoalModel()
    prediction = model.predict_match("Home", "Away")
    one_x_two = prediction.probabilities["HOME"] + prediction.probabilities["DRAW"] + prediction.probabilities["AWAY"]
    assert abs(one_x_two - 1) < 1e-9
    assert 0 <= prediction.probabilities["OVER_2_5"] <= 1
    assert prediction.home_expected_goals > 0

