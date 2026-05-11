import json
import sqlite3
import zipfile
from datetime import UTC, datetime, timedelta

from fp.api.services import ProductReadService
from fp.api.services import _artifact_freshness
from fp.models.dixon_coles import DixonColesGoalModel
from fp.sample_data import sample_matches, sample_training_rows


def test_service_prediction_is_real_offline_bot_output() -> None:
    service = ProductReadService()
    payload = service.prediction("sample-match-1")
    assert payload["model_status"] == "READY"
    assert abs(sum(payload["probabilities"].values()) - 1) < 0.00001
    assert payload["home_expected_goals"] > 0
    assert payload["most_likely_scorelines"]
    assert set(payload["market_predictions"]) == {"1X2", "OU_2_5", "BTTS"}
    assert {"poisson", "dixon_coles", "elo", "ml_outcome", "league_personality"}.issubset(
        payload["market_predictions"]["1X2"]["channels"]
    )
    assert "xg" in payload["market_predictions"]["1X2"]["excluded_models"]
    assert set(payload["market_predictions"]["OU_2_5"]["probabilities"]) == {"OVER_2_5", "UNDER_2_5"}
    assert set(payload["market_predictions"]["BTTS"]["probabilities"]) == {"GG", "NG"}


def test_service_predicts_custom_matchup() -> None:
    service = ProductReadService()
    service.ingest_sample()
    payload = service.predict_matchup("Arsenal", "Brighton", odds_home=2.0, odds_draw=3.4, odds_away=4.0)
    assert payload["model_status"] == "READY"
    assert payload["resolved_matchup"]["home_team_name"] == "Arsenal"
    assert payload["resolved_matchup"]["away_team_id"] == "team:eng:brighton-and-hove-albion"
    assert abs(sum(payload["probabilities"].values()) - 1) < 0.00001
    assert payload["bluebook_ensemble"]["markets"]["1X2"]["model_weights_used"]


def test_service_league_personality_from_storage() -> None:
    service = ProductReadService()
    service.ingest_sample()
    payload = service.league_personality()
    assert payload["data_status"] == "READY"
    assert payload["leagues"][0]["personality_tags"]


def test_service_review_uses_stored_prediction_and_final_score() -> None:
    service = ProductReadService()
    finished_match_id = sample_matches()[0].canonical_match_id
    service.ingest_sample()
    service.prediction(finished_match_id)
    payload = service.review(finished_match_id)
    assert payload["review_status"] == "READY"
    assert payload["labels"]
    assert "stored final score" in " ".join(payload["notes"])


def test_service_signal_board_summarizes_stored_predictions_and_reviews() -> None:
    service = ProductReadService()
    service.ingest_sample()
    service.prediction("sample-match-1")
    service.review("sample-match-1")
    board = service.signal_board(limit=10)
    assert board["counts"]["total_predictions"] >= 1
    assert board["artifact_path"].endswith("latest.json")
    assert board["csv_artifact_path"].endswith("latest.csv")
    assert "value_candidates" in board
    assert "no_signal_or_watch" in board


