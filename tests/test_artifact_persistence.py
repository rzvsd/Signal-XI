from pathlib import Path

from fp.config import Settings
from fp.api.services import ProductReadService
from fp.storage.artifacts import ArtifactStore


def test_artifact_store_writes_json(tmp_path: Path) -> None:
    store = ArtifactStore(Settings(data_dir=tmp_path / "data"))
    path = store.write_data("predictions/example.json", {"ok": True})
    assert path.exists()
    assert store.read_json(path)["ok"] is True


def test_service_commands_write_artifacts() -> None:
    service = ProductReadService()
    ingest = service.ingest_sample()
    prediction = service.prediction("sample-match-1")
    review = service.review("sample-match-1")
    backtest = service.backtest_baseline()
    benchmark = service.educational_benchmark()
    performance = service.performance_report()

    for payload in (ingest, prediction, review, backtest, benchmark, performance):
        paths = [value for key, value in payload.items() if key.endswith("_path") or key == "artifact_path"]
        assert paths
        assert all(Path(path).exists() for path in paths)
    assert ingest["database_counts"]["matches"] >= 1
    assert set(performance["markets"]) == {"1X2", "OU_2_5", "BTTS"}
    assert performance["markets"]["1X2"]["production_model"] == "bluebook_ensemble"
