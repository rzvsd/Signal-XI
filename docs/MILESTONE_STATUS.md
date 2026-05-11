# Milestone Status

Status values:

- `DONE_LOCAL`: implemented and locally verified with offline/sample data.
- `PROVIDER_BLOCKED`: needs real provider credentials, paid data, or commercial-use decision.
- `FUTURE`: intentionally later than the local MVP.

| Milestone | Status | Evidence | Notes |
|---|---|---|---|
| 1.1 Repository scaffold | DONE_LOCAL | `pyproject.toml`, `src/fp`, `tests` | Package, CLI, API, docs, tests, lint config. |
| 1.2 Configuration and secrets | DONE_LOCAL | `.env.example`, `.gitignore`, `src/fp/config.py` | API keys optional for offline workflows; `.env`, `data/`, and `reports/` are ignored for future git safety. |
| 1.3 OSS research and license audit | DONE_LOCAL | `docs/LICENSE_AUDIT.md` | No-license repos are inspiration only. |
| 1.4 Milestone gate | DONE_LOCAL | `python -m pytest -q`, `python -m ruff check .`, `python -m compileall -q src tests`, `.github/workflows/ci.yml` | Local gate is green and GitHub Actions CI is ready for when the folder becomes a repo. |
| 2.1 football-data.co.uk parser/backfill | DONE_LOCAL | `src/fp/data_sources/football_data_co_uk.py`, `data/raw/football_data_co_uk/2425/E0.csv` | Public single-league and batch CSV download, checksum metadata, canonical conversion, and SQLite persistence tested. |
| 3 Canonical identity and validation | DONE_LOCAL | `src/fp/canonical/*`, `src/fp/storage/sqlite_store.py` | Team IDs, match IDs, schemas, validators, SQLite persistence. |
| 4 Feature pipeline | DONE_LOCAL | `src/fp/features/*` | Rolling, rest, leakage, style, matchup, set-piece availability. |
| 5 Poisson baseline | DONE_LOCAL | `src/fp/models/poisson.py` | Score matrix, 1X2, O/U 2.5, BTTS. |
| 6 Elo engine | DONE_LOCAL | `src/fp/models/elo.py` | Dynamic ratings and 1X2 adapter. |
| 7 Backtesting and metrics | DONE_LOCAL | `src/fp/backtest/*` | Walk-forward splitter, Brier, log loss, calibration buckets. |
| 8 Current fixtures and odds | DONE_LOCAL | `src/fp/sample_data.py`, market cleaner, provider adapters, `reports/live_odds/latest.json` | Real provider calls are key-gated and now verified locally when `.env` contains provider keys. |
| 9 Dixon-Coles score model | DONE_LOCAL | `src/fp/models/dixon_coles.py` | Lightweight low-score correction MVP. |
| 10 ML comparison | DONE_LOCAL | `src/fp/models/ml_outcome.py`, `src/fp/backtest/educational_benchmarks.py` | Leakage-guarded rolling-history ML features, fast sklearn logistic/frequency fallback, and benchmark lab. |
| 10.5 League personality | DONE_LOCAL | `src/fp/league/*`, `SQLiteStore.league_summaries`, `league-personality` CLI | Profiles plus database-derived scoring/draw/BTTS/over tags. |
| 10.6 Style/set-piece/explanations | DONE_LOCAL | `src/fp/features/*`, `src/fp/explain/*` | Product explanations and no-signal reasons. |
| 11 Ensemble and risk | DONE_LOCAL | `src/fp/models/bluebook_ensemble.py`, `src/fp/models/ensemble.py`, `src/fp/risk/*` | Production predictions now follow the bluebook channel set: Poisson, Dixon-Coles, Elo, ML, league personality, style proxy, xG, and set-piece channels with explicit unavailable-channel reasons. |
| 12 API and CLI | DONE_LOCAL | `src/fp/api/*`, `src/fp/cli/main.py` | Bot routes and commands cover health, matches, predictions, signal board, reviews, ingestion, xG lab, and benchmarks. |
| 13 xG/event lab | DONE_LOCAL | `src/fp/data_sources/statsbomb_open_data.py`, `src/fp/models/xg.py`, `reports/xg/statsbomb_events_3857256.json` | StatsBomb Open Data event ingestion, shot extraction, and local xG report implemented. |
| 14 Monitoring/review/benchmarks | DONE_LOCAL | `src/fp/review/*`, benchmark command | Post-match review uses stored prediction plus final score when available; educational suite exists offline. |
| 14.5 Model-health truth report | DONE_LOCAL | `model-health`, `/model-health`, `reports/model_health/latest.json` | Reports stored prediction count, value-edge count, calibration buckets from finished stored matches, database counts, and live artifact freshness. |
| 15 Data-quality gate | DONE_LOCAL | `data-quality` CLI, `/audits/data-quality`, `reports/data_quality/latest.json` | Pre-bet audit checks source coverage, status counts, missing odds/stats, and duplicate source IDs. |
| 15.5 Scoped data-quality gate | DONE_LOCAL | `production_scope_status`, `training_quality`, `live_pre_bet_quality`, `research_optional_quality` | Production readiness now uses live pre-bet quality, while historical training/research gaps remain contextual instead of noisy production warnings. |
| 16 Staking discipline | DONE_LOCAL | `src/fp/risk/staking.py`, `staking-plan` CLI, `/predictions/staking-plan`, `reports/staking/latest.json` | Fractional-Kelly stake sizing with bankroll and max-exposure caps. |
| 17 Paper trading ledger | DONE_LOCAL | `paper-bets-place`, `paper-bets`, `paper-bets-settle`, `/paper-bets`, `reports/paper_bets/*` | Tracks paper stakes, settles against stored final scores, and reports ROI. |
| 18 Pre-bet run orchestration | DONE_LOCAL | `pre-bet-run`, `/operations/pre-bet-run`, `reports/pre_bet/latest.json` | Runs data-quality audit, signal board, staking plan, and optional paper placement as one operating command. |
| 18.5 Production paper close-loop | DONE_LOCAL | `production-run`, `paper_settlement`, `reports/paper_bets/settled_latest.json` | Production runs now attempt paper-bet settlement before and after the live pre-bet cycle and include settled/still-open counts in the production report. |
| 19 Live production gate | DONE_LOCAL | `provider-readiness`, `live-sync`, `--require-live`, `/live/*`, `reports/live_sync/latest.json` | Key-gated live fixture/odds sync exists and production pre-bet runs block without required live providers. |
| 20 Live fixture and odds normalization | DONE_LOCAL | `src/fp/data_sources/live_normalizers.py`, `odds_normalizers.py`, `reports/live_odds/latest.json` | football-data.org/API-Football fixtures canonicalize into SQLite; Odds API events normalize to best prices and clean probabilities. |
| 20.5 Durable odds history | DONE_LOCAL | `odds_snapshots`, `odds-history`, `/live/odds-history` | Normalized odds sync now persists one SQLite row per event/selection/sync with provider, market, selection, price, clean probability, overround, best bookmaker, and observed timestamp. |
| 21 Live odds prediction loop | DONE_LOCAL | `predict-live-odds`, `/live/predictions`, `reports/live_predictions/latest.json`, `reports/pre_bet/latest.json` | Latest verified run created 19 live odds predictions with 0 event errors; value/staking now use the selected outcome edge, and live mode scopes the board to current live events only. |
| 22 Live freshness gate | DONE_LOCAL | `live-freshness`, `/live/freshness`, `reports/live_freshness/latest.json` | Production pre-bet mode now blocks stale or missing live sync, fixture, or odds artifacts before generating picks. |
| 23 Operator API key guard | DONE_LOCAL | `SIGNAL_XI_API_KEY`, `x-signal-xi-key`, API middleware tests, `scripts/configure_operator_key.ps1`, `scripts/verify_protected_api.ps1` | In `APP_ENV=production`, `/health` stays public and every other HTTP route requires the operator key; protected routes fail closed until the key exists. |
| 24 Production operator run | DONE_LOCAL | `production-run`, `/operations/production-run`, `scripts/run_production.ps1`, `reports/production_run/latest.json` | One command runs readiness, date-windowed live sync, freshness, live-only pre-bet, staking, and a single production report. |
| 25 Container runtime | DONE_LOCAL | `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `docker compose build`, `GET /health` on port 8000 | Container builds and runs through Docker Desktop; API has Docker healthcheck, non-root runtime user, localhost-only port binding, and mounted `data/`/`reports/`. |
| 26 Windows scheduled-task setup | DONE_LOCAL | `scripts/register_production_task.ps1`, `reports/scheduler/task_registration_latest.json`, `reports/scheduler/latest.json` | The real Windows Scheduled Task supports the laptop-only weekly Monday 00:00 Romania/local schedule; installer uses `MultipleInstances=IgnoreNew`, task timeout, local lock, stale-lock recovery, overlap evidence, and per-command logs. |
| 27 Test runtime isolation | DONE_LOCAL | `tests/conftest.py`, `REPORT_DIR`, `.pytest_cache/signal_xi_runtime` | Automated tests use isolated data/report paths so they do not mutate live `data/` or `reports/` artifacts. |
| 28 Paper duplicate guard | DONE_LOCAL | `paper_bet_already_open`, `reports/paper_bets/placed_latest.json` | Repeated paper-placement runs skip already-open paper bets instead of creating duplicate open ledger rows. |
| 29 Production readiness gate | DONE_LOCAL | `production-readiness`, `/operations/production-readiness`, `reports/production_readiness/latest.json` | Readiness report checks live providers, freshness, data quality, latest production artifact, and production API write-key posture. |
| 30 Production backup/export | DONE_LOCAL | `production-backup`, `production-backup-verify`, `/operations/backup`, `/operations/backup/verify`, `reports/backups/latest.json`, `reports/backups/verify_latest.json` | Creates a manifest-backed zip backup of local data and report artifacts while excluding `.env` and prior backup archives; verification rejects unsafe paths/extra members, dry-restores to temp storage, and runs SQLite integrity checks. |
| 31 Signal digest | DONE_LOCAL | `signal-digest`, `/operations/signal-digest`, `reports/signal_digest/latest.md` | Creates a local operator digest with readiness, board counts, staking decisions, paper-ledger status, previous-7-days paper ROI, and source artifacts. |
| 32 Operator dashboard | DONE_LOCAL | `/operator`, `/operator/state`, `src/fp/api/routes_operator.py` | Read-only local dashboard shell plus protected state endpoint that aggregates existing readiness, production, digest, model, data-quality, backup, and scheduler artifacts. |
| 33 Provider error hardening | DONE_LOCAL | `src/fp/data_sources/base.py`, `tests/test_provider_adapters.py` | Live providers normalize timeout/network/auth/rate-limit/status/decode/normalization failures and redact query secrets before API, CLI, and scheduler logs. |
| 34 CI/release gate | DONE_LOCAL | `.github/workflows/ci.yml`, `Makefile verify`, `Makefile docker-build` | Future repository pushes/PRs will run tests, ruff, compileall, and Docker build. |
| 35 Production doctor | DONE_LOCAL | `scripts/production_doctor.ps1`, `reports/ops_doctor/latest.json` | One command verifies API health, protected operator state, production readiness, scheduler registration/run state, Windows Scheduled Task result, and backup dry restore. |
| 36 Historical market performance | DONE_LOCAL | `performance-report`, `/operations/performance-report`, `reports/performance/latest.json`, `/operator` | Walk-forward historical report compares 1X2, over/under 2.5, and GG/NG models, including the production `bluebook_ensemble`, with accuracy, Brier, log loss, confusion, calibration, and season/league/month breakdowns. |
| Provider adapters | DONE_LOCAL | `src/fp/data_sources/football_data_org.py`, `odds_api.py`, `api_football.py` | Key-gated live fetches with raw snapshot writes and structured safe provider errors. |
| Artifact persistence | DONE_LOCAL | `src/fp/storage/artifacts.py`, `data/`, `reports/` | Local commands write durable JSON evidence plus signal-board CSV export. |
| SQLite persistence | DONE_LOCAL | `src/fp/storage/sqlite_store.py`, `data/signal_xi.db` | Matches, predictions, reviews, and snapshot metadata tables. |

## Acceptance Evidence

```text
python -m pytest -q
124 passed