def test_service_signal_board_includes_locked_ou_btts_signals(monkeypatch, tmp_path) -> None:
    class TmpSettings:
        data_dir = tmp_path / "data"
        report_dir = tmp_path / "reports"
        live_ready = False
        signal_xi_api_key = None

    monkeypatch.setattr("fp.storage.artifacts.load_settings", lambda: TmpSettings())
    service = ProductReadService()
    service.store.write_report(
        "accepted_strategies/ou_btts_locked_latest.json",
        {
            "markets": {
                "OU_2_5": {
                    "winrate": 0.588,
                    "selected_bets": 182,
                    "rule": {
                        "rule_id": "OU_2_5:test",
                        "min_probability": 0.52,
                        "min_margin": 0.05,
                    },
                },
                "BTTS": {
                    "winrate": 0.624,
                    "selected_bets": 85,
                    "rule": {
                        "rule_id": "BTTS:test",
                        "min_probability": 0.57,
                        "min_margin": 0.03,
                    },
                },
            }
        },
    )
    service.db.upsert_payload(
        "predictions",
        "match:locked-markets",
        {
            "canonical_match_id": "match:locked-markets",
            "recommendation_flag": "NO_SIGNAL",
            "probabilities": {"HOME": 0.40, "DRAW": 0.30, "AWAY": 0.30},
            "market_predictions": {
                "OU_2_5": {"probabilities": {"OVER_2_5": 0.61, "UNDER_2_5": 0.39}},
                "BTTS": {"probabilities": {"GG": 0.60, "NG": 0.40}},
            },
            "accepted_strategy_signals": [
                {
                    "market": "OU_2_5",
                    "selection": "OVER_2_5",
                    "probability": 0.61,
                    "recommendation_flag": "ACCEPTED_STRATEGY_OU_2_5",
                    "rule_id": "OU_2_5:test",
                    "note": "Accepted historical accuracy strategy",
                }
            ],
        },
    )

    board = service.signal_board(limit=10)
    plan = service.staking_plan(bankroll=1000, limit=10)

    assert board["counts"]["accepted_strategy_signals"] >= 1
    locked_row = next(
        row for row in board["value_candidates"] if row["canonical_match_id"] == "match:locked-markets"
    )
    locked_decision = next(
        decision for decision in plan["decisions"] if decision["canonical_match_id"] == "match:locked-markets"
    )
    assert locked_row["accepted_strategy_signals"][0]["market"] == "OU_2_5"
    assert locked_decision["selection_key"] == "OU_2_5:OVER_2_5"
    assert locked_decision["stake_amount"] == 0.0


def test_prediction_applies_locked_ou_btts_rules(monkeypatch, tmp_path) -> None:
    class TmpSettings:
        data_dir = tmp_path / "data"
        report_dir = tmp_path / "reports"
        live_ready = False
        signal_xi_api_key = None

    monkeypatch.setattr("fp.storage.artifacts.load_settings", lambda: TmpSettings())
    service = ProductReadService()
    service.store.write_report(
        "accepted_strategies/ou_btts_locked_latest.json",
        {
            "markets": {
                "OU_2_5": {
                    "winrate": 0.588,
                    "selected_bets": 182,
                    "rule": {
                        "rule_id": "OU_2_5:test",
                        "min_probability": 0.0,
                        "min_margin": 0.0,
                        "min_channel_count": 1,
                        "min_agreement": 0.0,
                    },
                },
                "BTTS": {
                    "winrate": 0.624,
                    "selected_bets": 85,
                    "rule": {
                        "rule_id": "BTTS:test",
                        "min_probability": 0.0,
                        "min_margin": 0.0,
                        "min_channel_count": 1,
                        "min_agreement": 0.0,
                    },
                },
            }
        },
    )
    service.ingest_sample()

    payload = service.predict_matchup("Arsenal", "Brighton", odds_home=2.2, odds_draw=3.5, odds_away=3.5)

    markets = {signal["market"] for signal in payload["accepted_strategy_signals"]}
    assert {"OU_2_5", "BTTS"} <= markets
    assert payload["accepted_strategy_source"] == "accepted_strategies/ou_btts_locked_latest.json"


def test_prediction_uses_meta_stack_gate_for_live_1x2_value() -> None:
    service = ProductReadService()
    service.ingest_sample()

    payload = service.predict_matchup("Arsenal", "Brighton", odds_home=2.4, odds_draw=3.5, odds_away=3.5)

    assert payload["one_x_two_picker"]["strategy_id"] == "1x2_meta_stack_production_gate_v1"
    assert payload["one_x_two_picker"]["decision"] in {"HOME", "AWAY", "NO_SIGNAL"}
    assert payload["one_x_two_picker"]["ev_vs_available_odds"] is not None
    if payload["one_x_two_picker"]["decision"] == "NO_SIGNAL":
        assert payload["recommendation_flag"] == "NO_SIGNAL"
        assert payload["one_x_two_picker"]["rejection_reason"]
    else:
        assert "VALUE" in payload["recommendation_flag"]


def test_prediction_blocks_1x2_value_without_current_odds() -> None:
    service = ProductReadService()
    service.ingest_sample()

    payload = service.predict_matchup("Arsenal", "Brighton")

    assert payload["one_x_two_picker"]["decision"] == "NO_SIGNAL"
    assert payload["one_x_two_picker"]["rejection_reason"] == "MISSING_CURRENT_ODDS"
    assert payload["recommendation_flag"] == "NO_SIGNAL"


