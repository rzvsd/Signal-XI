from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from fp.data_sources.football_data_co_uk import RawSnapshotMeta, sha256_file
from fp.storage.artifacts import ArtifactStore


BASE_URL = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"


@dataclass(frozen=True)
class StatsBombShot:
    match_id: str
    event_id: str
    team_name: str
    player_name: str | None
    minute: int
    x: float
    y: float
    distance_to_goal: float
    angle_to_goal: float
    body_part: str
    play_pattern: str
    shot_type: str
    under_pressure: bool
    outcome: str
    is_goal: int
    statsbomb_xg: float | None = None


@dataclass(frozen=True)
class StatsBombEventsSnapshot:
    provider: str
    match_id: str
    source_url: str
    raw_path: str
    metadata_path: str
    metadata: RawSnapshotMeta
    shots: list[StatsBombShot]


@dataclass(frozen=True)
class StatsBombCatalogSnapshot:
    provider: str
    catalog_type: str
    source_url: str
    raw_path: str
    metadata_path: str
    metadata: RawSnapshotMeta
    rows: list[dict[str, Any]]


def fetch_competitions_snapshot(
    store: ArtifactStore | None = None,
    client: httpx.Client | None = None,
    base_url: str = BASE_URL,
) -> StatsBombCatalogSnapshot:
    return _fetch_catalog_snapshot(
        path="competitions.json",
        catalog_type="competitions",
        raw_name="competitions.json",
        store=store,
        client=client,
        base_url=base_url,
    )


def fetch_matches_snapshot(
    competition_id: int | str,
    season_id: int | str,
    store: ArtifactStore | None = None,
    client: httpx.Client | None = None,
    base_url: str = BASE_URL,
) -> StatsBombCatalogSnapshot:
    raw_name = f"{competition_id}_{season_id}.json"
    return _fetch_catalog_snapshot(
        path=f"matches/{competition_id}/{season_id}.json",
        catalog_type="matches",
        raw_name=raw_name,
        store=store,
        client=client,
        base_url=base_url,
    )


def fetch_events_snapshot(
    match_id: str,
    store: ArtifactStore | None = None,
    client: httpx.Client | None = None,
    base_url: str = BASE_URL,
) -> StatsBombEventsSnapshot:
    store = store or ArtifactStore()
    source_url = f"{base_url.rstrip('/')}/events/{match_id}.json"
    owns_client = client is None
    http_client = client or httpx.Client(timeout=30.0, follow_redirects=True)
    try:
        response = http_client.get(source_url)
        response.raise_for_status()
    finally:
        if owns_client:
            http_client.close()

    raw_path = store.settings.data_dir / "raw" / "statsbomb_open_data" / "events" / f"{match_id}.json"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(response.content)

    events = response.json()
    shots = extract_shots(events, match_id=match_id)
    metadata = RawSnapshotMeta(
        source_url=source_url,
        fetched_at=datetime.now(UTC).isoformat(),
        checksum_sha256=sha256_file(raw_path),
        row_count=len(events),
        file_size_bytes=raw_path.stat().st_size,
    )
    metadata_path = store.write_data(
        f"raw/statsbomb_open_data/events/{match_id}.metadata.json",
        metadata,
    )
    return StatsBombEventsSnapshot(
        provider="StatsBomb Open Data",
        match_id=match_id,
        source_url=source_url,
        raw_path=str(raw_path),
        metadata_path=str(metadata_path),
        metadata=metadata,
        shots=shots,
    )


def _fetch_catalog_snapshot(
    path: str,
    catalog_type: str,
    raw_name: str,
    store: ArtifactStore | None = None,
    client: httpx.Client | None = None,
    base_url: str = BASE_URL,
) -> StatsBombCatalogSnapshot:
    store = store or ArtifactStore()
    source_url = f"{base_url.rstrip('/')}/{path}"
    owns_client = client is None
    http_client = client or httpx.Client(timeout=30.0, follow_redirects=True)
    try:
        response = http_client.get(source_url)
        response.raise_for_status()
    finally:
        if owns_client:
            http_client.close()

    raw_path = store.settings.data_dir / "raw" / "statsbomb_open_data" / catalog_type / raw_name
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(response.content)
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError(f"StatsBomb Open Data {catalog_type} response must be a list")
    metadata = RawSnapshotMeta(
        source_url=source_url,
        fetched_at=datetime.now(UTC).isoformat(),
        checksum_sha256=sha256_file(raw_path),
        row_count=len(rows),
        file_size_bytes=raw_path.stat().st_size,
    )
    metadata_path = store.write_data(
        f"raw/statsbomb_open_data/{catalog_type}/{raw_name}.metadata.json",
        metadata,
    )
    return StatsBombCatalogSnapshot(
        provider="StatsBomb Open Data",
        catalog_type=catalog_type,
        source_url=source_url,
        raw_path=str(raw_path),
        metadata_path=str(metadata_path),
        metadata=metadata,
        rows=rows,
    )


def extract_shots(events: list[dict[str, Any]], match_id: str) -> list[StatsBombShot]:
    shots: list[StatsBombShot] = []
    for event in events:
        if _name(event.get("type")) != "Shot":
            continue
        location = event.get("location") or [0, 40]
        shot = event.get("shot") or {}
        x = float(location[0])
        y = float(location[1])
        outcome = _name(shot.get("outcome")) or "Unknown"
        shots.append(
            StatsBombShot(
                match_id=match_id,
                event_id=str(event.get("id", "")),
                team_name=_name(event.get("team")) or "Unknown",
                player_name=_name(event.get("player")),
                minute=int(event.get("minute") or 0),
                x=x,
                y=y,
                distance_to_goal=_distance_to_goal(x, y),
                angle_to_goal=_angle_to_goal(x, y),
                body_part=_name(shot.get("body_part")) or "Unknown",
                play_pattern=_name(event.get("play_pattern")) or "Unknown",
                shot_type=_name(shot.get("type")) or "Unknown",
                under_pressure=bool(event.get("under_pressure", False)),
                outcome=outcome,
                is_goal=1 if outcome == "Goal" else 0,
                statsbomb_xg=_optional_float(shot.get("statsbomb_xg")),
            )
        )
    return shots


def shots_to_rows(shots: list[StatsBombShot]) -> list[dict[str, Any]]:
    return [
        {
            "match_id": shot.match_id,
            "event_id": shot.event_id,
            "team_name": shot.team_name,
            "player_name": shot.player_name,
            "minute": shot.minute,
            "x": shot.x,
            "y": shot.y,
            "distance_to_goal": shot.distance_to_goal,
            "angle_to_goal": shot.angle_to_goal,
            "body_part": shot.body_part,
            "play_pattern": shot.play_pattern,
            "shot_type": shot.shot_type,
            "under_pressure": shot.under_pressure,
            "outcome": shot.outcome,
            "is_goal": shot.is_goal,
            "statsbomb_xg": shot.statsbomb_xg,
        }
        for shot in shots
    ]


def _distance_to_goal(x: float, y: float) -> float:
    return math.sqrt((120.0 - x) ** 2 + (40.0 - y) ** 2)


def _angle_to_goal(x: float, y: float) -> float:
    goal_x = 120.0
    left_post_y = 36.0
    right_post_y = 44.0
    numerator = 8.0 * (goal_x - x)
    denominator = (goal_x - x) ** 2 + (left_post_y - y) * (right_post_y - y)
    if denominator <= 0:
        return math.pi
    return abs(math.atan2(numerator, denominator))


def _name(value: Any) -> str | None:
    if isinstance(value, dict):
        name = value.get("name")
        return str(name) if name else None
    return None


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)
