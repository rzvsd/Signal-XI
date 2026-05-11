# API Contracts

Initial endpoints:

Endpoints support operator protection. Set `SIGNAL_XI_API_KEY` and send the same value as `x-signal-xi-key`. In `APP_ENV=production`, `/health` remains public, every other route requires the operator key, and protected routes return `503` until `SIGNAL_XI_API_KEY` is configured.

```text
GET /health
GET /live/provider-readiness
GET /live/freshness
POST /live/sync
POST /live/fixtures/football-data-org
POST /live/odds
GET /live/odds-history?limit=20
POST /live/predictions?limit=20
POST /live/fixtures/api-football
GET /matches/upcoming
GET /matches/teams?search=Arsenal
GET /matches/league-personality
GET /predictions/{match_id}
GET /predictions/matchup?home=Arsenal&away=Brighton&odds_home=2.05&odds_draw=3.55&odds_away=3.80
GET /predictions/history?limit=20
GET /predictions/signal-board?limit=20
GET /predictions/staking-plan?bankroll=1000&limit=20
GET /model-health
GET /reviews/{match_id}
GET /reviews/history?limit=20
GET /audits/data-quality
GET /paper-bets?limit=20
POST /paper-bets/place-from-plan?bankroll=1000&limit=20
POST /paper-bets/settle?limit=20
GET /operations/production-readiness
POST /operations/backup
GET /operations/signal-digest
POST /operations/pre-bet-run?bankroll=1000&limit=20&place_paper=false&require_live=false
POST /operations/pre-bet-run?bankroll=1000&limit=20&place_paper=false&require_live=true
POST /operations/production-run?bankroll=1000&limit=20&place_paper=false&sync_first=true
POST /ingestion/football-data?season_code=2425&season_label=2024-2025&league_code=E0
POST /ingestion/football-data-batch?season_code=2425&season_label=2024-2025&league_codes=E0,SP1,D1,I1,F1
POST /ingestion/statsbomb-xg/{match_id}
```