def test_service_model_health_uses_stored_predictions_and_calibration() -> None:
    service = ProductReadService()
    finished_match_id = sample_matches()[0].canonical_match_id
    service.ingest_sample()
    service.prediction(finished_match_id)
    service.db.upsert_payload(
        "predictions",
        "match:value-health",
        {
            "canonical_match_id": "match:value-health",
            "recommendation_flag": "VALUE_CANDIDATE",
            "probabilities": {"HOME": 0.55, "DRAW": 0.25, "AWAY": 0.20},
            "edge_selected": 0.03,
        },
    )

    payload = service.model_health()

    assert payload["metrics"]["stored_prediction_count"] >= 2
    assert payload["metrics"]["edge_count"] >= 1
    assert payload["metrics"]["calibration_by_bucket"]
    assert payload["metrics"]["live_artifacts"]["odds"]["status"] in {
        "FRESH",
        "MISSING",
        "STALE",
        "INVALID",
        "UNKNOWN_TIMESTAMP",
        "INVALID_TIMESTAMP",
    }
    assert payload["artifact_path"].endswith("latest.json")


def test_signal_board_can_scope_to_current_live_match_ids() -> None:
    service = ProductReadService()
    service.db.upsert_payload(
        "predictions",
        "match:live-only",
        {
            "canonical_match_id": "match:live-only",
            "recommendation_flag": "VALUE_CANDIDATE",
            "probabilities": {"HOME": 0.55, "DRAW": 0.25, "AWAY": 0.20},
        },
    )
    service.db.upsert_payload(
        "predictions",
        "match:older-stored",
        {
            "canonical_match_id": "match:older-stored",
            "recommendation_flag": "VALUE_CANDIDATE",
            "probabilities": {"HOME": 0.60, "DRAW": 0.20, "AWAY": 0.20},
        },
    )

    board = service.signal_board(limit=10, match_ids=["match:live-only"])

    assert board["counts"]["total_predictions"] == 1
    assert board["value_candidates"][0]["canonical_match_id"] == "match:live-only"


def test_service_staking_plan_sizes_value_candidates() -> None:
    service = ProductReadService()
    service.ingest_sample()
    service.predict_matchup("Arsenal", "Brighton", odds_home=2.2, odds_draw=3.5, odds_away=3.5)
    payload = service.staking_plan(bankroll=1000, limit=10)
    assert payload["bankroll"] == 1000
    assert payload["total_exposure_fraction"] <= 0.01 * max(1, len(payload["decisions"]))
    assert payload["artifact_path"].endswith("latest.json")


def test_service_paper_bets_can_be_placed_and_settled() -> None:
    service = ProductReadService()
    finished_match_id = sample_matches()[0].canonical_match_id
    service.ingest_sample()
    service.db.upsert_paper_bet(
        {
            "bet_id": f"paper:{finished_match_id}:HOME",
            "canonical_match_id": finished_match_id,
            "selection_key": "HOME",
            "decimal_odds": 2.0,
            "stake_amount": 10.0,
            "model_probability": 0.55,
            "recommendation_flag": "VALUE_CANDIDATE",
            "status": "OPEN",
            "profit_loss": 0.0,
        }
    )
    settled = service.settle_paper_bets(limit=10)
    assert settled["summary"]["bet_count"] >= 1
    assert any(row["status"] == "WON" for row in settled["settled"])


def test_paper_bet_placement_skips_already_open_bets(monkeypatch) -> None:
    service = ProductReadService()
    decision = {
        "canonical_match_id": "match:paper-scope",
        "selection_key": "HOME",
        "decimal_odds": 2.0,
        "stake_amount": 10.0,
        "model_probability": 0.55,
        "recommendation_flag": "VALUE_CANDIDATE",
    }
    monkeypatch.setattr(
        service,
        "staking_plan",
        lambda **_: {
            "decisions": [decision],
            "artifact_path": "reports/staking/latest.json",
        },
    )

    first = service.place_paper_bets_from_plan(bankroll=1000, limit=10)
    second = service.place_paper_bets_from_plan(bankroll=1000, limit=10)

    assert len(first["placed"]) == 1
    assert second["placed"] == []
    assert second["skipped"][0]["reason"] == "paper_bet_already_open"