python -m ruff check .
All checks passed

python -m compileall -q src tests
passed

python -m fp.cli.main provider-readiness
run_status READY

python -m fp.cli.main live-sync
run_status READY, 380 football-data.org matches, 19 Odds API events

python -m fp.cli.main live-freshness
run_status READY, fixtures FRESH, odds FRESH

python -m fp.cli.main predict-live-odds --limit 20
run_status READY, predictions_created 19, errors 0

python -m fp.cli.main pre-bet-run --bankroll 1000 --limit 20 --require-live
run_status READY, live_status READY, live_freshness READY, live_predictions 19, board_predictions 19, value_candidates 3, total_stake 30.0

python -m fp.cli.main production-run --bankroll 1000 --limit 100 --date-from 2026-05-11 --date-to 2026-05-18
run_status READY, fixture_window next_7_days, live_sync READY, live_freshness READY, live_predictions populated, board_predictions populated

python -m fp.cli.main production-run --bankroll 1000 --limit 100 --place-paper --date-from 2026-05-11 --date-to 2026-05-18
run_status READY, next-7-days scope, paper placement duplicate-safe, paper_settlement reported

python -m fp.cli.main production-readiness
run_status READY after live sync, fresh odds/fixtures, configured provider keys, and configured `SIGNAL_XI_API_KEY`

