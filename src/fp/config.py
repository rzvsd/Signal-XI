from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    app_env: str = "local"
    log_level: str = "INFO"
    data_dir: Path = Path("data")
    report_dir: Path = Path("reports")
    database_url: str = "sqlite:///data/signal_xi.db"
    football_data_org_api_key: str | None = None
    the_odds_api_key: str | None = None
    api_football_key: str | None = None
    signal_xi_api_key: str | None = None
    default_football_data_org_competition: str = "PL"
    default_odds_sport_key: str = "soccer_epl"
    default_odds_regions: str = "uk"
    default_api_football_league: int = 39
    default_api_football_season: int = 2025
    max_live_odds_age_minutes: int = 30
    max_live_fixture_age_minutes: int = 720

    @property
    def offline_ready(self) -> bool:
        return True

    @property
    def live_ready(self) -> bool:
        return bool(self.football_data_org_api_key and self.the_odds_api_key)


def _empty_to_none(value: str | None) -> str | None:
    return value if value else None


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _dotenv_values(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def _settings_value(name: str, default: str) -> str:
    env_value = os.getenv(name)
    if env_value is not None:
        return env_value
    dotenv_path = Path(os.getenv("SIGNAL_XI_ENV_FILE", _project_root() / ".env"))
    return _dotenv_values(dotenv_path).get(name, default)


def load_settings() -> Settings:
    return Settings(
        app_env=_settings_value("APP_ENV", "local"),
        log_level=_settings_value("LOG_LEVEL", "INFO"),
        data_dir=Path(_settings_value("DATA_DIR", "data")),
        report_dir=Path(_settings_value("REPORT_DIR", "reports")),
        database_url=_settings_value("DATABASE_URL", "sqlite:///data/signal_xi.db"),
        football_data_org_api_key=_empty_to_none(_settings_value("FOOTBALL_DATA_ORG_API_KEY", "")),
        the_odds_api_key=_empty_to_none(_settings_value("THE_ODDS_API_KEY", "")),
        api_football_key=_empty_to_none(_settings_value("API_FOOTBALL_KEY", "")),
        signal_xi_api_key=_empty_to_none(_settings_value("SIGNAL_XI_API_KEY", "")),
        default_football_data_org_competition=_settings_value("DEFAULT_FOOTBALL_DATA_ORG_COMPETITION", "PL"),
        default_odds_sport_key=_settings_value("DEFAULT_ODDS_SPORT_KEY", "soccer_epl"),
        default_odds_regions=_settings_value("DEFAULT_ODDS_REGIONS", "uk"),
        default_api_football_league=int(_settings_value("DEFAULT_API_FOOTBALL_LEAGUE", "39")),
        default_api_football_season=int(_settings_value("DEFAULT_API_FOOTBALL_SEASON", "2025")),
        max_live_odds_age_minutes=int(_settings_value("MAX_LIVE_ODDS_AGE_MINUTES", "30")),
        max_live_fixture_age_minutes=int(_settings_value("MAX_LIVE_FIXTURE_AGE_MINUTES", "720")),
    )