def test_service_pre_bet_run_builds_combined_artifact() -> None:
    service = ProductReadService()
    service.ingest_sample()
    service.predict_matchup("Arsenal", "Brighton", odds_home=2.2, odds_draw=3.5, odds_away=3.5)
    payload = service.pre_bet_run(bankroll=1000, limit=10, place_paper=False)
    assert payload["run_status"] in {"READY", "NO_SIGNAL", "BLOCKED"}
    assert payload["artifacts"]["data_quality"].endswith("latest.json")
    assert payload["artifacts"]["signal_board_csv"].endswith("latest.csv")
    assert payload["artifact_path"].endswith("latest.json")
    live_payload = service.pre_bet_run(bankroll=1000, limit=10, require_live=True)
    if live_payload["live_status"] != "READY":
        assert live_payload["run_status"] == "BLOCKED"


def test_live_pre_bet_places_paper_only_for_current_live_matches(monkeypatch) -> None:
    service = ProductReadService()
    captured = {}
    live_match_ids = ["match:live-1", "match:live-2"]

    monkeypatch.setattr(
        service,
        "provider_readiness",
        lambda: {"run_status": "READY", "required_for_live_pre_bet": ["football-data.org", "the-odds-api"]},
    )
    monkeypatch.setattr(
        service,
        "live_freshness",
        lambda: {"run_status": "READY", "blocking": [], "artifact_path": "reports/live_freshness/latest.json"},
    )
    monkeypatch.setattr(
        service,
        "data_quality_audit",
        lambda: {"run_status": "PASS", "blocks": [], "warnings": [], "artifact_path": "reports/data_quality/latest.json"},
    )
    monkeypatch.setattr(
        service,
        "predict_live_odds",
        lambda limit: {
            "run_status": "READY",
            "predictions_created": 2,
            "errors": [],
            "predictions": [{"canonical_match_id": match_id} for match_id in live_match_ids],
            "artifact_path": "reports/live_predictions/latest.json",
            "source_odds_artifact": "reports/live_odds/latest.json",
        },
    )
    monkeypatch.setattr(
        service,
        "signal_board",
        lambda **_: {
            "counts": {"total_predictions": 2, "value_candidates": 1, "no_signal_or_watch": 1, "reviewed": 0},
            "artifact_path": "reports/signal_board/latest.json",
            "csv_artifact_path": "reports/signal_board/latest.csv",
            "value_candidates": [],
            "no_signal_or_watch": [],
        },
    )
    monkeypatch.setattr(
        service,
        "staking_plan",
        lambda **_: {
            "total_stake": 10.0,
            "total_exposure_fraction": 0.01,
            "decisions": [{}],
            "artifact_path": "reports/staking/latest.json",
        },
    )

    def fake_place_paper(**kwargs):
        captured["match_ids"] = kwargs["match_ids"]
        return {"placed": [{"bet_id": "paper:live"}], "skipped": [], "artifact_path": "reports/paper_bets/placed_latest.json"}

    monkeypatch.setattr(service, "place_paper_bets_from_plan", fake_place_paper)

    payload = service.pre_bet_run(bankroll=1000, limit=10, place_paper=True, require_live=True)

    assert payload["run_status"] == "READY"
    assert captured["match_ids"] == live_match_ids