python -m fp.cli.main production-backup
run_status READY, manifest_sha256 present, backup_path reports/backups/signal_xi_backup_<timestamp>.zip

python -m fp.cli.main production-backup-verify
run_status READY, verified_file_count populated, dry_restore READY, SQLite integrity check ok, artifact_path reports/backups/verify_latest.json

python -m fp.cli.main model-health
stored_prediction_count 24, edge_count 9, calibration_by_bucket populated, artifact_path reports/model_health/latest.json

python -m fp.cli.main data-quality
run_status WARN, production_scope_status PASS, scoped training/live/research sections written

python -m fp.cli.main sync-live-odds
run_status READY, event_count 19, rows_persisted 57

python -m fp.cli.main odds-history --limit 3
run_status READY, count 3

python -m fp.cli.main signal-digest
run_status READY, production_status READY, readiness_status READY, previous_7_days paper ROI included, markdown reports/signal_digest/latest.md

python -m fp.cli.main performance-report
run_status READY, markets 1X2/OU_2_5/BTTS, production model `bluebook_ensemble` reported beside best benchmark, historical walk-forward accuracy and probability metrics written to reports/performance/latest.json

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_production.ps1 -Bankroll 1000 -Limit 100 -TimeoutSeconds 300
run_status READY, fixture_window today through today+7, live_sync READY, live_freshness READY, production_run READY, readiness_after READY, backup READY, backup_verify READY, signal_digest READY, scheduler evidence reports/scheduler/latest.json

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register_production_task.ps1 -TaskName "Signal XI Production Run" -Bankroll 1000 -Limit 100 -Weekly -DaysOfWeek Monday -At 00:00 -TimeoutMinutes 45
registered_state Ready, schedule_mode weekly, Monday 00:00 local laptop/Romania time, MultipleInstances IgnoreNew, ExecutionTimeLimit PT45M, evidence reports/scheduler/task_registration_latest.json

