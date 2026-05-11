from pathlib import Path

import httpx

from fp.config import Settings
from fp.data_sources.statsbomb_open_data import (
    extract_shots,
    fetch_competitions_snapshot,
    fetch_events_snapshot,
    fetch_matches_snapshot,
    shots_to_rows,
)
from fp.models.xg import ShotXGModel
from fp.storage.artifacts import ArtifactStore


def _events() -> list[dict]:
    return [
        {
            "id": "shot-1",
            "type": {"name": "Shot"},
            "team": {"name": "Team A"},
            "player": {"name": "Forward A"},
            "minute": 12,
            "location": [108.0, 40.0],
            "play_pattern": {"name": "Regular Play"},
            "shot": {
                "body_part": {"name": "Right Foot"},
                "type": {"name": "Open Play"},
                "outcome": {"name": "Goal"},
                "statsbomb_xg": 0.42,
            },
        },
        {
            "id": "shot-2",
            "type": {"name": "Shot"},
            "team": {"name": "Team B"},
            "minute": 55,
            "location": [95.0, 52.0],
            "play_pattern": {"name": "From Corner"},
            "under_pressure": True,
            "shot": {
                "body_part": {"name": "Head"},
                "type": {"name": "Open Play"},
                "outcome": {"name": "Saved"},
            },
        },
        {"id": "pass-1", "type": {"name": "Pass"}},
    ]


def test_statsbomb_shot_extraction_and_xg_model() -> None:
    shots = extract_shots(_events(), match_id="123")
    rows = shots_to_rows(shots)
    predictions = ShotXGModel().fit(rows).predict_many(rows)

    assert len(shots) == 2
    assert rows[0]["is_goal"] == 1
    assert rows[0]["distance_to_goal"] < rows[1]["distance_to_goal"]
    assert all(0.0 < prediction.xg < 1.0 for prediction in predictions)
    assert predictions[0].xg > predictions[1].xg


def test_statsbomb_events_snapshot_writes_raw_and_metadata(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://example.test/data/events/123.json"
        return httpx.Response(200, json=_events())

    settings = Settings(data_dir=tmp_path / "data", database_url=f"sqlite:///{tmp_path / 'signal_xi.db'}")
    snapshot = fetch_events_snapshot(
        "123",
        store=ArtifactStore(settings),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        base_url="https://example.test/data",
    )

    assert snapshot.metadata.row_count == 3
    assert len(snapshot.shots) == 2
    assert Path(snapshot.raw_path).exists()
    assert Path(snapshot.metadata_path).exists()


def test_statsbomb_open_data_catalog_snapshots(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://example.test/data/competitions.json":
            return httpx.Response(200, json=[{"competition_id": 2, "season_id": 44, "competition_name": "Premier League"}])
        assert str(request.url) == "https://example.test/data/matches/2/44.json"
        return httpx.Response(200, json=[{"match_id": 123, "home_team": {"home_team_name": "Team A"}}])

    settings = Settings(data_dir=tmp_path / "data", database_url=f"sqlite:///{tmp_path / 'signal_xi.db'}")
    client = httpx.Client(transport=httpx.MockTransport(handler))

    competitions = fetch_competitions_snapshot(
        store=ArtifactStore(settings),
        client=client,
        base_url="https://example.test/data",
    )
    matches = fetch_matches_snapshot(
        2,
        44,
        store=ArtifactStore(settings),
        client=client,
        base_url="https://example.test/data",
    )

    assert competitions.metadata.row_count == 1
    assert matches.metadata.row_count == 1
    assert Path(competitions.raw_path).exists()
    assert Path(matches.raw_path).exists()