def test_service_production_run_combines_operator_chain(monkeypatch) -> None:
    service = ProductReadService()
    captured_sync_window = {}
    monkeypatch.setattr(
        service,
        "provider_readiness",
        lambda: {
            "run_status": "READY",
            "required_for_live_pre_bet": ["football-data.org", "the-odds-api"],
        },
    )
    def fake_live_sync(**kwargs):
        captured_sync_window.update(kwargs)
        return {
            "run_status": "READY",
            "artifact_path": "reports/live_sync/latest.json",
            "database_counts": {"matches": 1},
        }

    monkeypatch.setattr(service, "live_sync", fake_live_sync)
    monkeypatch.setattr(
        service,
        "live_freshness",
        lambda: {
            "run_status": "READY",
            "blocking": [],
            "artifact_path": "reports/live_freshness/latest.json",
        },
    )
    monkeypatch.setattr(
        service,
        "pre_bet_run",
        lambda **_: {
            "run_status": "READY",
            "artifact_path": "reports/pre_bet/latest.json",
            "live_predictions": {"predictions_created": 2, "error_count": 0},
            "board_counts": {"total_predictions": 2, "value_candidates": 1},
            "staking": {"total_stake": 10.0},
            "paper_bets": {"placed_count": 1, "skipped_count": 0},
            "warnings": [],
            "blocks": [],
        },
    )
    monkeypatch.setattr(
        service,
        "settle_paper_bets",
        lambda **_: {
            "run_status": "READY",
            "settled": [{"bet_id": "paper:settled"}],
            "still_open": [],
            "summary": {"bet_count": 1},
            "artifact_path": "reports/paper_bets/settled_latest.json",
        },
    )

    payload = service.production_run(bankroll=1000, limit=5, date_from="2026-05-11", date_to="2026-05-18")

    assert payload["run_status"] == "READY"
    assert captured_sync_window == {"date_from": "2026-05-11", "date_to": "2026-05-18"}
    assert payload["fixture_window"]["scope"] == "next_7_days"
    assert payload["pre_bet"]["live_predictions"]["predictions_created"] == 2
    assert payload["pre_bet"]["paper_bets"]["placed_count"] == 1
    assert payload["paper_settlement"]["before"]["settled_count"] == 1
    assert payload["paper_settlement"]["after"]["settled_count"] == 1
    assert payload["artifact_path"].endswith("latest.json")


def test_service_production_run_settles_open_paper_bets(monkeypatch) -> None:
    service = ProductReadService()
    finished_match_id = sample_matches()[0].canonical_match_id
    service.ingest_sample()
    service.db.upsert_paper_bet(
        {
            "bet_id": f"paper:{finished_match_id}:HOME",
            "canonical_match_id": finished_match_id,
            "selection_key": "HOME",
            "decimal_odds": 2.0,
            "stake_amount": 10.0,
            "model_probability": 0.55,
            "recommendation_flag": "VALUE_CANDIDATE",
            "status": "OPEN",
            "profit_loss": 0.0,
        }
    )
    monkeypatch.setattr(
        service,
        "provider_readiness",
        lambda: {
            "run_status": "READY",
            "required_for_live_pre_bet": ["football-data.org", "the-odds-api"],
        },
    )
    monkeypatch.setattr(
        service,
        "live_freshness",
        lambda: {
            "run_status": "READY",
            "blocking": [],
            "artifact_path": "reports/live_freshness/latest.json",
        },
    )
    monkeypatch.setattr(
        service,
        "pre_bet_run",
        lambda **_: {
            "run_status": "READY",
            "artifact_path": "reports/pre_bet/latest.json",
            "live_predictions": {"predictions_created": 0, "error_count": 0},
            "board_counts": {"total_predictions": 0, "value_candidates": 0},
            "staking": {"total_stake": 0.0},
            "paper_bets": None,
            "warnings": [],
            "blocks": [],
        },
    )

    payload = service.production_run(bankroll=1000, limit=5, sync_first=False)

    assert payload["paper_settlement"]["before"]["settled_count"] == 1
    assert payload["paper_settlement"]["before"]["summary"]["profit_loss"] == 10.0


def test_service_production_readiness_reports_security_warning(monkeypatch) -> None:
    service = ProductReadService()
    monkeypatch.setattr(
        service,
        "provider_readiness",
        lambda: {
            "run_status": "READY",
            "required_for_live_pre_bet": ["football-data.org", "the-odds-api"],
        },
    )
    monkeypatch.setattr(
        service,
        "live_freshness",
        lambda: {"run_status": "READY", "blocking": [], "artifact_path": "reports/live_freshness/latest.json"},
    )
    monkeypatch.setattr(
        service,
        "data_quality_audit",
        lambda: {
            "run_status": "PASS",
            "warnings": [],
            "blocks": [],
            "artifact_path": "reports/data_quality/latest.json",
        },
    )

    payload = service.production_readiness()

    assert payload["run_status"] == "WARN"
    assert any(check["check"] == "operator_api_key" for check in payload["checks"])
    assert payload["artifact_path"].endswith("latest.json")
    saved = json.loads((service.store.report_dir / "production_readiness" / "latest.json").read_text(encoding="utf-8"))
    assert saved["artifact_path"] == payload["artifact_path"]


