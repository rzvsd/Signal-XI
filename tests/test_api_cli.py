from fastapi.testclient import TestClient

from fp.api.main import app, create_app
from fp.cli.main import build_parser


def test_cli_help_parser_builds() -> None:
    parser = build_parser()
    args = parser.parse_args(["predict-poisson", "--home", "A", "--away", "B"])
    assert args.home == "A"
    assert parser.parse_args(["provider-readiness"]).command == "provider-readiness"
    assert parser.parse_args(["live-freshness"]).command == "live-freshness"
    assert parser.parse_args(["production-readiness"]).command == "production-readiness"
    assert parser.parse_args(["production-backup"]).command == "production-backup"
    assert parser.parse_args(["production-backup-verify", "--backup-path", "x.zip"]).backup_path == "x.zip"
    assert parser.parse_args(["signal-digest"]).command == "signal-digest"
    assert parser.parse_args(["live-sync", "--competition-code", "PL"]).competition_code == "PL"
    assert parser.parse_args(["sync-live-fixtures", "--competition-code", "PL"]).competition_code == "PL"
    assert parser.parse_args(["sync-live-odds", "--sport-key", "soccer_epl"]).sport_key == "soccer_epl"
    assert parser.parse_args(["odds-history", "--limit", "5"]).limit == 5
    assert parser.parse_args(["predict-live-odds", "--limit", "5"]).limit == 5
    assert parser.parse_args(["sync-api-football-fixtures", "--league", "39"]).league == 39
    ingest_args = parser.parse_args(
        [
            "ingest-football-data",
            "--season-code",
            "2425",
            "--season-label",
            "2024-2025",
            "--league-code",
            "E0",
        ]
    )
    assert ingest_args.league_code == "E0"
    batch_args = parser.parse_args(
        [
            "ingest-football-data-batch",
            "--season-code",
            "2425",
            "--season-label",
            "2024-2025",
            "--league-codes",
            "E0,SP1",
        ]
    )
    assert batch_args.league_codes == "E0,SP1"
    review_args = parser.parse_args(["review", "sample-match-1"])
    assert review_args.match_id == "sample-match-1"
    xg_args = parser.parse_args(["xg-statsbomb-events", "--match-id", "123"])
    assert xg_args.match_id == "123"
    assert parser.parse_args(["statsbomb-open-competitions"]).command == "statsbomb-open-competitions"
    statsbomb_matches_args = parser.parse_args(
        ["statsbomb-open-matches", "--competition-id", "2", "--season-id", "44"]
    )
    assert statsbomb_matches_args.competition_id == "2"
    assert statsbomb_matches_args.season_id == "44"
    matchup_args = parser.parse_args(["predict-matchup", "--home", "Arsenal", "--away", "Brighton"])
    assert matchup_args.home == "Arsenal"
    teams_args = parser.parse_args(["teams", "--search", "Arsenal"])
    assert teams_args.search == "Arsenal"
    team_identity_args = parser.parse_args(["team-identity-report", "--search", "Man United", "--limit", "5"])
    assert team_identity_args.search == "Man United"
    assert team_identity_args.limit == 5
    assert parser.parse_args(["league-personality"]).command == "league-personality"
    assert parser.parse_args(["prediction-history", "--limit", "5"]).limit == 5
    assert parser.parse_args(["review-history", "--limit", "5"]).limit == 5
    assert parser.parse_args(["signal-board", "--limit", "5"]).limit == 5
    assert parser.parse_args(["staking-plan", "--bankroll", "1000"]).bankroll == 1000
    assert parser.parse_args(["paper-bets-place", "--bankroll", "1000"]).bankroll == 1000
    assert parser.parse_args(["paper-bets", "--status", "OPEN"]).status == "OPEN"
    assert parser.parse_args(["paper-bets-settle", "--limit", "5"]).limit == 5
    pre_bet_args = parser.parse_args(["pre-bet-run", "--bankroll", "1000", "--require-live"])
    assert pre_bet_args.bankroll == 1000
    assert pre_bet_args.require_live is True
    production_args = parser.parse_args(
        [
            "production-run",
            "--bankroll",
            "1000",
            "--skip-sync",
            "--date-from",
            "2026-05-11",
            "--date-to",
            "2026-05-18",
        ]
    )
    assert production_args.bankroll == 1000
    assert production_args.skip_sync is True
    assert production_args.date_from == "2026-05-11"
    assert production_args.date_to == "2026-05-18"
    assert parser.parse_args(["data-quality"]).command == "data-quality"
    assert parser.parse_args(["performance-report"]).command == "performance-report"
    optimizer_args = parser.parse_args(["optimize-ensemble", "--epochs", "5", "--markets", "1X2"])
    assert optimizer_args.epochs == 5
    assert optimizer_args.markets == "1X2"


