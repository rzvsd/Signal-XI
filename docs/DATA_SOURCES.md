# Data Sources

Signal XI uses a cheap-first, raw-snapshot-first data posture.

| Source | MVP Use | Runtime Status | Notes |
|---|---|---|---|
| football-data.co.uk | Historical results, odds, match stats | Implemented local CLI | Public CSV backfill via `ingest-football-data`; raw CSV, checksum metadata, canonical rows, and SQLite persistence. |
| OpenFootball / football.db | Team, league, fixture reference | Planned | Public-domain identity bootstrap candidate. |
| ClubElo | Team-strength reference ratings | Planned | Verify current terms before production use. |
| football-data.org | Current fixtures, schedules, standings | Key-gated live adapter + canonicalizer | Required for `pre-bet-run --require-live`; writes raw snapshots, canonicalizes matches, and blocks when `FOOTBALL_DATA_ORG_API_KEY` is missing. |
| The Odds API | Current bookmaker odds | Key-gated live adapter + odds normalizer + live prediction trigger | Required for `pre-bet-run --require-live`; writes raw snapshots, normalized best-price/clean-probability reports, and powers `predict-live-odds`. |
| API-Football | Optional lineups, injuries, broader live data | Key-gated optional adapter + canonicalizer | Optional production enrichment through `API_FOOTBALL_KEY`; fixture payloads are canonicalized into SQLite. |
| StatsBomb Open Data | Shot events and xG lab | Implemented local CLI | Keyless public event fetch by match ID; raw JSON, shot extraction, local xG report. |

## Source Of Truth Rules

- Keep raw downloaded files and API payloads immutable.
- Standardize provider data through canonical IDs before serving it to models or the API.
- Do not use post-match facts as pre-match features.
- Missing fields must remain missing; do not invent set-piece, lineup, odds, or injury data.
- Live odds can be used for market comparison and value detection, but they must not be treated as the same thing as team-strength or match-quality features.
- `pre-bet-run --require-live` must pass the freshness gate before predictions or stakes are trusted.
