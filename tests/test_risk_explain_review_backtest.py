from __future__ import annotations

import unittest

from fp.backtest.educational_benchmarks import run_educational_benchmark
from fp.backtest.metrics import binary_brier_score, log_loss, multiclass_brier_score
from fp.backtest.splitter import WalkForwardSplitter
from fp.explain.engine import ExplanationInput, build_explanation
from fp.review.labels import ReviewLabel
from fp.review.post_match import PostMatchFacts, review_prediction
from fp.risk.uncertainty import UncertaintyInput, compute_uncertainty_buffer
from fp.risk.value import Recommendation, evaluate_value_signal


SAMPLE_MATCHES = [
    {"kickoff_utc": "2026-01-01", "home_team_id": "A", "away_team_id": "B", "home_goals": 2, "away_goals": 0},
    {"kickoff_utc": "2026-01-02", "home_team_id": "C", "away_team_id": "D", "home_goals": 1, "away_goals": 1},
    {"kickoff_utc": "2026-01-03", "home_team_id": "A", "away_team_id": "C", "home_goals": 3, "away_goals": 1},
    {"kickoff_utc": "2026-01-04", "home_team_id": "B", "away_team_id": "D", "home_goals": 0, "away_goals": 2},
    {"kickoff_utc": "2026-01-05", "home_team_id": "D", "away_team_id": "A", "home_goals": 1, "away_goals": 2},
    {"kickoff_utc": "2026-01-06", "home_team_id": "C", "away_team_id": "B", "home_goals": 2, "away_goals": 2},
    {"kickoff_utc": "2026-01-07", "home_team_id": "A", "away_team_id": "D", "home_goals": 2, "away_goals": 1},
    {"kickoff_utc": "2026-01-08", "home_team_id": "B", "away_team_id": "C", "home_goals": 1, "away_goals": 0},
]


class RiskValueTests(unittest.TestCase):
    def test_uncertainty_increases_with_risk_inputs(self) -> None:
        low = compute_uncertainty_buffer(UncertaintyInput())
        high = compute_uncertainty_buffer(
            UncertaintyInput(
                model_disagreement=0.2,
                league_calibration_gap=0.1,
                low_sample_size=True,
                stale_current_data=True,
            )
        )

        self.assertGreater(high, low)

    def test_value_signal_requires_calibration_and_edge_after_uncertainty(self) -> None:
        blocked = evaluate_value_signal(0.64, 0.55, 0.02, is_calibrated=False)
        self.assertEqual(blocked.recommendation, Recommendation.NO_SIGNAL)

        value = evaluate_value_signal(0.61, 0.55, 0.02, is_calibrated=True)
        self.assertEqual(value.recommendation, Recommendation.VALUE_CANDIDATE)
        self.assertAlmostEqual(value.edge or 0.0, 0.04, places=6)

        stale = evaluate_value_signal(0.70, 0.50, 0.01, data_stale=True)
        self.assertEqual(stale.recommendation, Recommendation.BLOCKED_DATA_STALE)


class ExplainAndReviewTests(unittest.TestCase):
    def test_explanation_contains_positive_and_caution_factors(self) -> None:
        explanation = build_explanation(
            ExplanationInput(
                recommendation="WATCH",
                edge=0.005,
                uncertainty_buffer=0.09,
                home_elo=1600,
                away_elo=1500,
                expected_home_goals=1.8,
                expected_away_goals=1.1,
                missing_data=["current odds"],
            )
        )

        self.assertTrue(explanation.positive_factors)
        self.assertTrue(explanation.negative_factors)
        self.assertTrue(explanation.caution_factors)

    def test_review_separates_prediction_quality_from_match_outcome(self) -> None:
        record = review_prediction(
            PostMatchFacts(
                selection_key="HOME",
                predicted_probability=0.62,
                conservative_probability=0.58,
                market_probability_at_forecast=0.52,
                actual_outcome="AWAY",
                edge_at_forecast=0.06,
                closing_market_probability=0.57,
            )
        )

        self.assertFalse(record.was_outcome_correct)
        self.assertTrue(record.prediction_quality_good)
        self.assertEqual(record.review_label, ReviewLabel.GOOD_PREDICTION_BAD_OUTCOME)

    def test_noisy_match_label_excludes_strict_learning(self) -> None:
        record = review_prediction(
            PostMatchFacts(
                selection_key="HOME",
                predicted_probability=0.62,
                conservative_probability=0.58,
                market_probability_at_forecast=0.52,
                actual_outcome="AWAY",
                edge_at_forecast=0.06,
                red_card_flag=True,
            )
        )

        self.assertEqual(record.review_label, ReviewLabel.NOISY_MATCH_EXCLUDE_FROM_LEARNING)


class BacktestTests(unittest.TestCase):
    def test_metrics_and_walk_forward_split(self) -> None:
        self.assertAlmostEqual(binary_brier_score([0.8, 0.2], [1, 0]), 0.04)
        self.assertGreater(
            log_loss([{"HOME": 0.6, "DRAW": 0.2, "AWAY": 0.2}], ["HOME"]),
            0,
        )
        self.assertGreater(
            multiclass_brier_score([{"HOME": 0.6, "DRAW": 0.2, "AWAY": 0.2}], ["HOME"], ["HOME", "DRAW", "AWAY"]),
            0,
        )

        folds = WalkForwardSplitter(train_size=3, validation_size=1, test_size=2).split(SAMPLE_MATCHES)
        self.assertEqual(len(folds), 2)
        self.assertLessEqual(folds[0].train[-1]["kickoff_utc"], folds[0].validation[0]["kickoff_utc"])

    def test_educational_benchmark_runs_on_tiny_dataset(self) -> None:
        report = run_educational_benchmark(
            SAMPLE_MATCHES,
            splitter=WalkForwardSplitter(train_size=3, validation_size=1, test_size=2, step_size=2),
        )

        self.assertTrue(report.educational_only)
        self.assertIn("poisson", report.metrics)
        self.assertIn("elo", report.metrics)
        self.assertIn("bluebook_ensemble", report.metrics)
        self.assertIn("poisson_elo_blend", report.confusion_matrices)
        self.assertIn("HOME", report.calibration_tables["poisson"])
        self.assertIn("season", report.breakdowns["poisson"])

        over_under = run_educational_benchmark(
            SAMPLE_MATCHES,
            market="OU_2_5",
            splitter=WalkForwardSplitter(train_size=3, validation_size=1, test_size=2, step_size=2),
        )
        self.assertEqual(over_under.market, "OU_2_5")
        self.assertIn("bluebook_ensemble", over_under.metrics)
        self.assertIn("OVER_2_5", over_under.confusion_matrices["poisson"])
        self.assertIn("UNDER_2_5", over_under.calibration_tables["poisson"])

        btts = run_educational_benchmark(
            SAMPLE_MATCHES,
            market="GG_NG",
            splitter=WalkForwardSplitter(train_size=3, validation_size=1, test_size=2, step_size=2),
        )
        self.assertEqual(btts.market, "BTTS")
        self.assertIn("bluebook_ensemble", btts.metrics)
        self.assertIn("GG", btts.confusion_matrices["poisson"])
        self.assertIn("NG", btts.calibration_tables["poisson"])


if __name__ == "__main__":
    unittest.main()
