# TBD

## Provider / Data Decisions

- Re-check provider terms, pricing, rate limits, and commercial-use rules before paid integrations.
- Choose real fixture provider: `football-data.org`, API-Football, Sportmonks, or another licensed source.
- Choose real odds provider and bookmaker allowlist.
- Decide whether ClubElo can be used commercially or only as a QA reference.
- Decide whether StatsBomb Open Data stays research-only or whether a paid event-data provider is needed.

## Production Hardening

- Choose runtime Python version. Local verification used Python 3.13; Blue Book recommended 3.11/3.12.
- Decide SQLite-first versus Postgres-first for persisted predictions.
- Decide the final managed secret store for `SIGNAL_XI_API_KEY` before public deployment.

## Model Future Work

- Replace lightweight Dixon-Coles correction with full fitted Dixon-Coles if backtests justify it.
- Promote a production ML model only after out-of-sample comparison and calibration.
- Add xG/event-data lab once licensed/research data is intentionally downloaded.