def test_service_production_backup_excludes_secrets() -> None:
    service = ProductReadService()
    service.store.write_data("raw/sample/example.json", {"ok": True})
    service.store.write_report("production_run/latest.json", {"run_status": "READY"})

    payload = service.production_backup()

    assert payload["run_status"] == "READY"
    assert payload["backup_path"].endswith(".zip")
    assert payload["manifest_archive_path"] == "backup_manifest.json"
    assert payload["manifest_sha256"]
    saved = json.loads((service.store.report_dir / "backups" / "latest.json").read_text(encoding="utf-8"))
    assert saved["artifact_path"] == payload["artifact_path"]
    manifest = json.loads((service.store.report_dir / "backups" / "latest_manifest.json").read_text(encoding="utf-8"))
    assert manifest["file_count"] == payload["included_file_count"]
    with zipfile.ZipFile(payload["backup_path"]) as archive:
        names = set(archive.namelist())
    assert "data/raw/sample/example.json" in names
    assert "reports/production_run/latest.json" in names
    assert "backup_manifest.json" in names
    assert all(not name.endswith(".env") for name in names)
    assert all(not name.startswith("reports/backups/") for name in names)


def test_service_backup_verify_checks_manifest() -> None:
    service = ProductReadService()
    service.store.write_data("raw/sample/example.json", {"ok": True})
    backup = service.production_backup()

    verified = service.verify_backup(backup["backup_path"])

    assert verified["run_status"] == "READY"
    assert verified["verified_file_count"] == backup["included_file_count"]
    assert verified["artifact_path"].endswith("verify_latest.json")
    assert not verified["errors"]
    assert verified["dry_restore"]["data_root_present"] is True


def test_service_backup_verify_blocks_missing_file() -> None:
    service = ProductReadService()

    verified = service.verify_backup("missing-backup.zip")

    assert verified["run_status"] == "BLOCKED"
    assert verified["errors"]


def test_service_backup_verify_rejects_unsafe_zip_members(tmp_path) -> None:
    service = ProductReadService()
    for unsafe_member in ("../evil.txt", "/absolute/evil.txt", "C:/evil.txt", "data\\evil.txt"):
        backup_path = tmp_path / f"unsafe-{len(unsafe_member)}.zip"
        manifest = {
            "files": [
                {
                    "path": unsafe_member,
                    "size_bytes": 4,
                    "sha256": "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
                }
            ]
        }
        with zipfile.ZipFile(backup_path, "w") as archive:
            archive.writestr("backup_manifest.json", json.dumps(manifest))
            archive.writestr(unsafe_member, b"test")

        verified = service.verify_backup(str(backup_path))

        assert verified["run_status"] == "BLOCKED"
        assert any("Unsafe" in error for error in verified["errors"])


def test_service_backup_verify_rejects_unmanifested_zip_members(tmp_path) -> None:
    service = ProductReadService()
    backup_path = tmp_path / "extra-member.zip"
    data = b"test"
    manifest = {
        "files": [
            {
                "path": "data/good.txt",
                "size_bytes": len(data),
                "sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
            }
        ]
    }
    with zipfile.ZipFile(backup_path, "w") as archive:
        archive.writestr("backup_manifest.json", json.dumps(manifest))
        archive.writestr("data/good.txt", data)
        archive.writestr("reports/unmanifested.json", "{}")

    verified = service.verify_backup(str(backup_path))

    assert verified["run_status"] == "BLOCKED"
    assert any("unmanifested" in error for error in verified["errors"])


