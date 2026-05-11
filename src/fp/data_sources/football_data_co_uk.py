from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from datetime import UTC, datetime, time

import httpx
import pandas as pd

from fp.canonical.ids import canonical_competition_id, canonical_match_id, canonical_season_id
from fp.canonical.schemas import CanonicalMatch
from fp.canonical.team_identity import resolve_team_identity
from fp.storage.artifacts import ArtifactStore


@dataclass(frozen=True)
class RawSnapshotMeta:
    source_url: str
    fetched_at: str
    checksum_sha256: str
    row_count: int
    file_size_bytes: int


@dataclass(frozen=True)
class FootballDataCsvSnapshot:
    provider: str
    league_code: str
    season_code: str
    season_label: str
    source_url: str
    raw_path: str
    metadata_path: str
    metadata: RawSnapshotMeta
    matches: list[CanonicalMatch]


COLUMN_MAP = {
    "Date": "date",
    "Time": "time",
    "Div": "division",
    "HomeTeam": "home_team",
    "AwayTeam": "away_team",
    "FTHG": "home_goals",
    "FTAG": "away_goals",
    "FTR": "result",
    "B365H": "odds_home",
    "B365D": "odds_draw",
    "B365A": "odds_away",
    "AvgH": "avg_odds_home",
    "AvgD": "avg_odds_draw",
    "AvgA": "avg_odds_away",
    "HS": "HS",
    "AS": "AS",
    "HC": "HC",
    "AC": "AC",
}

DIVISION_TO_COMPETITION = {
    "E0": ("eng", "Premier League"),
    "E1": ("eng", "Championship"),
    "SP1": ("esp", "La Liga"),
    "D1": ("deu", "Bundesliga"),
    "I1": ("ita", "Serie A"),
    "F1": ("fra", "Ligue 1"),
}

BASE_URL = "https://www.football-data.co.uk/mmz4281"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_csv_snapshot(
    season_code: str,
    league_code: str,
    season_label: str,
    country_code: str = "eng",
    store: ArtifactStore | None = None,
    client: httpx.Client | None = None,
    base_url: str = BASE_URL,
) -> FootballDataCsvSnapshot:
    """Download one football-data.co.uk CSV and convert it to canonical matches."""

    store = store or ArtifactStore()
    source_url = f"{base_url.rstrip('/')}/{season_code}/{league_code}.csv"
    owns_client = client is None
    http_client = client or httpx.Client(timeout=30.0, follow_redirects=True)
    try:
        response = http_client.get(source_url)
        response.raise_for_status()
    finally:
        if owns_client:
            http_client.close()

    raw_path = store.settings.data_dir / "raw" / "football_data_co_uk" / season_code / f"{league_code}.csv"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(response.content)

    matches = parse_csv(
        raw_path,
        season_label=season_label,
        country_code=country_code,
        raw_snapshot_path=str(raw_path),
    )
    if not isinstance(matches, list):
        raise TypeError("football-data.co.uk canonical parse unexpectedly returned a dataframe")

    metadata = RawSnapshotMeta(
        source_url=source_url,
        fetched_at=datetime.now(UTC).isoformat(),
        checksum_sha256=sha256_file(raw_path),
        row_count=len(matches),
        file_size_bytes=raw_path.stat().st_size,
    )
    metadata_path = store.write_data(
        f"raw/football_data_co_uk/{season_code}/{league_code}.metadata.json",
        metadata,
    )
    return FootballDataCsvSnapshot(
        provider="football-data.co.uk",
        league_code=league_code,
        season_code=season_code,
        season_label=season_label,
        source_url=source_url,
        raw_path=str(raw_path),
        metadata_path=str(metadata_path),
        metadata=metadata,
        matches=matches,
    )


def parse_csv(
    path: str | Path,
    season_label: str | None = None,
    country_code: str = "eng",
    raw_snapshot_path: str | None = None,
) -> pd.DataFrame | list[CanonicalMatch]:
    dataframe = pd.read_csv(path)
    selected = {src: dst for src, dst in COLUMN_MAP.items() if src in dataframe.columns}
    parsed = dataframe.rename(columns=selected)[list(selected.values())].copy()
    for column in ("home_team", "away_team"):
        if column in parsed:
            parsed[column] = parsed[column].astype(str).str.strip()
    if {"home_goals", "away_goals"}.issubset(parsed.columns):
        parsed["computed_result"] = parsed.apply(_result_from_score, axis=1)
    if season_label is not None:
        return _to_canonical_matches(
            parsed,
            season_label=season_label,
            country_code=country_code,
            raw_snapshot_path=raw_snapshot_path,
        )
    return parsed