def test_api_health() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["app"] == "Signal XI"


def test_api_exposes_ingestion_routes() -> None:
    client = TestClient(app)
    paths = client.get("/openapi.json").json()["paths"]
    assert "/ingestion/football-data" in paths
    assert "/ingestion/football-data-batch" in paths
    assert "/ingestion/statsbomb-xg/{match_id}" in paths
    assert "/ingestion/statsbomb-open-competitions" in paths
    assert "/ingestion/statsbomb-open-matches" in paths
    assert "/predictions/matchup" in paths
    assert "/predictions/history" in paths
    assert "/predictions/signal-board" in paths
    assert "/predictions/staking-plan" in paths
    assert "/reviews/history" in paths
    assert "/audits/data-quality" in paths
    assert "/paper-bets" in paths
    assert "/paper-bets/place-from-plan" in paths
    assert "/paper-bets/settle" in paths
    assert "/operations/pre-bet-run" in paths
    assert "/operations/production-run" in paths
    assert "/operations/production-readiness" in paths
    assert "/operations/backup" in paths
    assert "/operations/backup/verify" in paths
    assert "/operations/signal-digest" in paths
    assert "/operations/performance-report" in paths
    assert "/operations/ensemble-optimizer" in paths
    assert "/operator/run-now" in paths
    assert "/operator/state" in paths
    assert "/live/provider-readiness" in paths
    assert "/live/freshness" in paths
    assert "/live/sync" in paths
    assert "/live/fixtures/football-data-org" in paths
    assert "/live/odds" in paths
    assert "/live/odds-history" in paths
    assert "/live/predictions" in paths
    assert "/live/fixtures/api-football" in paths
    assert "/matches/teams" in paths
    assert "/matches/team-identity" in paths
    assert "/matches/league-personality" in paths


def test_api_operator_key_protects_write_routes(monkeypatch) -> None:
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "test-secret")
    client = TestClient(create_app())
    blocked = client.post("/operations/pre-bet-run?bankroll=1000")
    assert blocked.status_code == 401
    allowed = client.post(
        "/operations/pre-bet-run?bankroll=1000",
        headers={"x-signal-xi-key": "test-secret"},
    )
    assert allowed.status_code == 200


def test_api_production_write_routes_fail_closed_without_key(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "")
    client = TestClient(create_app())
    blocked = client.post("/operations/pre-bet-run?bankroll=1000")
    assert blocked.status_code == 503
    assert "SIGNAL_XI_API_KEY" in blocked.json()["detail"]
    assert client.get("/health").status_code == 200
    assert client.get("/operations/production-readiness").status_code == 503


def test_api_production_read_routes_require_key(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "test-secret")
    client = TestClient(create_app())
    assert client.get("/health").status_code == 200
    blocked = client.get("/operations/production-readiness")
    assert blocked.status_code == 401
    allowed = client.get(
        "/operations/production-readiness",
        headers={"x-signal-xi-key": "test-secret"},
    )
    assert allowed.status_code == 200


def test_api_backup_route_is_protected(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "test-secret")
    client = TestClient(create_app())

    assert client.post("/operations/backup").status_code == 401
    wrong = client.post("/operations/backup", headers={"x-signal-xi-key": "wrong"})
    assert wrong.status_code == 401
    allowed = client.post("/operations/backup", headers={"x-signal-xi-key": "test-secret"})
    assert allowed.status_code == 200
    assert allowed.json()["run_status"] == "READY"


def test_api_backup_route_fails_closed_without_key(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SIGNAL_XI_API_KEY", "")
    client = TestClient(create_app())

    blocked = client.post("/operations/backup")

    assert blocked.status_code == 503
