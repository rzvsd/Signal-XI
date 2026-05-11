# Local Signal XI Workflow

The current bot runs offline using built-in sample data. It writes artifacts so every run leaves evidence.

Production predictions use the bluebook ensemble contract: Poisson, Dixon-Coles,
Elo, ML, league personality, style matchup, xG, and set-piece channels are all
evaluated. Channels with enough pre-match data contribute to the blend; channels
without reliable data are shown as unavailable with the reason instead of being
silently ignored.

## Commands

```text
python -m fp.cli.main ingest-sample
python -m fp.cli.main ingest-football-data --season-code 2425 --season-label 2024-2025 --league-code E0
python -m fp.cli.main ingest-football-data-batch --season-code 2425 --season-label 2024-2025 --league-codes E0,SP1,D1,I1,F1
python -m fp.cli.main init-db
python -m fp.cli.main matches-stored
python -m fp.cli.main teams --search Arsenal
python -m fp.cli.main league-personality
python -m fp.cli.main train-baseline
python -m fp.cli.main prediction sample-match-1
python -m fp.cli.main predict-matchup --home Arsenal --away Brighton --odds-home 2.05 --odds-draw 3.55 --odds-away 3.80
python -m fp.cli.main prediction-history --limit 20
python -m fp.cli.main review-history --limit 20
python -m fp.cli.main signal-board --limit 20
python -m fp.cli.main staking-plan --bankroll 1000 --limit 20
python -m fp.cli.main paper-bets-place --bankroll 1000 --limit 20
python -m fp.cli.main paper-bets --limit 20
python -m fp.cli.main paper-bets-settle --limit 20
python -m fp.cli.main pre-bet-run --bankroll 1000 --limit 20
python -m fp.cli.main pre-bet-run --bankroll 1000 --limit 20 --place-paper
python -m fp.cli.main provider-readiness
python -m fp.cli.main live-sync
python -m fp.cli.main live-freshness
python -m fp.cli.main predict-live-odds --limit 20
python -m fp.cli.main odds-history --limit 20
python -m fp.cli.main pre-bet-run --bankroll 1000 --limit 20 --require-live
python -m fp.cli.main production-run --bankroll 1000 --limit 100 --date-from 2026-05-11 --date-to 2026-05-18
python -m fp.cli.main production-readiness
python -m fp.cli.main production-backup
python -m fp.cli.main production-backup-verify
python -m fp.cli.main data-quality
python -m fp.cli.main model-health
python -m fp.cli.main signal-digest
python -m fp.cli.main backtest-baseline
python -m fp.cli.main benchmark-educational --market 1X2
python -m fp.cli.main benchmark-educational --market OU_2_5
python -m fp.cli.main benchmark-educational --market GG_NG
python -m fp.cli.main performance-report
python -m fp.cli.main review sample-match-1
python -m fp.cli.main xg-statsbomb-events --match-id <statsbomb-match-id>
```

For any public or shared API deployment, set `SIGNAL_XI_API_KEY` and send it as the `x-signal-xi-key` header on mutating requests. In `APP_ENV=production`, mutating HTTP routes fail closed until that variable is configured. Without that variable, local write routes remain open only when the app is not running in production mode.

## Operator Scripts

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_local.ps1
powershell -ExecutionPolicy Bypass -File scripts\configure_operator_key.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_production.ps1 -Bankroll 1000 -Limit 100
powershell -ExecutionPolicy Bypass -File scripts\start_api.ps1 -Port 8000
powershell -ExecutionPolicy Bypass -File scripts\register_production_task.ps1 -Weekly -DaysOfWeek Monday -At 00:00 -Bankroll 1000 -Limit 100
powershell -ExecutionPolicy Bypass -File scripts\verify_protected_api.ps1
powershell -ExecutionPolicy Bypass -File scripts\production_doctor.ps1
```

`configure_operator_key.ps1` creates or updates `SIGNAL_XI_API_KEY` in `.env` without printing the secret. After changing the key, recreate Docker with `docker compose up -d --force-recreate`.

`verify_protected_api.ps1` reads the local key from `.env`, checks `/health`, calls protected readiness, and proves a protected backup write can run with `x-signal-xi-key`.

`production_doctor.ps1` is the one-command local operator check. It checks API health, protected operator state, production readiness, latest production run, latest scheduler run, Windows Scheduled Task state/result, scheduler registration evidence, and backup dry-restore verification. It writes `reports/ops_doctor/latest.json`.

`register_production_task.ps1` creates or updates a Windows Scheduled Task. The laptop-only default is weekly Monday 00:00 local laptop time, which is Romania time when Windows is set to Romania. It writes registration evidence to `reports/scheduler/task_registration_latest.json`.

The scheduled task is configured with `MultipleInstances=IgnoreNew`, so Windows will not stack overlapping runs. `run_production.ps1` also keeps its own lock file and writes scheduler evidence to `reports/scheduler/latest.json`; stale locks are recovered, active overlaps are recorded as `SKIPPED_OVERLAP`, and each command writes stdout/stderr logs under `reports/scheduler/`. Every scheduled run computes a fixture window from today through today + 7 days, then writes a signal digest with previous-7-days paper ROI.

Open `http://127.0.0.1:8000/operator` for the local read-only operator dashboard. In production mode, the dashboard shell is public but exposes no live state until the operator enters the `x-signal-xi-key` value in the browser; the protected state endpoint is `/operator/state`.

## Container Runtime

```powershell
docker compose up --build
```

The compose file mounts local `data/` and `reports/` so raw snapshots, predictions, and production reports persist outside the container. Keep `.env` local; it is ignored by Docker build context but passed at runtime by Compose. The image runs the API as a non-root user and includes a Docker healthcheck against `/health`.