def _to_canonical_matches(
    dataframe: pd.DataFrame,
    season_label: str,
    country_code: str,
    raw_snapshot_path: str | None = None,
) -> list[CanonicalMatch]:
    season_id = canonical_season_id(season_label)
    matches: list[CanonicalMatch] = []
    for idx, row in dataframe.iterrows():
        division = str(row.get("division", "") or "")
        row_country, league_name = DIVISION_TO_COMPETITION.get(division, (country_code, "league"))
        competition_id = canonical_competition_id(row_country, league_name)
        kickoff = _parse_kickoff(str(row["date"]), str(row.get("time", "") or ""))
        home_identity = resolve_team_identity(str(row["home_team"]), row_country, provider="football-data.co.uk")
        away_identity = resolve_team_identity(str(row["away_team"]), row_country, provider="football-data.co.uk")
        home_id = home_identity.canonical_team_id
        away_id = away_identity.canonical_team_id
        stats = {
            "home_shots": _optional_number(row.get("HS")),
            "away_shots": _optional_number(row.get("AS")),
            "home_corners": _optional_number(row.get("HC")),
            "away_corners": _optional_number(row.get("AC")),
        }
        odds = {
            key: value
            for key, value in {
                "home": _optional_number(row.get("odds_home")),
                "draw": _optional_number(row.get("odds_draw")),
                "away": _optional_number(row.get("odds_away")),
            }.items()
            if value is not None
        }
        match_key = canonical_match_id(competition_id, season_id, kickoff, home_id, away_id)
        home_goals = int(row["home_goals"]) if pd.notna(row.get("home_goals")) else None
        away_goals = int(row["away_goals"]) if pd.notna(row.get("away_goals")) else None
        matches.append(
            CanonicalMatch(
                canonical_match_id=match_key,
                competition_id=competition_id,
                season_id=season_id,
                kickoff_utc=kickoff,
                home_team_id=home_id,
                away_team_id=away_id,
                home_team_name=str(row["home_team"]),
                away_team_name=str(row["away_team"]),
                home_goals=home_goals,
                away_goals=away_goals,
                status="FINISHED" if home_goals is not None and away_goals is not None else "SCHEDULED",
                source_system="football-data.co.uk",
                source_match_id=f"football-data:{season_label}:{idx}",
                raw_snapshot_path=raw_snapshot_path,
                stats={k: v for k, v in stats.items() if v is not None},
                odds=odds,
            )
        )
    return matches


def _parse_date(value: str) -> datetime:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=UTC)
        except ValueError:
            pass
    return pd.to_datetime(value, dayfirst=True).to_pydatetime().replace(tzinfo=UTC)


def _parse_kickoff(date_value: str, time_value: str) -> datetime:
    parsed_date = _parse_date(date_value).date()
    parsed_time = time(15, 0)
    if time_value and time_value.lower() != "nan":
        for fmt in ("%H:%M", "%H.%M"):
            try:
                parsed_time = datetime.strptime(time_value, fmt).time()
                break
            except ValueError:
                pass
    return datetime.combine(parsed_date, parsed_time, tzinfo=UTC)


def _optional_number(value) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value)


def _result_from_score(row: pd.Series) -> str | None:
    if pd.isna(row["home_goals"]) or pd.isna(row["away_goals"]):
        return None
    if row["home_goals"] > row["away_goals"]:
        return "H"
    if row["home_goals"] < row["away_goals"]:
        return "A"
    return "D"


def validate_results(dataframe: pd.DataFrame) -> list[str]:
    errors: list[str] = []
    required = {"home_team", "away_team", "home_goals", "away_goals"}
    missing = required - set(dataframe.columns)
    if missing:
        errors.append(f"Missing required columns: {sorted(missing)}")
        return errors
    for idx, row in dataframe.iterrows():
        if not row["home_team"] or not row["away_team"]:
            errors.append(f"Row {idx} has missing team")
        if "result" in dataframe.columns and row.get("result") and row.get("computed_result"):
            if row["result"] != row["computed_result"]:
                errors.append(f"Row {idx} result does not match score")
    return errors