def test_service_backup_verify_runs_sqlite_integrity_check() -> None:
    service = ProductReadService()
    db_path = service.store.data_dir / "signal_xi.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as connection:
        connection.execute("DROP TABLE IF EXISTS sample")
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("INSERT INTO sample (name) VALUES ('ok')")
    backup = service.production_backup()

    verified = service.verify_backup(backup["backup_path"])

    assert verified["run_status"] == "READY"
    sqlite_checks = verified["dry_restore"]["sqlite_integrity_checks"]
    assert {"path": "data/signal_xi.db", "integrity_check": "ok", "error": None} in sqlite_checks


def test_service_signal_digest_writes_markdown_and_json() -> None:
    service = ProductReadService()
    service.store.write_report(
        "production_run/latest.json",
        {
            "run_status": "READY",
            "pre_bet": {"paper_bets": {"placed_count": 0, "skipped_count": 1}},
            "paper_settlement": {"after": {"settled_count": 0, "still_open_count": 1}},
        },
    )
    service.store.write_report(
        "signal_board/latest.json",
        {
            "counts": {"total_predictions": 1, "value_candidates": 1, "no_signal_or_watch": 0},
            "value_candidates": [
                {
                    "canonical_match_id": "match:one",
                    "match_label": "Team A vs Team B",
                    "home_team": "Team A",
                    "away_team": "Team B",
                    "top_selection": "HOME",
                    "recommendation_flag": "HIGH_VALUE_CANDIDATE",
                }
            ],
            "no_signal_or_watch": [],
        },
    )
    service.store.write_report(
        "staking/latest.json",
        {
            "total_stake": 10.0,
            "total_exposure_fraction": 0.01,
            "decisions": [
                {
                    "canonical_match_id": "match:one",
                    "match_label": "Team A vs Team B",
                    "home_team": "Team A",
                    "away_team": "Team B",
                    "selection_key": "HOME",
                    "decimal_odds": 2.1,
                    "stake_amount": 10.0,
                    "edge": 0.05,
                }
            ],
        },
    )
    service.store.write_report("production_readiness/latest.json", {"run_status": "READY"})

    payload = service.signal_digest()

    assert payload["run_status"] == "READY"
    assert "previous_7_days" in payload
    assert {"bet_count", "profit_loss", "roi"}.issubset(payload["previous_7_days"]["paper_roi"])
    assert payload["all_games"][0]["match_label"] == "Team A vs Team B"
    assert payload["artifact_path"].endswith("latest.json")
    assert payload["markdown_artifact_path"].endswith("latest.md")
    markdown = (service.store.report_dir / "signal_digest" / "latest.md").read_text(encoding="utf-8")
    assert "Signal XI Digest" in markdown
    assert "Weekly Review" in markdown
    assert "Team A vs Team B" in markdown
    assert "All Games" in markdown
    assert "\\n" not in markdown


def test_service_live_provider_readiness_and_blocked_sync() -> None:
    service = ProductReadService()
    readiness = service.provider_readiness()
    assert readiness["run_status"] in {"READY", "BLOCKED_CONFIG"}
    assert all("provider" in provider for provider in readiness["providers"])


def test_live_freshness_detects_fresh_and_stale_artifacts(tmp_path) -> None:
    fresh_path = tmp_path / "fresh.json"
    fresh_path.write_text(json.dumps({"fetched_at": datetime.now(UTC).isoformat()}), encoding="utf-8")
    fresh = _artifact_freshness(
        fresh_path,
        timestamp_paths=(("fetched_at",),),
        max_age_minutes=30,
    )
    assert fresh["status"] == "FRESH"

    stale_path = tmp_path / "stale.json"
    stale_path.write_text(
        json.dumps({"fetched_at": (datetime.now(UTC) - timedelta(minutes=45)).isoformat()}),
        encoding="utf-8",
    )
    stale = _artifact_freshness(
        stale_path,
        timestamp_paths=(("fetched_at",),),
        max_age_minutes=30,
    )
    assert stale["status"] == "STALE"


def test_provider_snapshot_record_can_upsert_canonical_matches() -> None:
    service = ProductReadService()
    matches = sample_matches()
    before = service.db.counts()["matches"]
    payload = service._record_provider_snapshot(
        snapshot=type(
            "Snapshot",
            (),
            {
                "provider": "test-provider",
                "endpoint": "fixtures",
                "fetched_at": "2026-05-05T00:00:00+00:00",
                "raw_path": "raw/test.json",
                "payload": {"response": []},
            },
        )(),
        canonical_matches=[matches[0]],
    )
    assert payload["snapshot"]["canonical_matches_loaded"] == 1
    assert service.db.counts()["matches"] >= before


