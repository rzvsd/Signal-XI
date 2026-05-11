from __future__ import annotations

import unittest

from fp.models.calibration import calibration_table, fit_platt_calibrator, temperature_scale_multiclass
from fp.models.elo import EloEngine
from fp.models.ensemble import EnsembleModel
from fp.models.market import best_odds_by_selection, clean_market_probabilities
from fp.models.poisson import PoissonGoalModel


SAMPLE_MATCHES = [
    {"kickoff_utc": "2026-01-01", "home_team_id": "A", "away_team_id": "B", "home_goals": 2, "away_goals": 0},
    {"kickoff_utc": "2026-01-02", "home_team_id": "C", "away_team_id": "D", "home_goals": 1, "away_goals": 1},
    {"kickoff_utc": "2026-01-03", "home_team_id": "A", "away_team_id": "C", "home_goals": 3, "away_goals": 1},
    {"kickoff_utc": "2026-01-04", "home_team_id": "B", "away_team_id": "D", "home_goals": 0, "away_goals": 2},
    {"kickoff_utc": "2026-01-05", "home_team_id": "D", "away_team_id": "A", "home_goals": 1, "away_goals": 2},
    {"kickoff_utc": "2026-01-06", "home_team_id": "C", "away_team_id": "B", "home_goals": 2, "away_goals": 2},
]


class PoissonModelTests(unittest.TestCase):
    def test_predicts_core_markets_and_normalized_score_matrix(self) -> None:
        model = PoissonGoalModel(max_goals=8).fit(SAMPLE_MATCHES)
        prediction = model.predict_match("A", "B")

        self.assertGreater(prediction.expected_home_goals, 0)
        self.assertGreater(prediction.expected_away_goals, 0)
        self.assertAlmostEqual(sum(prediction.score_matrix.values()), 1.0, places=6)
        self.assertEqual(set(prediction.markets), {"1X2", "OU_2_5", "BTTS"})
        for market_prediction in prediction.markets.values():
            self.assertAlmostEqual(sum(market_prediction.probabilities.values()), 1.0, places=6)
        self.assertEqual(len(prediction.most_likely_scorelines), 5)


class EloEngineTests(unittest.TestCase):
    def test_winner_gains_and_loser_loses_elo(self) -> None:
        engine = EloEngine(default_rating=1500, k_factor=20, home_advantage=0)
        rating = engine.update_match(
            {"home_team_id": "A", "away_team_id": "B", "home_goals": 2, "away_goals": 0}
        )

        self.assertGreater(rating.post_home_elo, rating.pre_home_elo)
        self.assertLess(rating.post_away_elo, rating.pre_away_elo)

    def test_elo_1x2_probabilities_sum_to_one(self) -> None:
        engine = EloEngine().fit(SAMPLE_MATCHES)
        prediction = engine.predict_1x2("A", "B")

        self.assertEqual(set(prediction.probabilities), {"HOME", "DRAW", "AWAY"})
        self.assertAlmostEqual(sum(prediction.probabilities.values()), 1.0, places=6)
        self.assertGreater(prediction.probabilities["HOME"], prediction.probabilities["AWAY"])


class MarketAndCalibrationTests(unittest.TestCase):
    def test_market_probabilities_remove_overround(self) -> None:
        market = clean_market_probabilities({"HOME": 1.90, "DRAW": 3.40, "AWAY": 4.50})

        self.assertGreater(market.overround, 1.0)
        self.assertAlmostEqual(sum(market.probabilities.values()), 1.0, places=6)
        self.assertGreater(market.probabilities["HOME"], market.probabilities["AWAY"])

    def test_best_odds_by_selection(self) -> None:
        best = best_odds_by_selection(
            [
                {"selection_key": "HOME", "decimal_odds": 1.9},
                {"selection_key": "HOME", "decimal_odds": 1.95},
                {"selection_key": "DRAW", "decimal_odds": 3.4},
            ]
        )

        self.assertEqual(best["HOME"], 1.95)
        self.assertEqual(best["DRAW"], 3.4)

    def test_calibration_helpers_bound_outputs(self) -> None:
        calibrator = fit_platt_calibrator([0.2, 0.4, 0.8, 0.9], [0, 0, 1, 1], iterations=20)
        self.assertGreaterEqual(calibrator.predict(0.7), 0.0)
        self.assertLessEqual(calibrator.predict(0.7), 1.0)

        scaled = temperature_scale_multiclass({"HOME": 0.5, "DRAW": 0.25, "AWAY": 0.25}, temperature=1.4)
        self.assertAlmostEqual(sum(scaled.values()), 1.0, places=6)

        buckets = calibration_table([0.1, 0.2, 0.8], [0, 0, 1], bucket_count=5)
        self.assertEqual(len(buckets), 5)


class EnsembleTests(unittest.TestCase):
    def test_blends_valid_models_and_excludes_invalid(self) -> None:
        result = EnsembleModel({"poisson": 0.6, "elo": 0.4, "bad": 1.0}).blend(
            {
                "poisson": {"HOME": 0.55, "DRAW": 0.25, "AWAY": 0.20},
                "elo": {"HOME": 0.50, "DRAW": 0.30, "AWAY": 0.20},
                "bad": {"HOME": -1.0, "DRAW": 1.5, "AWAY": 0.5},
            }
        )

        self.assertAlmostEqual(sum(result.prediction.probabilities.values()), 1.0, places=6)
        self.assertIn("bad", result.excluded_models)
        self.assertGreater(result.prediction.probabilities["HOME"], result.prediction.probabilities["AWAY"])


if __name__ == "__main__":
    unittest.main()
