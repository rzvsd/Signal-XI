from pathlib import Path

from fp.config import load_settings


def test_operator_scripts_exist() -> None:
    assert Path("scripts/configure_operator_key.ps1").exists()
    assert Path("scripts/verify_protected_api.ps1").exists()
    assert Path("scripts/production_doctor.ps1").exists()


def test_production_doctor_checks_core_surfaces() -> None:
    script = Path("scripts/production_doctor.ps1").read_text(encoding="utf-8")
    assert "/health" in script
    assert "/operator/state" in script
    assert "Get-ScheduledTask" in script
    assert "backup_verify" in script
    assert "scheduler_registration" in script
    assert "reports\\ops_doctor" in script
    assert "latest.json" in script


def test_secret_patterns_are_ignored_by_docker_context() -> None:
    dockerignore = Path(".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in dockerignore
    assert ".env.*" in dockerignore


def test_settings_load_without_api_keys() -> None:
    settings = load_settings()
    assert settings.offline_ready is True


def test_settings_loads_dotenv_file(monkeypatch, tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "FOOTBALL_DATA_ORG_API_KEY=file-fixture-key\n"
        "THE_ODDS_API_KEY='file-odds-key'\n"
        "DEFAULT_ODDS_SPORT_KEY=soccer_spain_la_liga\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("SIGNAL_XI_ENV_FILE", str(env_file))
    monkeypatch.delenv("FOOTBALL_DATA_ORG_API_KEY", raising=False)
    monkeypatch.delenv("THE_ODDS_API_KEY", raising=False)
    monkeypatch.delenv("DEFAULT_ODDS_SPORT_KEY", raising=False)

    settings = load_settings()

    assert settings.live_ready is True
    assert settings.default_odds_sport_key == "soccer_spain_la_liga"