def test_provider_snapshot_record_accepts_top_level_list_payload() -> None:
    service = ProductReadService()
    payload = service._record_provider_snapshot(
        snapshot=type(
            "Snapshot",
            (),
            {
                "provider": "test-provider",
                "endpoint": "odds",
                "fetched_at": "2026-05-05T00:00:00+00:00",
                "raw_path": "raw/odds.json",
                "payload": [{"id": "event-1"}],
            },
        )(),
    )
    assert payload["snapshot"]["payload_count"] == 1


def test_service_data_quality_audit_reports_status() -> None:
    service = ProductReadService()
    service.ingest_sample()
    payload = service.data_quality_audit()
    assert payload["run_status"] in {"PASS", "WARN", "BLOCKED"}
    assert payload["production_scope_status"] in {"PASS", "WARN", "BLOCKED"}
    assert {"training_quality", "live_pre_bet_quality", "research_optional_quality"}.issubset(payload["scopes"])
    assert payload["summary"]["total_matches"] >= 1
    assert payload["artifact_path"].endswith("latest.json")


def test_service_odds_history_reads_persisted_rows() -> None:
    service = ProductReadService()
    service.db.upsert_odds_events(
        provider="the-odds-api",
        observed_at="2026-05-05T12:00:00+00:00",
        events=[
            {
                "source_event_id": "event-history",
                "sport_key": "soccer_epl",
                "commence_time": "2026-05-10T15:00:00+00:00",
                "home_team": "Arsenal",
                "away_team": "Brighton",
                "best_decimal_odds": {"HOME": 2.2, "DRAW": 3.4, "AWAY": 3.9},
                "best_bookmakers": {"HOME": "book-b", "DRAW": "book-a", "AWAY": "book-b"},
                "clean_probabilities": {"HOME": 0.45, "DRAW": 0.28, "AWAY": 0.27},
                "overround": 1.03,
                "bookmaker_count": 2,
                "raw_snapshot_path": "raw/odds.json",
            }
        ],
    )

    payload = service.odds_history(limit=10)

    assert payload["run_status"] == "READY"
    assert payload["count"] == 3
    assert payload["odds_snapshots"][0]["source_event_id"] == "event-history"


def test_production_readiness_uses_live_data_quality_scope(monkeypatch) -> None:
    service = ProductReadService()
    monkeypatch.setattr(
        service,
        "provider_readiness",
        lambda: {
            "run_status": "READY",
            "required_for_live_pre_bet": ["football-data.org", "the-odds-api"],
        },
    )
    monkeypatch.setattr(
        service,
        "live_freshness",
        lambda: {"run_status": "READY", "blocking": [], "artifact_path": "reports/live_freshness/latest.json"},
    )
    monkeypatch.setattr(
        service,
        "data_quality_audit",
        lambda: {
            "run_status": "WARN",
            "production_scope_status": "PASS",
            "warnings": ["historical stats are incomplete"],
            "blocks": [],
            "scopes": {
                "live_pre_bet_quality": {"status": "PASS", "warnings": [], "blocks": []},
            },
            "artifact_path": "reports/data_quality/latest.json",
        },
    )

    payload = service.production_readiness()
    data_quality = [check for check in payload["checks"] if check["check"] == "data_quality"][0]

    assert data_quality["status"] == "PASS"


def test_baseline_commands_are_ready() -> None:
    service = ProductReadService()
    assert service.ingest_sample()["run_status"] == "READY"
    assert service.train_baseline()["run_status"] == "READY"
    assert service.backtest_baseline()["run_status"] == "READY"


def test_dixon_coles_probability_surface() -> None:
    rows = sample_training_rows()
    prediction = DixonColesGoalModel().fit(rows).predict_match("team:eng:arsenal", "team:eng:brighton")
    assert abs(sum(prediction.markets["1X2"].probabilities.values()) - 1) < 0.00001