Get-ScheduledTaskInfo -TaskName "Signal XI Production Run"
LastTaskResult 0 after real scheduled run, NextRunTime populated

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\production_doctor.ps1
run_status READY, all checks READY, artifact reports/ops_doctor/latest.json

GET /operator
HTTP 200 static read-only dashboard shell

GET /operator/state with x-signal-xi-key
HTTP 200 protected artifact state

docker compose build
passed

docker compose up -d --force-recreate
container healthy and serving GET /health on http://127.0.0.1:8000

GET /operations/production-readiness through Docker with x-signal-xi-key
run_status READY with configured API key and fresh live artifacts

POST /operations/backup through Docker with x-signal-xi-key
run_status READY
```

## Current CLI Surface

```text
python -m fp.cli.main health
python -m fp.cli.main matches-today
python -m fp.cli.main matches-upcoming
python -m fp.cli.main matches-stored
python -m fp.cli.main match sample-match-1
python -m fp.cli.main prediction sample-match-1
python -m fp.cli.main teams --search Arsenal
python -m fp.cli.main league-personality
python -m fp.cli.main predict-matchup --home Arsenal --away Brighton --odds-home 2.05 --odds-draw 3.55 --odds-away 3.80
python -m fp.cli.main prediction-history --limit 20
python -m fp.cli.main review-history --limit 20
python -m fp.cli.main signal-board --limit 20
python -m fp.cli.main staking-plan --bankroll 1000 --limit 20
python -m fp.cli.main paper-bets-place --bankroll 1000 --limit 20
python -m fp.cli.main paper-bets --limit 20
python -m fp.cli.main paper-bets-settle --limit 20
python -m fp.cli.main pre-bet-run --bankroll 1000 --limit 20
python -m fp.cli.main provider-readiness
python -m fp.cli.main live-sync
python -m fp.cli.main live-freshness
python -m fp.cli.main predict-live-odds --limit 20
python -m fp.cli.main pre-bet-run --bankroll 1000 --limit 20 --require-live
python -m fp.cli.main production-run --bankroll 1000 --limit 20
python -m fp.cli.main production-readiness
python -m fp.cli.main production-backup
python -m fp.cli.main data-quality
python -m fp.cli.main model-health
python -m fp.cli.main odds-history --limit 20
python -m fp.cli.main signal-digest
python -m fp.cli.main performance-report

powershell -ExecutionPolicy Bypass -File scripts\configure_operator_key.ps1
powershell -ExecutionPolicy Bypass -File scripts\verify_protected_api.ps1
python -m fp.cli.main model-health
python -m fp.cli.main predict-poisson --home Arsenal --away Brighton
python -m fp.cli.main ingest-sample
python -m fp.cli.main ingest-football-data --season-code 2425 --season-label 2024-2025 --league-code E0
python -m fp.cli.main ingest-football-data-batch --season-code 2425 --season-label 2024-2025 --league-codes E0,SP1,D1,I1,F1
python -m fp.cli.main init-db
python -m fp.cli.main train-baseline
python -m fp.cli.main backtest-baseline
python -m fp.cli.main benchmark-educational --market 1X2
python -m fp.cli.main benchmark-educational --market OU_2_5
python -m fp.cli.main benchmark-educational --market GG_NG
python -m fp.cli.main review sample-match-1
python -m fp.cli.main xg-statsbomb-events --match-id 3857256
```
