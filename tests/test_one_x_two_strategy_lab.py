from pathlib import Path

from fp.api.routes_operator import ARTIFACTS
from fp.api.services import ProductReadService
from fp.backtest.metrics import expected_calibration_error
from fp.backtest.one_x_two_lab import (
    EXPERIMENT_ARTIFACT,
    LabRule,
    _candidate_rules,
    _segment_for_pick,
    run_one_x_two_strategy_lab,
)
from fp.models.calibration import CalibrationBucket


def _lab_rows(count: int = 42) -> list[dict]:
    teams = ["team:test:a", "team:test:b", "team:test:c", "team:test:d"]
    scores = [
        (2, 0),
        (1, 1),
        (0, 2),
        (2, 1),
        (0, 0),
        (1, 2),
        (3, 1),
    ]
    rows = []
    for index in range(count):
        home_goals, away_goals = scores[index % len(scores)]
        rows.append(
            {
                "canonical_match_id": f"match:test:{index}",
                "kickoff_utc": f"2024-09-{(index % 28) + 1:02d}T15:00:00Z",
                "competition_id": "competition:test",
                "season_id": "season:test",
                "home_team_id": teams[index % len(teams)],
                "away_team_id": teams[(index + 1) % len(teams)],
                "home_goals": home_goals,
                "away_goals": away_goals,
                "odds_home": 1.85 if home_goals >= away_goals else 2.35,
                "odds_draw": 3.15,
                "odds_away": 2.20 if away_goals > home_goals else 3.20,
                "home_shots": 10 + home_goals + (index % 3),
                "away_shots": 8 + away_goals + (index % 2),
                "home_corners": 4 + (index % 4),
                "away_corners": 3 + (index % 3),
            }
        )
    return rows


def test_expected_calibration_error_weights_bucket_gaps() -> None:
    buckets = [
        CalibrationBucket(0.0, 0.5, 2, 0.4, 0.5, 0.1),
        CalibrationBucket(0.5, 1.0, 6, 0.7, 0.6, 0.1),
    ]

    assert expected_calibration_error(buckets) == 0.1


def test_high_draw_risk_becomes_no_signal() -> None:
    segment, reason = _segment_for_pick(
        probabilities={"HOME": 0.54, "DRAW": 0.26, "AWAY": 0.20},
        selection="HOME",
        probability=0.54,
        margin=0.28,
        draw_risk=0.90,
        disagreement=0.0,
        edge=0.08,
        rule=_candidate_rules()[0],
    )

    assert segment == "NO_SIGNAL"
    assert reason == "high_draw_risk"


def test_draw_argmax_becomes_no_signal() -> None:
    segment, reason = _segment_for_pick(
        probabilities={"HOME": 0.30, "DRAW": 0.40, "AWAY": 0.30},
        selection="DRAW",
        probability=0.40,
        margin=0.10,
        draw_risk=0.10,
        disagreement=0.0,
        edge=0.08,
        rule=_candidate_rules()[0],
    )

    assert segment == "NO_SIGNAL"
    assert reason == "draw_is_argmax"


def test_near_draw_ratio_becomes_no_signal_even_with_edge() -> None:
    segment, reason = _segment_for_pick(
        probabilities={"HOME": 0.56, "DRAW": 0.22, "AWAY": 0.22},
        selection="HOME",
        probability=0.56,
        margin=0.34,
        draw_risk=0.537,
        disagreement=0.0,
        edge=0.12,
        rule=_candidate_rules()[0],
    )

    assert segment == "NO_SIGNAL"
    assert reason == "high_draw_risk"


def test_away_pick_needs_outcome_specific_confidence() -> None:
    segment, reason = _segment_for_pick(
        probabilities={"HOME": 0.31, "DRAW": 0.24, "AWAY": 0.45},
        selection="AWAY",
        probability=0.45,
        margin=0.14,
        draw_risk=0.20,
        disagreement=0.0,
        edge=0.20,
        rule=_candidate_rules()[0],
    )

    assert segment == "NO_SIGNAL"
    assert reason == "low_away_confidence"


def test_home_pick_needs_selected_to_draw_ratio() -> None:
    segment, reason = _segment_for_pick(
        probabilities={"HOME": 0.59, "DRAW": 0.31, "AWAY": 0.10},
        selection="HOME",
        probability=0.59,
        margin=0.28,
        draw_risk=0.36,
        disagreement=0.0,
        edge=0.10,
        rule=LabRule(
            rule_id="test",
            min_home_probability=0.58,
            min_away_probability=0.52,
            min_margin=0.025,
            min_edge=0.00,
            max_draw_risk=0.38,
            max_disagreement=0.50,
            min_home_draw_ratio=1.70,
            min_away_draw_ratio=1.30,
        ),
    )

    assert segment == "NO_SIGNAL"
    assert reason == "home_draw_ratio_too_low"


def test_strategy_lab_reports_experimental_artifact_contract() -> None:
    report = run_one_x_two_strategy_lab(
        _lab_rows(),
        season_ids=["season:test"],
        competition_id="competition:test",
        min_train_matches=8,
    )

    assert report["run_status"] == "READY"
    assert report["research_only"] is True
    assert report["artifact_contract"].startswith("experiment-only")
    assert report["acceptance_status"] in {
        "FAILED",
        "EXPERIMENTAL_CANDIDATE",
        "PRODUCTION_READY_CANDIDATE",
    }
    assert report["experiment"]["rule"]["rule_id"].startswith("1x2_lab_v3")
    assert "baseline" in report
    assert "ece" in report["experiment"]
    assert "diagnostics" in report
    assert "confidence_floor_scenarios" in report["diagnostics"]
    assert "draw_ratio_isolation_scenarios" in report["diagnostics"]
    assert "probability_distributions" in report["diagnostics"]
    assert report["experiment"]["roi_sample_status"] in {
        "INSUFFICIENT_SAMPLE",
        "DIRECTIONAL_ONLY",
        "INTERPRETABLE",
    }


def test_service_writes_only_experiment_artifact(monkeypatch, tmp_path) -> None:
    class TmpSettings:
        data_dir = tmp_path / "data"
        report_dir = tmp_path / "reports"
        live_ready = False
        signal_xi_api_key = None

    monkeypatch.setattr("fp.storage.artifacts.load_settings", lambda: TmpSettings())
    service = ProductReadService()
    service.db.training_rows = lambda: _lab_rows()

    report = service.one_x_two_strategy_lab(
        season_ids=["season:test"],
        competition_id="competition:test",
        min_train_matches=8,
    )

    assert Path(report["artifact_path"]).as_posix().endswith(EXPERIMENT_ARTIFACT)
    assert (tmp_path / "reports" / EXPERIMENT_ARTIFACT).exists()
    assert not (tmp_path / "reports" / "accepted_strategies" / "ou_btts_locked_latest.json").exists()


def test_operator_state_registers_lab_without_replacing_accepted_strategies() -> None:
    assert ARTIFACTS["one_x_two_strategy_lab"] == ("experiments/1x2_strategy_lab/latest.json",)
    assert ARTIFACTS["accepted_strategies"] == ("accepted_strategies/ou_btts_locked_latest.json",)
