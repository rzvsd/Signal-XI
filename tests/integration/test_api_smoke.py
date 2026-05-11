from fastapi.testclient import TestClient

from fp.api.main import create_app


client = TestClient(create_app())


def test_health_returns_200() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "upstream_status" in body


def test_upcoming_matches_contract_returns_canonical_list() -> None:
    response = client.get("/matches/upcoming")

    assert response.status_code == 200
    body = response.json()
    assert body["matches"]
    assert body["data_status"] == "READY"


def test_stored_matches_route_returns_db_rows() -> None:
    client.get("/matches/upcoming")
    response = client.get("/matches/stored")

    assert response.status_code == 200
    assert "database_path" in response.json()


def test_prediction_contract_returns_no_signal_explanation() -> None:
    response = client.get("/predictions/sample-match-1")

    assert response.status_code == 200
    body = response.json()
    assert body["canonical_match_id"] == "sample-match-1"
    assert body["model_status"] == "READY"
    assert set(body["probabilities"]) == {"HOME", "DRAW", "AWAY"}
    assert abs(sum(body["probabilities"].values()) - 1) < 0.00001
