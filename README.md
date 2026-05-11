# Signal XI

Signal XI is a cheap-first pre-match football probability engine.

The MVP focuses on:

- historical data ingestion
- canonical team and match identity
- leakage-safe feature generation
- Poisson, Dixon-Coles, Elo, ML, league-personality, style, xG, and set-piece ensemble channels
- calibrated probabilities
- market comparison
- cautious `NO_SIGNAL` / value-signal recommendations
- explainable match cards

The production prediction contract follows the bluebook ensemble shape. Available
channels are blended per market; unavailable channels such as missing xG or
set-piece feeds are reported explicitly and excluded from the active weights.

The build contract lives in [football_predictor_blue_book.md](football_predictor_blue_book.md).

## Local Commands

```bash
python -m pytest
python -m fp.cli.main --help
python -m fp.cli.main ingest-football-data --season-code 2425 --season-label 2024-2025 --league-code E0
python -m fp.cli.main ingest-football-data-batch --season-code 2425 --season-label 2024-2025 --league-codes E0,SP1,D1,I1,F1
python -m fp.cli.main teams --search Arsenal
python -m fp.cli.main team-identity-report --search "Manchester United"
python -m fp.cli.main league-personality
python -m fp.cli.main predict-poisson --home Arsenal --away Brighton
python -m fp.cli.main prediction sample-match-1
python -m fp.cli.main predict-matchup --home Arsenal --away Brighton --odds-home 2.05 --odds-draw 3.55 --odds-away 3.80
python -m fp.cli.main signal-board --limit 20
python -m fp.cli.main staking-plan --bankroll 1000 --limit 20
python -m fp.cli.main paper-bets-place --bankroll 1000 --limit 20
python -m fp.cli.main paper-bets --limit 20
python -m fp.cli.main pre-bet-run --bankroll 1000 --limit 20
python -m fp.cli.main provider-readiness
python -m fp.cli.main live-sync
python -m fp.cli.main live-freshness
python -m fp.cli.main predict-live-odds --limit 20
python -m fp.cli.main pre-bet-run --bankroll 1000 --limit 20 --require-live
python -m fp.cli.main production-run --bankroll 1000 --limit 100 --date-from 2026-05-11 --date-to 2026-05-18
python -m fp.cli.main production-run --bankroll 1000 --limit 100 --place-paper --date-from 2026-05-11 --date-to 2026-05-18
python -m fp.cli.main production-readiness
python -m fp.cli.main production-backup
python -m fp.cli.main production-backup-verify
python -m fp.cli.main data-quality
python -m fp.cli.main model-health
python -m fp.cli.main signal-digest
python -m fp.cli.main benchmark-educational --market 1X2
python -m fp.cli.main benchmark-educational --market OU_2_5
python -m fp.cli.main benchmark-educational --market GG_NG
python -m fp.cli.main performance-report
python -m fp.cli.main statsbomb-open-competitions
python -m fp.cli.main statsbomb-open-matches --competition-id 2 --season-id 27
python -m fp.cli.main xg-statsbomb-events --match-id 3857256
$env:PYTHONPATH='src'; python -m uvicorn fp.api.main:app --host 127.0.0.1 --port 8000
```

## Verification

```bash
make verify
make docker-build
```

On this Windows laptop, use the PowerShell verifier because `make` may not be installed:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_local.ps1
docker compose build
```

The future GitHub Actions workflow in `.github/workflows/ci.yml` runs tests, lint, compile, and Docker build when this folder is initialized as a repository.

## Team Identity And Open Data

Provider team names are resolved through a canonical identity layer before training and prediction. This keeps aliases like `Man United`, `Man Utd`, and `Manchester United FC` on `team:eng:manchester-united`, and exposes coverage through `/matches/team-identity`.

StatsBomb support uses the free public GitHub JSON path for selected competitions, matches, and events. Use `statsbomb-open-competitions` to discover available public datasets, `statsbomb-open-matches` to fetch a competition/season match catalog, and `xg-statsbomb-events` for one event file.

## Operator Scripts

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_local.ps1
powershell -ExecutionPolicy Bypass -File scripts\configure_operator_key.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_production.ps1 -Bankroll 1000 -Limit 100
powershell -ExecutionPolicy Bypass -File scripts\run_production.ps1 -Bankroll 1000 -Limit 100 -PlacePaper -SkipSync
powershell -ExecutionPolicy Bypass -File scripts\start_api.ps1 -Port 8000
powershell -ExecutionPolicy Bypass -File scripts\register_production_task.ps1 -Weekly -DaysOfWeek Monday -At 00:00 -Bankroll 1000 -Limit 100
powershell -ExecutionPolicy Bypass -File scripts\verify_protected_api.ps1
powershell -ExecutionPolicy Bypass -File scripts\production_doctor.ps1
```

The default local operating mode is laptop-only and private. The Windows task runs every Monday at 00:00 laptop local time, which is Romania time when Windows is set to Romania. Each scheduled run syncs fixtures for today through the next 7 days, creates the production report, verifies backup, and writes the weekly digest with previous-7-days paper ROI at `reports/signal_digest/latest.md`.

The scheduler writes evidence under `reports/scheduler/` and blocks overlapping runs with both a Windows task setting and a local lock. The registration script writes `reports/scheduler/task_registration_latest.json`. The read-only operator dashboard is available at `http://127.0.0.1:8000/operator`; protected state loads from `/operator/state` with `x-signal-xi-key`.

## Docker Runtime

```powershell
docker compose up -d --build
```

The API is served on `http://127.0.0.1:8000`; Compose binds the port to localhost only. Compose reads `.env` at runtime and mounts local `data/` and `reports/`, so live snapshots, production reports, and the paper ledger persist outside the container.
