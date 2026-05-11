from pathlib import Path

import httpx

from fp.config import Settings
from fp.data_sources.football_data_co_uk import fetch_csv_snapshot
from fp.storage.artifacts import ArtifactStore
from fp.storage.sqlite_store import SQLiteStore


def test_football_data_snapshot_download_parse_and_persist(tmp_path: Path) -> None:
    csv_payload = "\n".join(
        [
            "Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,B365H,B365D,B365A,HS,AS,HC,AC",
            "E0,16/08/2024,20:00,Man United,Fulham,1,0,H,1.65,4.00,5.50,14,10,7,8",
            "E0,17/08/2024,15:00,Arsenal,Wolves,2,0,H,1.30,5.50,10.00,18,9,8,2",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://example.test/mmz4281/2425/E0.csv"
        return httpx.Response(200, text=csv_payload)

    settings = Settings(data_dir=tmp_path / "data", database_url=f"sqlite:///{tmp_path / 'signal_xi.db'}")
    store = ArtifactStore(settings)
    client = httpx.Client(transport=httpx.MockTransport(handler))

    snapshot = fetch_csv_snapshot(
        season_code="2425",
        league_code="E0",
        season_label="2024-2025",
        store=store,
        client=client,
        base_url="https://example.test/mmz4281",
    )

    assert snapshot.provider == "football-data.co.uk"
    assert snapshot.metadata.row_count == 2
    assert Path(snapshot.raw_path).exists()
    assert Path(snapshot.metadata_path).exists()
    assert snapshot.matches[0].competition_id == "competition:eng:premier-league"
    assert snapshot.matches[0].home_team_id == "team:eng:manchester-united"
    assert snapshot.matches[0].raw_snapshot_path == snapshot.raw_path
    assert snapshot.matches[0].stats["home_corners"] == 7.0
    assert snapshot.matches[0].odds["home"] == 1.65

    database = SQLiteStore(settings)
    database.upsert_matches(snapshot.matches)
    database.upsert_raw_snapshot(
        "football-data.co.uk:2425:E0",
        snapshot.provider,
        snapshot.raw_path,
        {"metadata": snapshot.metadata},
    )

    counts = database.counts()
    assert counts["matches"] == 2
    assert counts["raw_snapshots"] == 1
    training_rows = database.training_rows()
    assert training_rows[0]["odds_home"] == 1.65
    assert training_rows[0]["odds_draw"] == 4.00
    assert training_rows[0]["odds_away"] == 5.50
    assert database.list_teams(search="Manchester United")[0]["team_id"] == "team:eng:manchester-united"
