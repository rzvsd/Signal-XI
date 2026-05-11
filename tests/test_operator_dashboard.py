from __future__ import annotations

import json

from fastapi.testclient import TestClient

from fp.api.main import create_app


def test_operator_shell_is_public_in_production_without_live_data(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "")
    client = TestClient(create_app())

    response = client.get("/operator")

    assert response.status_code == 200
    assert "Signal XI Operator" in response.text
    assert "/operator/state" in response.text
    assert "/operator/run-now" in response.text
    assert "Run now" in response.text
    assert "All Games" in response.text
    assert "Historical Performance" in response.text
    assert "production_readiness" not in response.text
    assert "SIGNAL_XI_API_KEY" not in response.text
    assert "x-signal-xi-key" in response.text


def test_operator_state_requires_key_in_production(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "test-secret")
    client = TestClient(create_app())

    blocked = client.get("/operator/state")
    wrong = client.get("/operator/state", headers={"x-signal-xi-key": "wrong"})
    allowed = client.get("/operator/state", headers={"x-signal-xi-key": "test-secret"})

    assert blocked.status_code == 401
    assert wrong.status_code == 401
    assert allowed.status_code == 200
    body = allowed.json()
    assert "generated_at" in body
    assert "artifacts" in body


def test_operator_state_fails_closed_without_production_key(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "")
    client = TestClient(create_app())

    response = client.get("/operator/state")

    assert response.status_code == 503


def test_operator_state_aggregates_existing_artifacts_and_reports_missing(
    monkeypatch, tmp_path
) -> None:
    report_dir = tmp_path / "reports"
    readiness_path = report_dir / "production_readiness" / "latest.json"
    digest_path = report_dir / "signal_digest" / "latest.json"
    readiness_path.parent.mkdir(parents=True)
    digest_path.parent.mkdir(parents=True)
    readiness_path.write_text(
        json.dumps({"run_status": "READY", "checks": [{"check": "api", "status": "READY"}]}),
        encoding="utf-8",
    )
    digest_path.write_text(
        json.dumps({"run_status": "READY", "board_counts": {"value_candidates": 2}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "test-secret")
    monkeypatch.setenv("REPORT_DIR", str(report_dir))
    client = TestClient(create_app())

    response = client.get("/operator/state", headers={"x-signal-xi-key": "test-secret"})

    assert response.status_code == 200
    artifacts = response.json()["artifacts"]
    assert artifacts["readiness"]["status"] == "READY"
    assert artifacts["readiness"]["payload"]["run_status"] == "READY"
    assert artifacts["signal_digest"]["payload"]["board_counts"]["value_candidates"] == 2
    assert artifacts["performance"]["status"] == "MISSING"
    assert artifacts["accepted_strategies"]["status"] == "MISSING"
    assert artifacts["production_run"]["status"] == "MISSING"
    assert artifacts["model_health"]["status"] == "MISSING"
    assert artifacts["backup_verify"]["status"] == "MISSING"
    assert artifacts["scheduler_latest"]["status"] == "MISSING"
    assert artifacts["scheduler_registration"]["status"] == "MISSING"


def test_operator_state_reads_powershell_utf8_bom_artifacts(monkeypatch, tmp_path) -> None:
    report_dir = tmp_path / "reports"
    scheduler_path = report_dir / "scheduler" / "latest.json"
    scheduler_path.parent.mkdir(parents=True)
    scheduler_path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"run_status": "READY"}).encode())
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "test-secret")
    monkeypatch.setenv("REPORT_DIR", str(report_dir))
    client = TestClient(create_app())

    response = client.get("/operator/state", headers={"x-signal-xi-key": "test-secret"})

    assert response.status_code == 200
    scheduler = response.json()["artifacts"]["scheduler_latest"]
    assert scheduler["status"] == "READY"
    assert scheduler["payload"]["run_status"] == "READY"


def test_operator_run_now_uses_weekly_window(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "test-secret")
    monkeypatch.setenv("REPORT_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'signal_xi.db'}")
    client = TestClient(create_app())

    response = client.post("/operator/run-now", headers={"x-signal-xi-key": "test-secret"})

    assert response.status_code == 200
    body = response.json()
    assert body["fixture_window"]["timezone"] == "Europe/Bucharest"
    assert body["fixture_window"]["date_from"] <= body["fixture_window"]["date_to"]
    assert "production_run" in body