Compose binds `127.0.0.1:8000:8000`, so the API is laptop-local by default. In `APP_ENV=production`, `/health` is public, while all other HTTP routes require `x-signal-xi-key`.

## Artifacts

```text
data/raw/sample/matches.json
data/raw/football_data_co_uk/2425/E0.csv
data/raw/football_data_co_uk/2425/E0.metadata.json
data/standardized/sample_training_rows.json
data/standardized/football_data_co_uk/2425/E0.matches.json
data/predictions/sample-match-1.json
data/reviews/sample-match-1.json
data/models/baseline_training_latest.json
data/signal_xi.db
reports/backtests/baseline_latest.json
reports/educational_benchmarks/latest.json
reports/performance/latest.json
reports/signal_board/latest.json
reports/signal_board/latest.csv
reports/staking/latest.json
reports/paper_bets/placed_latest.json
reports/paper_bets/settled_latest.json
reports/pre_bet/latest.json
reports/production_run/latest.json
reports/production_readiness/latest.json
reports/backups/latest.json
reports/backups/latest_manifest.json
reports/backups/verify_latest.json
reports/backups/signal_xi_backup_<timestamp>.zip
reports/scheduler/latest.json
reports/scheduler/task_registration_latest.json
reports/scheduler/signal_xi_task_<timestamp>.log
reports/ops_doctor/latest.json
reports/signal_digest/latest.json
reports/signal_digest/latest.md
reports/live_sync/latest.json
reports/live_freshness/latest.json
reports/live_odds/latest.json
reports/live_predictions/latest.json
SQLite table: odds_snapshots
reports/data_quality/latest.json
reports/model_health/latest.json
reports/xg/statsbomb_events_<match-id>.json
```

`pre-bet-run` without `--require-live` is local/paper mode. `pre-bet-run --require-live` is the production gate and must block unless the current fixture and odds providers are configured and fresh. When live odds are available, the production gate first checks `reports/live_freshness/latest.json`, regenerates predictions from `reports/live_odds/latest.json`, then records the live prediction summary inside `reports/pre_bet/latest.json`.

`data-quality` reports three scopes: `training_quality`, `live_pre_bet_quality`, and `research_optional_quality`. `production_scope_status` follows the live pre-bet scope, so old historical missing odds or optional stats stay visible without pretending the current live betting board is blocked.

`production-run --place-paper` is still paper-only. In live mode, paper placement is scoped to the current live odds event IDs, so older stored predictions cannot leak into the paper ledger.

Repeated paper-placement runs are duplicate-safe. If the same live signal is already open in the paper ledger, the run records it as `paper_bet_already_open` and reports it under `skipped_count` instead of placing another open paper bet.

Every `production-run` also attempts to settle open paper bets before and after the live pre-bet cycle. Settlement only closes a paper bet when the matching stored fixture has a final score; otherwise it remains open and is counted as `still_open`.

`production-readiness` is the pre-flight check before trusting the HTTP API. It reports provider readiness, live freshness, data quality, the latest production-run artifact, and whether production write routes are protected by `SIGNAL_XI_API_KEY`.

`production-backup` creates a timestamped zip under `reports/backups/` containing local data and report artifacts. It intentionally excludes `.env` and previous backup archives, so secrets stay outside the recovery artifact. Each backup includes `backup_manifest.json`, file sizes, and SHA-256 checksums; `production-backup-verify` rejects unsafe archive paths, rejects unmanifested zip members, dry-restores the archive into a temp folder, runs SQLite `PRAGMA integrity_check` on restored `.db` files, and writes `reports/backups/verify_latest.json`.

`signal-digest` creates a local Markdown/JSON operator digest from the latest production run, readiness report, signal board, staking plan, and paper ledger. It is the current local delivery surface for the bot: what happened, what the board says, what the stake plan says, what remains open in paper trading, and previous-7-days paper ROI.

Automated tests use isolated runtime paths under `.pytest_cache/signal_xi_runtime`. That keeps test databases and test reports away from the operator `data/` and `reports/` folders used by live production runs.

The SQLite database stores:

```text
matches
predictions
reviews
raw_snapshots
paper_bets
```

## Provider Safety

Live provider adapters require API keys. They write raw JSON snapshots under `data/raw/<provider>/`, normalize fixture/odds payloads into reports, and block production mode when required keys are missing.

Provider failures are normalized before they reach API, CLI, or scheduler logs. Timeout, network, auth, rate-limit, HTTP status, JSON decode, and normalization failures return structured provider/category/status/retryability fields, and provider URLs redact query secrets such as `apiKey`.

Default freshness windows are `MAX_LIVE_ODDS_AGE_MINUTES=30` and `MAX_LIVE_FIXTURE_AGE_MINUTES=720`. Production mode treats stale artifacts as blocked data, not as a weak signal.

`football-data.co.uk` historical CSV ingestion is the exception: it uses public historical CSV URLs and does not need an API key. It still writes the raw CSV first, then metadata with checksum and row count, then canonical match rows.

StatsBomb Open Data ingestion is also keyless for public event files. Signal XI stores the raw event JSON, extracts shots, and produces local xG predictions while preserving StatsBomb attribution requirements in docs.

No adapter should silently scrape, fake live data, or bypass raw snapshot storage.

Odds sync stores both `reports/live_odds/latest.json` and durable `odds_snapshots` rows in SQLite. The history keeps provider, market, event, selection, decimal odds, clean probability, overround, bookmaker count, best bookmaker, raw snapshot path, and observed timestamp.
