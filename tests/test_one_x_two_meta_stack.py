from pathlib import Path

from fp.api.services import ProductReadService
from fp.backtest.one_x_two_meta_stack import (
    META_STACK_ACCEPTED_CSV,
    META_STACK_ARTIFACT,
    META_STACK_BASELINE_CSV,
    META_STACK_CALIBRATION_CSV,
    META_STACK_REJECTED_CSV,
    META_STACK_SUMMARY,
    MetaStackConfig,
    _decision,
    _shin_probabilities,
    run_one_x_two_meta_stack,
)
from fp.backtest.ensemble_optimizer import CachedForecast


def _rows(count: int = 48) -> list[dict]:
    teams = ["team:test:a", "team:test:b", "team:test:c", "team:test:d"]
    scores = [(2, 0), (1, 1), (0, 2), (2, 1), (0, 0), (1, 2), (3, 1), (1, 0)]
    rows = []
    for index in range(count):
        home_goals, away_goals = scores[index % len(scores)]
        rows.append(
            {
                "canonical_match_id": f"match:test:{index}",
                "kickoff_utc": f"2025-01-{(index % 28) + 1:02d}T15:00:00Z",
                "competition_id": "competition:test",
                "season_id": "season:test",
                "home_team_id": teams[index % len(teams)],
                "away_team_id": teams[(index + 1) % len(teams)],
                "home_goals": home_goals,
                "away_goals": away_goals,
                "odds_home": 1.85 if home_goals > away_goals else 2.45,
                "odds_draw": 3.30,
                "odds_away": 2.15 if away_goals > home_goals else 3.10,
                "home_shots": 10 + home_goals + (index % 3),
                "away_shots": 8 + away_goals + (index % 2),
                "home_corners": 4 + (index % 4),
                "away_corners": 3 + (index % 3),
            }
        )
    return rows


def _forecast() -> CachedForecast:
    channels = {
        "poisson": {"HOME": 0.58, "DRAW": 0.23, "AWAY": 0.19},
        "dixon_coles": {"HOME": 0.56, "DRAW": 0.25, "AWAY": 0.19},
        "skellam": {"HOME": 0.57, "DRAW": 0.24, "AWAY": 0.19},
        "elo": {"HOME": 0.60, "DRAW": 0.22, "AWAY": 0.18},
        "davidson": {"HOME": 0.55, "DRAW": 0.26, "AWAY": 0.19},
        "ml_outcome": {"HOME": 0.59, "DRAW": 0.22, "AWAY": 0.19},
        "league_personality": {"HOME": 0.54, "DRAW": 0.27, "AWAY": 0.19},
        "recent_form": {"HOME": 0.61, "DRAW": 0.20, "AWAY": 0.19},
    }
    return CachedForecast(
        match_id="match:test:decision",
        season_id="season:test",
        competition_id="competition:test",
        kickoff_utc="2025-01-01T15:00:00Z",
        market="1X2",
        channels=channels,
        outcome="HOME",
        odds={"HOME": 2.20, "DRAW": 3.20, "AWAY": 3.60},
    )


def test_shin_devig_probabilities_are_valid() -> None:
    clean = _shin_probabilities({"HOME": 1.90, "DRAW": 3.40, "AWAY": 4.50})

    assert clean is not None
    assert set(clean) == {"HOME", "DRAW", "AWAY"}
    assert abs(sum(clean.values()) - 1.0) < 1e-9
    assert all(0.0 < probability < 1.0 for probability in clean.values())


def test_ev_uses_actual_odds_and_edge_uses_clean_market_probability() -> None:
    forecast = _forecast()
    decision = _decision(
        forecast,
        {"HOME": 0.58, "DRAW": 0.23, "AWAY": 0.19},
        models=type("Models", (), {"draw_model": None})(),
        config=MetaStackConfig(max_draw_risk=0.60, min_home_probability=0.50),
        scenario="no_draw_head_stack",
    )

    assert decision["ev_vs_available_odds"] == 0.58 * 2.20 - 1
    assert decision["edge_vs_clean_market"] != decision["ev_vs_available_odds"]
    assert decision["decision"] in {"HOME", "NO_SIGNAL"}
    assert decision["primary_segment"] != "NO_SIGNAL"


def test_draw_risk_veto_makes_no_signal_decision_not_segment() -> None:
    forecast = _forecast()
    decision = _decision(
        forecast,
        {"HOME": 0.56, "DRAW": 0.34, "AWAY": 0.10},
        models=type("Models", (), {"draw_model": None})(),
        config=MetaStackConfig(max_draw_risk=0.30, min_home_probability=0.50),
        scenario="full_meta_stack",
    )

    assert decision["decision"] == "NO_SIGNAL"
    assert decision["rejection_reason"] == "DRAW_RISK_VETO"
    assert decision["primary_segment"] in {"HOME_FAVORITE", "AWAY_FAVORITE", "TOSS_UP", "HOME_LONGSHOT", "AWAY_LONGSHOT"}


def test_meta_stack_report_is_research_only() -> None:
    report = run_one_x_two_meta_stack(
        _rows(),
        season_ids=["season:test"],
        competition_id="competition:test",
        min_train_matches=8,
    )

    assert report["run_status"] == "READY"
    assert report["research_only"] is True
    assert report["decision_time"] == "6h_pre_kickoff"
    assert "Closing odds" in report["closing_odds_policy"]
    assert report["status"] in {
        "FAILED",
        "DIAGNOSTIC_ONLY",
        "RESEARCH_CANDIDATE",
        "PRODUCTION_REVIEW_CANDIDATE",
    }
    assert "same_selection_market" in report
    assert "ablation_tests" in report
    assert "full_meta_stack" in report["ablation_tests"]
    assert "no_market_meta_stack" in report["ablation_tests"]
    assert "market_only_stack" in report["ablation_tests"]


def test_service_writes_only_meta_stack_artifacts(monkeypatch, tmp_path) -> None:
    class TmpSettings:
        data_dir = tmp_path / "data"
        report_dir = tmp_path / "reports"
        live_ready = False
        signal_xi_api_key = None

    monkeypatch.setattr("fp.storage.artifacts.load_settings", lambda: TmpSettings())
    service = ProductReadService()
    service.db.training_rows = lambda: _rows()

    report = service.one_x_two_meta_stack(
        season_ids=["season:test"],
        competition_id="competition:test",
        min_train_matches=8,
    )

    assert Path(report["artifact_path"]).as_posix().endswith(META_STACK_ARTIFACT)
    for relative in (
        META_STACK_ARTIFACT,
        META_STACK_SUMMARY,
        META_STACK_ACCEPTED_CSV,
        META_STACK_REJECTED_CSV,
        META_STACK_BASELINE_CSV,
        META_STACK_CALIBRATION_CSV,
    ):
        assert (tmp_path / "reports" / relative).exists()
    assert not (tmp_path / "reports" / "accepted_strategies" / "ou_btts_locked_latest.json").exists()
    assert not (tmp_path / "reports" / "experiments" / "1x2_strategy_lab" / "latest.json").exists()
