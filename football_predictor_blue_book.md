# Blue Book: Cheap Smart Football Predictor

**Version:** 0.1  
**Prepared for:** Codex implementation  
**Product mode:** pre-match football prediction, advisory only  
**Primary goal:** build a cheap, reliable probability engine before spending money on premium feeds  
**First markets:** `1X2`, `Over/Under 2.5`, `BTTS`  
**Non-goals for MVP:** in-play trading, automated betting, paid xG/event feeds, video tracking, player props

---

## 0. How Codex should use this Blue Book

Codex should treat this document as the build map. Implement **one milestone at a time**, write tests before or alongside implementation, and do not jump to advanced models before the baselines are proven.

Every milestone must end with:

```text
1. Code implemented
2. Tests added
3. Tests passing locally
4. Data assumptions documented
5. Any TODO/TBD items added to /docs/TBD.md
6. No future-data leakage introduced
```

The app should feel like a small football intelligence desk, not a gambling chaos goblin wearing a spreadsheet cape 🧠⚽.

Everything should be written down , documented so that we are infomred of the status. New files created for each phase , each milestone etc

---

## 1. Product shape in plain English

The app predicts football matches **before kickoff**.

For each match, it should show:

```text
Home win probability
Draw probability
Away win probability
Over 2.5 goals probability
Under 2.5 goals probability
Both teams to score probability
Expected goals for each team
Most likely scorelines
Confidence level
Value signal versus market odds, when odds are available
No-signal reason, when the professional answer is to wait
Explanation factors in plain English
Style matchup notes, when useful
Set-piece warning notes, when useful
```

The final prediction does **not** come from one magic AI model. It comes from several small engines that cross-check each other.

The app should be comfortable saying:

```text
No strong signal today.
Market is efficient.
Edge is too small.
Data is incomplete.
Models disagree too much.
```

That is a product feature, not a failure.

Important rule:

> For value detection, compare **our calibrated model probability** against **clean market probability**. Do not let the same live market odds both feed the forecast and become the comparison target, or the edge calculation becomes a mirror looking at itself.

---

## 2. Cheap-first data strategy

### 2.1 MVP data sources

| Source | MVP use | Cost posture | Implementation note |
|---|---|---:|---|
| `football-data.co.uk` | historical results, historical odds, match stats | free | First historical backfill source. Store raw CSV snapshots. |
| OpenFootball / football.db | public-domain team, league, fixture reference | free | Useful for identity bootstrap and fixture metadata. |
| ClubElo | team-strength ratings | free-ish / verify terms | Use as external Elo reference and sanity check. Can also build internal Elo. |
| `football-data.org` | current fixtures, schedules, standings | free / cheap | Use free tier first. Upgrade only if lineups or live scores matter. |
| The Odds API | current bookmaker odds | free tiny tier / cheap paid | Use sparse snapshots, not constant polling. |
| API-Football | optional lineups, injuries, broader live data | free / cheap paid | Add only after core model works. |

### 2.2 Cheap API rule

Do not poll like a panicked squirrel.

For pre-match MVP, odds snapshots should be scheduled like this:

```text
T-72h
T-24h
T-6h
T-1h
T-30m
```

This gives useful market movement without burning API credits.

### 2.3 Source of truth rule

Use source layers:

```text
raw/immutable
  exact downloaded files and API payloads

standardized
  normalized vendor data using canonical IDs

serving/features
  clean tables for model training, inference, and UI
```

Never delete raw snapshots. Raw data is the black box recorder.

---

## 3. OSS and library policy

### 3.1 Reuse rules

Use open-source projects as references, not as uncontrolled copy-paste fuel.

```text
Allowed:
  - read methodology
  - copy MIT/Apache code only with attribution and license compliance
  - reimplement ideas in our own clean architecture
  - use libraries with compatible licenses

Not allowed:
  - copy no-license code
  - depend on scraping-heavy flows as production backbone
  - use research/open data as commercial data without verifying terms
  - use post-match stats as pre-match features
```

### 3.2 OSS reference repositories

Clone these into `research/oss/` for study only.

```bash
mkdir -p research/oss
cd research/oss

git clone https://github.com/ML-KULeuven/soccer_xg.git
git clone https://github.com/msoczi/football_predictions.git
git clone https://github.com/Amar0302/FootballMatchPredictionPoisson.git
git clone https://github.com/kochlisGit/ProphitBet-Soccer-Bets-Predictor.git
```


### 3.3 OSS usage map

| Repo / package | Use | Implementation decision |
|---|---|---|
| `ML-KULeuven/soccer_xg` | xG methodology | Optional Phase 13 lab only. Needs event data. |
| `msoczi/football_predictions` | feature-engineering reference | Study rolling features and XGBoost-style probability flow. Reimplement cleanly. |
| `Amar0302/FootballMatchPredictionPoisson` | simple Poisson baseline | Use as conceptual reference. Implement our own baseline. |
| `kochlisGit/ProphitBet` | workflow reference | Study product flow. Do not reuse scraping pipeline. |
| `penaltyblog` | Poisson/Dixon-Coles models | Use as a library adapter in Phase 9 or compare against our implementation. |
| `soccerdata` | research data helper | Use for experiments only, not production runtime. |

---

## 4. Recommended repository structure

```text
football-predictor/
  README.md
  pyproject.toml
  Makefile
  .env.example
  docker-compose.yml

  docs/
    BLUE_BOOK.md
    TBD.md
    DATA_SOURCES.md
    LICENSE_AUDIT.md
    MODEL_CARDS.md
    API_CONTRACTS.md

  research/
    oss/
    notebooks/

  data/
    raw/
    standardized/
    snapshots/
    sample/

  src/
    fp/
      __init__.py
      config.py

      data_sources/
        football_data_co_uk.py
        openfootball.py
        clubelo.py
        football_data_org.py
        odds_api.py
        api_football.py

      canonical/
        ids.py
        schemas.py
        mappings.py
        validators.py

      storage/
        database.py
        migrations/
        repositories.py

      features/
        rolling.py
        form.py
        rest_days.py
        team_style.py
        matchup.py
        set_pieces.py
        feature_store.py
        leakage.py

      league/
        personality.py
        profiles.py

      explain/
        engine.py
        factors.py

      models/
        base.py
        poisson.py
        dixon_coles.py
        elo.py
        market.py
        ml_outcome.py
        calibration.py
        ensemble.py

      backtest/
        splitter.py
        simulator.py
        metrics.py
        reports.py

      risk/
        uncertainty.py
        value.py
        staking.py

      review/
        post_match.py
        labels.py

      api/
        main.py
        routes_matches.py
        routes_predictions.py
        routes_health.py
        routes_reviews.py

      cli/
        main.py

  tests/
    unit/
    integration/
    data_quality/
    model/
    backtest/
```

---

## 5. Core contracts

### 5.1 First supported competitions

Start with 5 to 10 leagues maximum.

Suggested MVP:

```text
England Premier League
England Championship
Spain La Liga
Germany Bundesliga
Italy Serie A
France Ligue 1
```

TBD:

```text
Final league list
Country codes
Provider league IDs
Whether lower leagues are included in MVP
```

### 5.2 First supported markets

```text
1X2:
  HOME
  DRAW
  AWAY

TOTAL_GOALS_2_5:
  OVER_2_5
  UNDER_2_5

BTTS:
  YES
  NO
```

### 5.3 First-class recommendation states

The product must treat `NO_SIGNAL` as a normal, respected output.

Allowed recommendation states:

```text
NO_ODDS
NO_SIGNAL
WATCH
VALUE_CANDIDATE
HIGH_VALUE_CANDIDATE
BLOCKED_DATA_STALE
BLOCKED_MODEL_DRIFT
BLOCKED_MARKET_TOO_EFFICIENT
BLOCKED_DATA_INCOMPLETE
```

Rules:

```text
Do not force daily picks.
Do not show VALUE_CANDIDATE when the model is uncalibrated.
Do not show VALUE_CANDIDATE when edge is smaller than the uncertainty buffer.
Do not hide no-signal days; show the reason clearly.
```

### 5.4 Team style matchup contract

The app should not only ask whether Team A is better than Team B.

It should ask:

```text
How does Team A's style interact with Team B's style?
```

Minimum style dimensions:

```text
attack_volume
defensive_stability
home_attacking_directness
away_defensive_weakness
high_scoring_tendency
low_block_tendency
comeback_resilience
favorite_pressure_handling
underdog_spoiler_tendency
set_piece_strength
set_piece_weakness
```

The first version can infer style from cheap historical aggregates. Later versions can use xG, event data, possession, pressing, and shot-location data if licensed.

### 5.5 Set-piece contract

Set pieces must be tracked separately from open-play strength when the data supports it.

Important set-piece fields:

```text
corners_won
corners_conceded
free_kicks_for
free_kicks_against
headed_goals_for
headed_goals_against
set_piece_goals_for
set_piece_goals_against
penalties_for
penalties_against
corner_defense_weakness
set_piece_xg_for later only
set_piece_xg_against later only
```

Fallback rule:

```text
If the cheap data source does not provide reliable set-piece fields, mark them as unavailable instead of inventing them.
```

### 5.6 Explanation contract

Every visible prediction must be explainable in plain English.

Example:

```text
+ Team A has stronger Elo
+ Team A creates more chances at home
+ Team B concedes often away
- Market moved against this signal
- Lineups are not confirmed
```

Rules:

```text
Explanations must use only pre-match information.
Explanations must not overclaim causality.
Explanations must include negative/caution factors when they exist.
No-signal explanations are as important as value-signal explanations.
```

### 5.7 Post-match learning contract

After every finished match with a stored prediction, the app should review the prediction.

Review labels:

```text
GOOD_PREDICTION_GOOD_OUTCOME
GOOD_PREDICTION_BAD_OUTCOME
BAD_PREDICTION_LUCKY_OUTCOME
BAD_PREDICTION_BAD_OUTCOME
NOISY_MATCH_IGNORE_FOR_MODEL_LEARNING
```

Review questions:

```text
Were we right?
Were we lucky?
Were we wrong for a good reason?
Were we wrong because the model missed something?
Did the market move against us?
Did a red card, penalty, or injury distort the match?
```

### 5.8 League personality contract

Every supported league must have its own statistical personality profile.

This exists because leagues do not behave the same:

```text
Some leagues have more goals.
Some leagues draw more.
Some leagues have stronger home advantage.
Some leagues punish favorites more often.
Some leagues are noisier and need bigger uncertainty buffers.
```

Minimum league profile:

```text
competition_id
season_id
avg_home_goals
avg_away_goals
home_win_rate
draw_rate
away_win_rate
over_2_5_rate
btts_rate
favorite_win_rate
upset_rate
home_advantage_factor
goal_volatility
calibration_gap
market_efficiency_score
sample_size
profile_version
as_of_date
```

Use this layer in:

```text
Poisson league averages
Dixon-Coles draw and low-score behavior
Elo home-advantage tuning
ML league features
uncertainty and risk buffers
model health by league
```

Acceptance rule:

```text
No model should treat all leagues as the same football environment once enough league history exists.
```

### 5.9 Canonical match schema

Minimum table:

```sql
create table matches (
  canonical_match_id text primary key,
  competition_id text not null,
  season_id text not null,
  kickoff_utc timestamptz not null,
  home_team_id text not null,
  away_team_id text not null,
  home_goals int,
  away_goals int,
  status text not null,
  source_system text not null,
  source_match_id text not null,
  raw_snapshot_path text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
```

### 5.10 Canonical team schema

```sql
create table teams (
  canonical_team_id text primary key,
  display_name text not null,
  country_code text,
  created_at timestamptz not null default now()
);

create table team_aliases (
  source_system text not null,
  source_team_id text not null,
  source_team_name text not null,
  canonical_team_id text not null references teams(canonical_team_id),
  confidence numeric(5,4) not null,
  primary key (source_system, source_team_id)
);
```

### 5.11 Odds schema

```sql
create table odds_snapshots (
  odds_snapshot_id text primary key,
  canonical_match_id text not null references matches(canonical_match_id),
  provider text not null,
  bookmaker text not null,
  market_type text not null,
  selection_key text not null,
  line numeric(8,3),
  decimal_odds numeric(8,4) not null,
  snapshot_ts timestamptz not null,
  raw_snapshot_path text,
  unique (provider, bookmaker, canonical_match_id, market_type, selection_key, line, snapshot_ts)
);
```

### 5.12 Prediction schema

```sql
create table model_predictions (
  prediction_id text primary key,
  canonical_match_id text not null references matches(canonical_match_id),
  model_name text not null,
  model_version text not null,
  market_type text not null,
  selection_key text not null,
  forecast_ts timestamptz not null,
  p_model numeric(8,6) not null,
  p_market numeric(8,6),
  p_conservative numeric(8,6),
  edge numeric(8,6),
  confidence_label text,
  recommendation_flag text,
  explanation_json jsonb not null default '{}'::jsonb,
  unique (canonical_match_id, model_name, model_version, market_type, selection_key, forecast_ts)
);
```

---

## 6. Prediction engine: where the prediction comes from

### 6.1 Score model path

The score model predicts expected goals for each team.

```text
home_expected_goals = league_home_goal_avg
                    * home_attack_strength
                    * away_defense_weakness
                    * home_advantage_adjustment
                    * recency_adjustment

away_expected_goals = league_away_goal_avg
                    * away_attack_strength
                    * home_defense_weakness
                    * recency_adjustment
```

Then it builds a score matrix:

```text
P(0-0), P(1-0), P(1-1), P(2-1), ... P(7-7)
```

Then it sums scorelines:

```text
P(home win) = sum P(home_goals > away_goals)
P(draw)     = sum P(home_goals = away_goals)
P(away win) = sum P(home_goals < away_goals)
P(over 2.5) = sum P(home_goals + away_goals > 2.5)
P(BTTS yes) = sum P(home_goals > 0 and away_goals > 0)
```

### 6.2 Elo path

Elo gives each team a strength rating.

```text
elo_expected_home = 1 / (1 + 10 ^ (-(home_elo + home_advantage - away_elo) / 400))
```

Elo becomes:

```text
- direct win-probability baseline
- feature for Poisson expected goals
- feature for ML model
- sanity check against recent form noise
```

### 6.3 Market path

Market probability is created from bookmaker odds.

```text
raw_implied_probability = 1 / decimal_odds
clean_probability = raw_implied_probability / sum(raw_implied_probabilities_for_market)
```

For 1X2:

```text
p_home_raw = 1 / home_odds
p_draw_raw = 1 / draw_odds
p_away_raw = 1 / away_odds
margin = p_home_raw + p_draw_raw + p_away_raw
p_home_clean = p_home_raw / margin
p_draw_clean = p_draw_raw / margin
p_away_clean = p_away_raw / margin
```

TBD:

```text
Add Shin margin removal method.
Add power method / odds-ratio method comparison.
Decide which method becomes default after backtesting.
```

### 6.4 ML path

The ML model consumes pre-match features only.

Allowed examples:

```text
rolling goals for last 5 / 10
rolling goals against last 5 / 10
home/away split strength
rest days
Elo difference
league position before match
opening odds drift, if timestamp-safe
previous-match shots and corners, if available historically
league personality features known before kickoff
team style matchup features known before kickoff
set-piece features known before kickoff
```

Forbidden examples:

```text
shots from the target match
corners from the target match
possession from the target match
cards from the target match
closing odds if decision timestamp is earlier than close
lineups if lineups were not available at forecast time
```

### 6.5 League personality path

The league personality layer describes the football environment around a match.

It answers:

```text
Is this league high scoring or low scoring?
Does this league draw often?
How strong is home advantage here?
How often do favorites actually win?
How volatile are results in this league?
How well calibrated are our models in this league?
```

The layer is built only from historical matches before the forecast timestamp.

Example:

```text
Premier League:
  avg_goals: high
  home_advantage: medium
  favorite_win_rate: high
  market_efficiency: high

Serie A:
  avg_goals: lower
  draw_rate: higher
  home_advantage: medium
  market_efficiency: high

Championship:
  volatility: higher
  upset_rate: higher
  uncertainty_buffer: larger
```

This profile feeds the models:

```text
Poisson uses league-specific goal averages.
Dixon-Coles uses league-specific draw/low-score behavior.
Elo can use league-specific home advantage.
ML gets league profile features.
Risk layer increases caution in volatile or poorly calibrated leagues.
```

### 6.6 Team style matchup path

The style matchup layer compares how the teams play against each other.

It asks:

```text
Does Team A's strength attack Team B's weakness?
Does Team B usually survive against this type of opponent?
Is the favorite's style fragile against low blocks or counters?
Is the underdog dangerous in the exact situations Team A concedes?
```

Cheap-first examples:

```text
Team A home attack volume vs Team B away goals conceded
Team A high-scoring tendency vs Team B low-block/draw tendency
Team A corner volume vs Team B corner defense weakness
Team B away counter/upset tendency vs Team A favorite vulnerability
```

The first version can be built from historical aggregates. Later versions can use richer event data if licensed.

### 6.7 Set-piece path

Set pieces are tracked separately because some teams are average in open play but dangerous from corners, free kicks, headers, or penalties.

Use when available before kickoff:

```text
corners won
corners conceded
free kicks for and against
headed goals for and against
set-piece goals for and against
penalty frequency
defensive weakness on corners
```

Fallback:

```text
If the provider does not give reliable set-piece data, the app must show set-piece data as unavailable and avoid pretending it knows.
```

### 6.8 Explanation path

The explanation engine turns model facts into product language.

It should produce:

```text
positive factors
negative factors
caution factors
no-signal reasons
missing-data reasons
```

It must explain both signals and non-signals:

```text
+ Team A has stronger Elo
+ Team A creates more chances at home
+ Team B concedes often away
- Market moved against this signal
- Edge too small after uncertainty
- Lineups are not confirmed
```

### 6.9 Ensemble path

The first proper ensemble should be conservative.

```text
p_raw_model = weighted_blend(
  poisson_probability,
  dixon_coles_probability,
  elo_probability,
  ml_probability
)

p_calibrated = calibrate(p_raw_model)

uncertainty_buffer = f(
  model_disagreement,
  data_staleness,
  missing_lineups,
  league_personality_risk,
  league_calibration_error,
  market_volatility
)

p_conservative = p_calibrated - uncertainty_buffer

edge = p_conservative - p_market_clean
```

Default decision logic:

```text
if no odds:
  show prediction only

if edge < min_edge_threshold:
  recommendation = WATCH

if edge >= min_edge_threshold and confidence is high enough:
  recommendation = VALUE_SIGNAL

if data is stale or model disagreement is high:
  recommendation = NO_SIGNAL
```

---

# Phase 1: Project foundation and implementation guardrails

## Goal

Create the repo, local dev environment, tests, docs, CI, and license audit folder so Codex has rails before it starts building model machinery.

## Why this phase exists

Bad foundations create haunted pipelines. We want reproducible code, deterministic tests, and a visible TODO list from day one.

## Added in this phase

```text
Python package scaffold
Configuration system
Test runner
Linting
Local database option
Docs folder
OSS research folder
License audit file
TBD tracking file
```

---

## Milestone 1.1: Repository scaffold

### Tasks

- Create Python package under `src/fp/`.
- Create `pyproject.toml`.
- Add dependencies:
  - `pandas`
  - `numpy`
  - `scipy`
  - `scikit-learn`
  - `pydantic`
  - `sqlalchemy`
  - `alembic`
  - `httpx`
  - `fastapi`
  - `uvicorn`
  - `pytest`
  - `ruff`
  - `mypy`, optional for strict typing later
- Add `Makefile` commands:

```makefile
make test
make lint
make typecheck
make ingest-sample
make train-baseline
make backtest-baseline
make serve-api
```

### Tests / confirmation

- `pytest` runs with one smoke test.
- `ruff check .` runs.
- `python -m fp.cli.main --help` works.

### Acceptance criteria

```text
A fresh developer can clone the repo, install dependencies, and run tests in under 10 minutes.
```

### TBD

- Choose package manager: `uv`, Poetry, or plain pip.
- Confirm Python version. Recommended: Python 3.11 or 3.12.

---

## Milestone 1.2: Configuration and secrets

### Tasks

- Create `src/fp/config.py`.
- Load config from environment variables.
- Add `.env.example`.
- Support these keys:

```text
DATABASE_URL
DATA_DIR
FOOTBALL_DATA_ORG_API_KEY
THE_ODDS_API_KEY
API_FOOTBALL_KEY
APP_ENV
LOG_LEVEL
```

### Tests / confirmation

- Unit test default config loads without secrets.
- Unit test API keys are optional for offline workflows.
- Unit test missing required database config fails only when database mode is enabled.

### Acceptance criteria

```text
Offline historical backtesting does not require paid API keys.
```

### TBD

- Decide whether local MVP uses SQLite first or Postgres from day one.

---

## Milestone 1.3: OSS research download and license audit

### Tasks

- Create `research/oss/`.
- Clone approved reference repos.
- Create `docs/LICENSE_AUDIT.md`.
- Add rows for each repo:

```text
repo_name
url
license_seen
reuse_status
allowed_use
notes
review_date
```

- Add strict policy:

```text
No-license repos are inspiration only.
MIT/Apache repos require attribution if code is reused.
Scrapers are not production data sources.
```

### Tests / confirmation

- `docs/LICENSE_AUDIT.md` exists.
- `research/oss/README.md` explains research-only policy.
- No code from `research/oss` is imported by `src/fp`.

### Acceptance criteria

```text
Codex can inspect OSS references without accidentally turning them into production dependencies.
```

### TBD

- Confirm current license on each repo before any code reuse.
- Decide if we vendor any small MIT snippets or fully reimplement.

---

## Milestone 1.4: CI and milestone gate

### Tasks

- Add GitHub Actions workflow:

```text
pytest
ruff
basic import smoke test
```

- Add `docs/TBD.md`.
- Add `docs/MILESTONE_STATUS.md`.

### Tests / confirmation

- CI passes on first clean commit.
- Failing test breaks CI.

### Acceptance criteria

```text
Every future milestone has a mechanical green/red check.
```

### TBD

- Add model-performance gates later, after Phase 7.

---

# Phase 2: Historical data ingestion

## Goal

Build the app’s memory: historical matches, results, odds, teams, competitions, and raw snapshots.

## Why this phase exists

Prediction without clean historical data is astrology with better fonts. The model needs a durable memory before it can learn.

## Added in this phase

```text
football-data.co.uk downloader
OpenFootball loader
ClubElo loader
raw snapshot storage
standardized CSV parser
sample data fixtures for tests
```

---

## Milestone 2.1: `football-data.co.uk` historical downloader

### Data

Use `football-data.co.uk` for:

```text
historical match results
full-time goals
half-time goals where available
1X2 odds where available
Over/Under odds where available
Asian handicap odds where available, later only
match stats where available
```

### Tasks

- Implement `src/fp/data_sources/football_data_co_uk.py`.
- Support season and league configuration.
- Download CSV files into:

```text
data/raw/football_data_co_uk/{season}/{league_code}.csv
```

- Save metadata:

```text
source_url
fetched_at
checksum_sha256
row_count
file_size_bytes
```

- Add parser that standardizes known columns:

```text
Date
HomeTeam
AwayTeam
FTHG
FTAG
FTR
HTHG
HTAG
HTR
B365H / B365D / B365A
AvgH / AvgD / AvgA
MaxH / MaxD / MaxA
B365>2.5 / B365<2.5
Avg>2.5 / Avg<2.5
```

### Tests / confirmation

- Unit test parser with a tiny sample CSV.
- Integration test downloads one small known league/season or uses committed sample file if CI is offline.
- Check every parsed match has home team, away team, match date, and score if status is final.
- Check `FTR` matches score:

```text
if FTHG > FTAG -> H
if FTHG = FTAG -> D
if FTHG < FTAG -> A
```

### Acceptance criteria

```text
At least one full historical season loads into standardized rows with no null team names and correct result labels.
```

### TBD

- Final league codes.
- Number of seasons to backfill.
- Whether to store Excel files or CSV only.

---

## Milestone 2.2: OpenFootball loader

### Data

Use OpenFootball for:

```text
public-domain team names
competitions
season structures
fixtures where useful
identity bootstrap
```

### Tasks

- Implement `src/fp/data_sources/openfootball.py`.
- Load local cloned OpenFootball data or selected downloaded files.
- Create normalized team candidates.
- Do not treat OpenFootball as the only source of truth for odds or advanced stats.

### Tests / confirmation

- Unit test parses a sample team list.
- Team names are normalized consistently:

```text
Manchester United
manchester-united
Man United
```

must be mappable through aliases, not treated as three unrelated clubs.

### Acceptance criteria

```text
OpenFootball can seed canonical teams and competition records.
```

### TBD

- Decide if OpenFootball is cloned as a submodule, downloaded periodically, or loaded manually.

---

## Milestone 2.3: ClubElo loader and internal Elo seed

### Data

Use ClubElo for:

```text
external Elo snapshots
team strength sanity checks
initial rating references
```

### Tasks

- Implement `src/fp/data_sources/clubelo.py`.
- Support fetching one date’s ratings and one team’s history.
- Store raw CSV snapshots.
- Standardize fields:

```text
team_name
elo_date
elo_value
rank
country
```

### Tests / confirmation

- Unit test parses sample ClubElo CSV.
- Check Elo values are numeric.
- Check no duplicate `(team, date, source)` rows after standardization.

### Acceptance criteria

```text
We can attach external Elo ratings to historical fixtures when team mapping exists.
```

### TBD

- Verify commercial/redistribution terms before production use.
- Decide whether external ClubElo is only a QA feature while internal Elo becomes product source.

---

## Milestone 2.4: Raw snapshot registry

### Tasks

- Create `raw_snapshots` table or JSON manifest.
- Every downloaded artifact must have:

```text
source_system
source_url
fetched_at
checksum
local_path
parser_version
```

### Tests / confirmation

- Attempting to parse a file without a registered snapshot should fail in strict mode.
- Re-downloading unchanged files should detect identical checksum.

### Acceptance criteria

```text
Every training row can be traced back to raw source files.
```

### TBD

- Decide raw storage path for production: local disk, S3, R2, Backblaze, or Supabase Storage.

---

# Phase 3: Canonical database and identity mapping

## Goal

Turn raw vendor data into clean app entities: canonical teams, competitions, seasons, matches, odds, and mappings.

## Why this phase exists

The same club can appear as `Man United`, `Manchester Utd`, `Manchester United`, and `Man Utd`. If the app treats those as separate teams, the model becomes a confused pigeon with a calculator.

## Added in this phase

```text
canonical IDs
team aliases
competition aliases
match identity resolution
database migrations
data quality checks
```

---

## Milestone 3.1: Database migrations

### Tasks

- Add Alembic migrations or SQL migration scripts.
- Create these tables:

```text
teams
team_aliases
competitions
competition_aliases
seasons
matches
odds_snapshots
elo_ratings
raw_snapshots
feature_rows
model_predictions
backtest_runs
backtest_metrics
```

### Tests / confirmation

- Migration applies to empty local DB.
- Migration can be rolled back in local dev.
- Unique constraints prevent duplicate matches from same provider.

### Acceptance criteria

```text
The database can store historical rows and predictions without schema hacks.
```

### TBD

- SQLite-first versus Postgres-first.
- Whether odds ticks move to ClickHouse later.

---

## Milestone 3.2: Team canonicalization

### Tasks

- Implement `src/fp/canonical/ids.py`.
- Create normalization function:

```text
lowercase
remove accents
remove punctuation
standardize FC/AFC/CF suffixes carefully
trim whitespace
handle known aliases manually
```

- Create manual mapping file:

```text
data/mappings/team_aliases.yml
```

### Tests / confirmation

- Known aliases map to same canonical team.
- Different teams are not accidentally merged.
- Fuzzy match suggestions are generated but not auto-accepted above risk threshold.

### Acceptance criteria

```text
Historical matches from football-data.co.uk produce stable canonical home_team_id and away_team_id.
```

### TBD

- Manual review threshold for fuzzy matches.
- Who approves mappings before production.

---

## Milestone 3.3: Match identity resolution

### Tasks

- Create deterministic match ID:

```text
{competition_id}:{season_id}:{kickoff_date}:{home_team_id}:{away_team_id}
```

- Support remapping if kickoff time/date differs between providers.
- Store provider-specific match IDs in alias table.

### Tests / confirmation

- Same match from two providers maps to same canonical ID.
- Replayed/postponed matches do not collide incorrectly.
- Home/away reversal creates a test failure unless explicitly handled.

### Acceptance criteria

```text
The same real-world fixture is represented once in the app.
```

### TBD

- How to handle neutral venues.
- How to handle abandoned/postponed matches.

---

## Milestone 3.4: Data quality validation layer

### Tasks

- Implement `src/fp/canonical/validators.py`.
- Validate:

```text
kickoff date exists
home team != away team
final matches have scores
odds are positive decimal numbers
1X2 market has exactly HOME/DRAW/AWAY selections per bookmaker snapshot
probabilities sum to approximately 1 after margin removal
```

### Tests / confirmation

- Bad odds fail validation.
- Missing scores fail only for finished matches.
- Data quality report is generated as JSON.

### Acceptance criteria

```text
Bad source rows are detected before they reach training.
```

### TBD

- Data quality tolerance by league/provider.

---

# Phase 4: Feature pipeline

## Goal

Create pre-match feature rows. Every feature must be known before kickoff.

## Why this phase exists

The model needs context, but not forbidden future context. This phase builds the moat against leakage.

## Added in this phase

```text
rolling team form
home/away splits
goals for/against
rest days
league-level averages
pre-match feature timestamp
leakage tests
```

---

## Milestone 4.1: Rolling team features

### Tasks

- Implement `src/fp/features/rolling.py`.
- For each match, compute features from previous matches only:

```text
last_5_points_per_match
last_10_points_per_match
last_5_goals_for
last_5_goals_against
last_10_goals_for
last_10_goals_against
last_5_clean_sheets
last_5_failed_to_score
```

### Tests / confirmation

- Feature row for match `M` excludes `M` itself.
- Feature row excludes all matches after `M.kickoff_utc`.
- First few matches of a season gracefully use fewer prior matches or global priors.

### Acceptance criteria

```text
Every historical match has a feature row that can be recreated using only earlier data.
```

### TBD

- Whether rolling window crosses seasons.
- How much previous season carryover to use.

---

## Milestone 4.2: Home/away split features

### Tasks

- Compute separate home and away metrics:

```text
home_team_home_goals_for_avg
home_team_home_goals_against_avg
away_team_away_goals_for_avg
away_team_away_goals_against_avg
home_team_home_points_avg
away_team_away_points_avg
```

### Tests / confirmation

- Home features use home matches only.
- Away features use away matches only.
- No target match leakage.

### Acceptance criteria

```text
The model can distinguish strong home teams from strong away teams.
```

### TBD

- Minimum sample size before falling back to all-match features.

---

## Milestone 4.3: Rest days and schedule features

### Tasks

- Compute:

```text
home_rest_days
away_rest_days
home_matches_last_7_days
away_matches_last_7_days
home_matches_last_14_days
away_matches_last_14_days
```

### Tests / confirmation

- Rest days are based on previous match date.
- Missing previous match produces null or configured default.

### Acceptance criteria

```text
Schedule congestion is available as a feature without buying a premium feed.
```

### TBD

- Include cup/European fixtures only if data source covers them reliably.

---

## Milestone 4.4: Feature store table

### Tasks

- Create `feature_rows` table.
- Store:

```text
canonical_match_id
feature_version
feature_ts
features_json
created_at
```

- Add feature hash.

### Tests / confirmation

- Same input data and same feature version produce same hash.
- Feature rows can be regenerated and compared.

### Acceptance criteria

```text
Backtests can say exactly which features were used.
```

### TBD

- JSON features first or typed columns first.
- Recommendation: JSON for MVP, typed columns for stable production features.

---

# Phase 5: Poisson baseline model

## Goal

Build the first serious prediction model: expected goals and scoreline probabilities.

## Why this phase exists

Poisson is cheap, explainable, and hard to beat as a first baseline. If the shiny ML beast cannot beat Poisson, the beast waits outside.

## Added in this phase

```text
Poisson expected-goals model
score matrix
1X2 probabilities
O/U 2.5 probabilities
BTTS probabilities
most likely scorelines
model card
```

---

## Milestone 5.1: Poisson model class

### Tasks

- Implement `src/fp/models/poisson.py`.
- Create class:

```python
class PoissonGoalModel:
    def fit(self, matches): ...
    def predict_match(self, home_team_id, away_team_id, kickoff_utc): ...
```

- Use league average goals, team attack strength, and team defense weakness.
- Add recency weighting later, not in first version.

### Tests / confirmation

- Expected goals are positive.
- Stronger historical attack increases expected goals.
- Stronger opposing defense decreases expected goals.

### Acceptance criteria

```text
The model outputs home_xg and away_xg for any match with enough historical data.
```

### TBD

- Maximum score matrix size. Recommended default: 0 to 7 goals per team.
- Fallback behavior for newly promoted teams.

---

## Milestone 5.2: Score matrix and market probabilities

### Tasks

- Generate scoreline matrix using Poisson PMF.
- Convert matrix to:

```text
HOME / DRAW / AWAY
OVER_2_5 / UNDER_2_5
BTTS_YES / BTTS_NO
most_likely_scorelines top 5
```

### Tests / confirmation

- Score matrix sums close to 1.
- 1X2 probabilities sum close to 1.
- Over/Under probabilities sum close to 1.
- BTTS probabilities sum close to 1.

### Acceptance criteria

```text
A match prediction can be shown without any external current API.
```

### TBD

- Whether to include tail probability above 7 goals explicitly.

---

## Milestone 5.3: Baseline CLI

### Tasks

Add command:

```bash
python -m fp.cli.main predict-poisson --home "Arsenal" --away "Brighton" --date "2026-08-15"
```

Output:

```json
{
  "home_team": "Arsenal",
  "away_team": "Brighton",
  "home_expected_goals": 1.72,
  "away_expected_goals": 1.08,
  "probabilities": {
    "HOME": 0.52,
    "DRAW": 0.25,
    "AWAY": 0.23,
    "OVER_2_5": 0.54,
    "BTTS_YES": 0.49
  }
}
```

### Tests / confirmation

- CLI returns JSON.
- Invalid team returns clear error.
- Probabilities are between 0 and 1.

### Acceptance criteria

```text
A developer can run a local prediction from the command line.
```

### TBD

- Add rich terminal table output later.

---

## Milestone 5.4: Poisson model card

### Tasks

- Create `docs/MODEL_CARDS.md` section for Poisson.
- Document:

```text
input data
features
assumptions
known weaknesses
metrics
last training date
```

### Tests / confirmation

- Model card exists.
- Model version is written with predictions.

### Acceptance criteria

```text
The first model is explainable to non-technical users and auditable by engineers.
```

### TBD

- Add automatic model-card generation later.

---

# Phase 6: Internal Elo engine

## Goal

Build a team-strength engine that updates after every match and helps sparse data cases.

## Why this phase exists

Elo is a strength passport. It helps compare teams across time, promotions, relegations, and uneven schedules.

## Added in this phase

```text
internal Elo ratings
home advantage adjustment
Elo-derived probabilities
Elo features
ClubElo comparison report
```

---

## Milestone 6.1: Elo engine

### Tasks

- Implement `src/fp/models/elo.py`.
- Sort historical matches by kickoff.
- Initialize teams at default rating, e.g. `1500`.
- Apply home advantage, e.g. `+60` Elo points.
- Update after final matches.

Formula:

```text
expected_home = 1 / (1 + 10 ^ (-(home_elo + hfa - away_elo) / 400))
actual_home = 1 for home win, 0.5 for draw, 0 for away win
new_home_elo = old_home_elo + k * (actual_home - expected_home)
```

### Tests / confirmation

- Winning team gains Elo.
- Losing team loses Elo.
- Unexpected win produces larger Elo movement.
- Draw adjusts based on pre-match expectation.

### Acceptance criteria

```text
Every historical match has pre-match Elo ratings for home and away teams.
```

### TBD

- Choose K-factor.
- Choose home advantage.
- Include goal-difference multiplier or not.

---

## Milestone 6.2: Elo probability adapter

### Tasks

- Convert Elo difference to 1X2 approximation.
- First version:

```text
Use Elo for home-vs-away win expectation.
Allocate draw probability from league historical draw rate adjusted by goal expectation or rating closeness.
Normalize HOME/DRAW/AWAY.
```

### Tests / confirmation

- Probabilities sum to 1.
- Equal teams produce similar home/away probabilities with home advantage.
- Very large Elo gap produces high favorite probability but not 100%.

### Acceptance criteria

```text
Elo can act as a standalone baseline and ML feature.
```

### TBD

- Better draw model: ordered logit, softmax, or empirical draw curve by Elo gap.

---

## Milestone 6.3: ClubElo comparison

### Tasks

- Join internal Elo and ClubElo where team mapping exists.
- Produce report:

```text
team
internal_elo
clubelo
difference
mapping_confidence
```

### Tests / confirmation

- Report runs for at least one league.
- Large mapping mismatches are flagged.

### Acceptance criteria

```text
External Elo helps catch broken team mappings or strange internal ratings.
```

### TBD

- Decide if external ClubElo appears in product UI.

---

# Phase 7: Backtesting and model metrics

## Goal

Create honest walk-forward evaluation before adding more models.

## Why this phase exists

Football models often look magical because they accidentally train on the future. This phase is the anti-leakage lock.

## Added in this phase

```text
walk-forward splitter
Brier score
log loss
calibration tables
ROI simulation placeholder
model comparison report
```

---

## Milestone 7.1: Walk-forward splitter

### Tasks

- Implement `src/fp/backtest/splitter.py`.
- Split by kickoff date, never random shuffle.
- Support configuration:

```text
train_window_seasons
validation_window_days
test_window_days
step_days
```

### Tests / confirmation

- Train dates are always earlier than validation/test dates.
- No match ID appears in both train and test for one fold.
- Folds are deterministic.

### Acceptance criteria

```text
Every model can be evaluated on future periods only.
```

### TBD

- Exact fold size.
- Rolling versus expanding training window.

---

## Milestone 7.2: Forecast metrics

### Tasks

- Implement `src/fp/backtest/metrics.py`.
- Metrics:

```text
Brier score for binary markets
multiclass Brier for 1X2
log loss
accuracy for labels, but not as main metric
calibration bucket table
```

### Tests / confirmation

- Perfect prediction gives near-zero Brier/log loss.
- Uniform 1X2 prediction gives known baseline behavior.
- Invalid probabilities fail validation.

### Acceptance criteria

```text
Model quality can be measured statistically, not by vibes.
```

### TBD

- Add Ranked Probability Score later only if useful.

---

## Milestone 7.3: Leakage test suite

### Tasks

- Implement `src/fp/features/leakage.py`.
- Every feature row must carry `feature_ts`.
- Enforce:

```text
feature_ts <= forecast_ts <= kickoff_utc
source_event_ts < kickoff_utc
```

### Tests / confirmation

- Fake future feature causes test failure.
- Closing odds after forecast timestamp are rejected.
- Target match stats are rejected.

### Acceptance criteria

```text
No future data can sneak into training silently.
```

### TBD

- More granular provider timestamp handling.

---

## Milestone 7.4: Baseline backtest report

### Tasks

- Backtest:

```text
naive home-win baseline
league frequency baseline
Poisson baseline
Elo baseline
Poisson + Elo simple blend
```

- Generate report:

```text
reports/backtests/{run_id}/metrics.json
reports/backtests/{run_id}/summary.md
```

### Tests / confirmation

- Report includes at least 1X2 metrics.
- Report includes per-league breakdown.
- Report includes sample size.

### Acceptance criteria

```text
We know whether Poisson/Elo actually beats trivial baselines.
```

### TBD

- Decide minimum acceptable model improvement before continuing to ML.

---

# Phase 8: Current fixtures and odds

## Goal

Turn offline prediction into a daily product by adding current fixtures and bookmaker odds.

## Why this phase exists

A probability is useful. A probability compared with market price is far more useful.

## Added in this phase

```text
football-data.org fixtures adapter
The Odds API adapter
odds snapshot cache
market margin removal
edge calculation
API budget guardrails
```

---

## Milestone 8.1: Current fixture adapter

### Data

Start with `football-data.org` because it is simple and cheap enough for MVP.

### Tasks

- Implement `src/fp/data_sources/football_data_org.py`.
- Fetch fixtures by competition and date range.
- Map provider teams to canonical teams.
- Store raw responses and standardized fixtures.

### Tests / confirmation

- Unit test with mocked API response.
- Fixture maps to canonical IDs.
- API key missing produces clear error only when command is called.

### Acceptance criteria

```text
The app can list upcoming fixtures for supported leagues.
```

### TBD

- Confirm final API plan.
- Decide whether delayed scores are acceptable.

---

## Milestone 8.2: Odds API adapter

### Data

Use The Odds API for current odds snapshots.

### Tasks

- Implement `src/fp/data_sources/odds_api.py`.
- Fetch odds by sport/league/region/market.
- Store raw payloads.
- Standardize bookmaker, market, selection, decimal odds.
- Add request-budget logging.

### Tests / confirmation

- Unit test with mocked odds payload.
- Decimal odds are positive.
- 1X2 market has HOME/DRAW/AWAY where available.
- Duplicate snapshots are ignored or versioned.

### Acceptance criteria

```text
The app can attach live/current odds to upcoming fixtures without constant polling.
```

### TBD

- Provider sport keys per league.
- Region choice: `uk`, `eu`, or both.
- Bookmaker allowlist.

---

## Milestone 8.3: Market-implied probability engine

### Tasks

- Implement `src/fp/models/market.py`.
- Convert odds to clean market probabilities.
- First method: simple normalization.
- Store:

```text
raw_implied_probability
market_margin
overround
clean_market_probability
margin_method
```

### Tests / confirmation

- 1X2 probabilities sum to 1 after cleaning.
- Impossible odds fail validation.
- Missing selection fails market completeness check.

### Acceptance criteria

```text
The app can say what the bookmaker market implies, cleanly and transparently.
```

### TBD

- Shin method.
- Multi-bookmaker aggregation method: average clean probability, best price, or median.

---

## Milestone 8.4: Value comparison v1

### Tasks

- Implement `src/fp/risk/value.py`.
- Compute:

```text
edge = p_model_calibrated - p_market_clean
expected_value = p_model_calibrated * decimal_odds - 1
```

- Do not add staking yet.
- Add recommendation labels:

```text
NO_ODDS
NO_SIGNAL
WATCH
VALUE_CANDIDATE
```

### Tests / confirmation

- Positive edge identified.
- Negative edge rejected.
- Missing odds returns `NO_ODDS`.
- Uncalibrated model cannot produce `VALUE_CANDIDATE` in strict mode.

### Acceptance criteria

```text
Daily match cards can show model probability versus market probability.
```

### TBD

- Minimum edge threshold. Suggested MVP default: 3% to 5%, then tune by backtest.

---

# Phase 9: Dixon-Coles score model

## Goal

Improve the score model for low-scoring matches, draws, and football-specific score dependencies.

## Why this phase exists

Basic Poisson is good, but football draws and low scores need special care. Dixon-Coles is the serious baseline upgrade.

## Added in this phase

```text
Dixon-Coles model
low-score correction
time decay
comparison against Poisson
```

---

## Milestone 9.1: Penaltyblog prototype adapter

### Tasks

- Add optional dependency or research adapter for `penaltyblog`.
- Fit Dixon-Coles model on historical results.
- Produce probabilities for same markets as Poisson.
- Keep our own interface:

```python
class ScoreModel:
    def fit(...): ...
    def predict_match(...): ...
```

### Tests / confirmation

- Adapter returns score matrix or market probabilities.
- Probabilities sum correctly.
- Missing library produces clear error or optional skip.

### Acceptance criteria

```text
We can compare penaltyblog Dixon-Coles against our Poisson baseline quickly.
```

### TBD

- Whether to keep penaltyblog as dependency or reimplement Dixon-Coles internally.

---

## Milestone 9.2: Time decay

### Tasks

- Add recency weights:

```text
more recent matches get higher weight
older matches fade gradually
```

- Support configuration:

```text
decay_rate
minimum_weight
season_boundary_behavior
```

### Tests / confirmation

- Recent matches influence parameters more than old matches.
- Decay weights are deterministic.
- Weights are non-negative.

### Acceptance criteria

```text
The score model reacts to current team strength without overreacting to one match.
```

### TBD

- Tune decay rate by walk-forward validation.

---

## Milestone 9.3: Dixon-Coles versus Poisson report

### Tasks

- Backtest:

```text
Poisson
Poisson + Elo features
Dixon-Coles
Dixon-Coles + Elo features
```

- Compare:

```text
Brier
log loss
calibration
draw performance
O/U performance
```

### Tests / confirmation

- Report generated.
- Same folds used for fair comparison.
- Model version names stored.

### Acceptance criteria

```text
Dixon-Coles enters the ensemble only if it improves out-of-sample quality or draw calibration.
```

### TBD

- Decide promotion criteria.

---

# Phase 10: Machine-learning match outcome model

## Goal

Add pattern recognition from richer pre-match features.

## Why this phase exists

Poisson and Elo are strong but simple. ML can learn interactions: home strength plus rest days plus away weakness plus odds drift, for example.

## Added in this phase

```text
feature matrix builder
LightGBM/XGBoost-style multiclass model
calibration layer
feature importance report
model card
```

---

## Milestone 10.1: Feature matrix builder

### Tasks

- Implement `src/fp/models/ml_outcome.py`.
- Build matrix:

```text
X: pre-match features
Y_1x2: HOME/DRAW/AWAY
Y_over25: OVER/UNDER
Y_btts: YES/NO
```

- Save feature list and feature version.

### Tests / confirmation

- No null-heavy feature columns above threshold without warning.
- All features are numeric or encoded.
- Feature matrix row count equals eligible match count.
- Leakage tests pass.

### Acceptance criteria

```text
We can train ML models from exactly the same feature rows used in backtesting.
```

### TBD

- Decide whether to use LightGBM, XGBoost, or sklearn HistGradientBoosting for v1.
- If avoiding compiled dependencies, use sklearn first.

---

## Milestone 10.2: First ML classifier

### Tasks

- Train multiclass model for 1X2.
- Train binary model for Over/Under 2.5.
- Train binary model for BTTS.
- Use walk-forward validation.
- Store predictions.

### Tests / confirmation

- `predict_proba` outputs probabilities.
- 1X2 probability rows sum to 1.
- Binary outputs are between 0 and 1.
- Model can be serialized and loaded.

### Acceptance criteria

```text
ML model can be backtested fairly against Poisson and Elo.
```

### TBD

- Hyperparameter tuning budget.
- Class imbalance handling for draws.

---

## Milestone 10.3: Calibration

### Tasks

- Implement `src/fp/models/calibration.py`.
- Add calibration methods:

```text
isotonic for binary markets
Platt/sigmoid for binary markets
temperature scaling or class-wise calibration for 1X2, if implemented
```

- Use validation folds only. Never calibrate on the final test fold.

### Tests / confirmation

- Calibrated probabilities stay in [0, 1].
- Probabilities sum to 1 for 1X2 after calibration.
- Calibration improves or at least does not materially harm Brier on validation.

### Acceptance criteria

```text
The app trusts calibrated probabilities, not raw model confidence.
```

### TBD

- Select default calibration method per market.

---

## Milestone 10.4: Explainability and feature importance

### Tasks

- Generate basic feature importance report.
- For individual match cards, produce simple explanation factors:

```text
+ home Elo advantage
+ home attack rolling form
- away defensive improvement
- missing odds data
```

- Avoid overclaiming exact causality.

### Tests / confirmation

- Explanation JSON exists for predictions.
- Explanations contain only known pre-match features.
- No empty explanation for high-confidence predictions.

### Acceptance criteria

```text
Users can see why the model leaned one way without reading model internals.
```

### TBD

- SHAP later if model choice supports it and runtime is acceptable.

---

## Milestone 10.4.5: ML model comparison

### Tasks

- Compare several tabular ML candidates after the first ML classifier works:

```text
sklearn HistGradientBoosting baseline
LightGBM
XGBoost
small neural network experiment
```

- Train each candidate on the same walk-forward folds.
- Use the same feature matrix, feature version, and leakage rules.
- Calibrate each candidate before judging value-signal quality.
- Produce a comparison report:

```text
reports/model_comparison/{run_id}/metrics.json
reports/model_comparison/{run_id}/summary.md
```

- Compare by:

```text
Brier score
log loss
calibration error
draw performance
Over/Under 2.5 performance
BTTS performance
per-league stability
runtime cost
explainability
dependency complexity
```

### Tests / confirmation

- All candidates use identical train/validation/test folds.
- No candidate can use future data or target-match stats.
- Comparison report includes sample size by league and market.
- Candidate promotion requires out-of-sample improvement, not one lucky fold.
- Neural network is marked experimental unless it clearly beats boosted trees after calibration.

### Acceptance criteria

```text
LightGBM, XGBoost, and neural-net approaches are compared honestly before any one becomes the default ML model.
```

### Promotion rule

```text
Prefer the simplest model that is well calibrated, stable by league, and better than Poisson/Elo/Dixon-Coles baselines out of sample.
```

### TBD

- Decide minimum improvement threshold before replacing the simpler ML baseline.
- Decide whether LightGBM/XGBoost dependencies are acceptable for deployment.

---

# Phase 10.5: League personality layer

## Goal

Make the system understand that every league has a different football character.

## Why this phase exists

A Premier League favorite, a Championship away team, and a Serie A mid-table match do not live in the same statistical world. The model should learn league context explicitly instead of hoping the ML model discovers it by accident.

## Added in this phase

```text
league profile builder
league personality feature set
per-league model diagnostics
league-specific risk adjustments
```

---

## Milestone 10.5.1: League profile builder

### Tasks

- Implement `src/fp/league/personality.py`.
- Build league profiles from historical matches only.
- Compute:

```text
avg_home_goals
avg_away_goals
draw_rate
over_2_5_rate
btts_rate
home_win_rate
away_win_rate
favorite_win_rate where odds exist
upset_rate where odds or Elo favorite exists
goal_volatility
home_advantage_factor
```

- Store profile version and `as_of_date`.
- Profiles must be reproducible for a given historical cutoff.

### Tests / confirmation

- Profile for a league uses only matches before `as_of_date`.
- Empty or tiny leagues fall back to global priors with a warning.
- League profile values are numeric and bounded where appropriate.
- Rebuilding the same profile with the same data gives the same result.

### Acceptance criteria

```text
Each supported league has a measurable personality profile that can be attached to feature rows.
```

### TBD

- Minimum sample size before trusting league-specific values.
- Whether profiles are season-specific, rolling multi-season, or both.

---

## Milestone 10.5.2: League personality features

### Tasks

- Add league profile values to pre-match feature rows.
- Include features such as:

```text
league_avg_goals
league_draw_rate
league_over_2_5_rate
league_btts_rate
league_home_advantage_factor
league_goal_volatility
league_favorite_win_rate
league_upset_rate
```

- Make Poisson and Dixon-Coles read league averages from the profile layer where available.
- Make ML consume league profile features.

### Tests / confirmation

- Feature rows include the correct profile version.
- League features are known before kickoff.
- Same teams in different competitions can receive different league context.

### Acceptance criteria

```text
The model can distinguish the personality of each league before predicting a match.
```

### TBD

- Whether cup competitions get separate profiles or inherit from participating teams' league context.

---

## Milestone 10.5.3: League-specific risk adjustment

### Tasks

- Feed league diagnostics into `src/fp/risk/uncertainty.py`.
- Increase uncertainty when:

```text
league sample size is small
league calibration gap is high
league goal volatility is high
league upset rate is high
current season differs strongly from prior seasons
```

### Tests / confirmation

- Higher league volatility increases uncertainty buffer.
- Poor league calibration blocks aggressive value signals.
- Stable, well-calibrated leagues receive lower league risk penalty.

### Acceptance criteria

```text
The app is more cautious in leagues where the model has historically been less reliable.
```

### TBD

- Exact risk penalty weights by league and market.

---

# Phase 10.6: Team style, set-piece, and explanation layer

## Goal

Move from "Team A is stronger" to "Team A's strengths match up well or badly against Team B's weaknesses."

## Why this phase exists

Football prediction improves when the app understands interaction. A strong team can still struggle against a specific style, and an average team can be dangerous through corners, free kicks, headers, or penalties.

This phase also turns model reasoning into user-facing explanations.

## Added in this phase

```text
team style features
style matchup features
set-piece feature layer
explanation engine
no-signal explanation rules
```

---

## Milestone 10.6.1: Team style feature builder

### Tasks

- Implement `src/fp/features/team_style.py`.
- Infer cheap-first style indicators from historical pre-match-safe data:

```text
attack_volume_proxy
defensive_stability
home_attacking_strength
away_defensive_weakness
high_scoring_tendency
low_scoring_tendency
draw_tendency
favorite_performance
underdog_resilience
upset_tendency
```

- Use rolling windows and league-normalized values.
- Store style feature version.

### Tests / confirmation

- Style features use only matches before the target kickoff.
- Early-season teams fall back to prior-season or league priors.
- Features are normalized per league so high-goal leagues do not distort everything.

### Acceptance criteria

```text
The app can describe a team's recent style numerically before kickoff.
```

### TBD

- Decide minimum matches before trusting current-season style.
- Add richer possession/pressing/shot profile later only if licensed data exists.

---

## Milestone 10.6.2: Style matchup feature builder

### Tasks

- Implement `src/fp/features/matchup.py`.
- Compare the home team's style against the away team's style:

```text
home_attack_vs_away_defense
away_attack_vs_home_defense
home_set_piece_strength_vs_away_set_piece_weakness
away_counter_risk_vs_home_favorite_vulnerability
draw_tendency_matchup
volatility_matchup
```

- Add matchup features into the feature store.

### Tests / confirmation

- Matchup features are deterministic.
- Matchup features are directional: Team A vs Team B is not the same as Team B vs Team A.
- Same teams in different home/away roles produce different matchup rows.

### Acceptance criteria

```text
The app can detect when a specific opponent style increases or reduces confidence.
```

### TBD

- Whether style matchup features affect Poisson expected goals directly or only ML/risk/explanations.

---

## Milestone 10.6.3: Set-piece feature layer

### Tasks

- Implement `src/fp/features/set_pieces.py`.
- Track set-piece indicators where data exists:

```text
corners_won
corners_conceded
free_kicks_for
free_kicks_against
headed_goals_for
headed_goals_against
set_piece_goals_for
set_piece_goals_against
penalties_for
penalties_against
corner_defense_weakness
```

- Use strict availability flags:

```text
set_piece_data_available
set_piece_data_provider
set_piece_feature_version
```

### Tests / confirmation

- Missing set-piece data does not become zero by accident.
- Unavailable set-piece data is marked unavailable.
- Set-piece features use previous matches only.

### Acceptance criteria

```text
The app can identify set-piece strengths and weaknesses when the data source supports it.
```

### TBD

- Which provider supplies reliable corners/free-kicks/header/set-piece-goal data.
- Whether set-piece xG waits for licensed event data.

---

## Milestone 10.6.4: Explanation engine

### Tasks

- Implement `src/fp/explain/engine.py`.
- Convert model signals into explanation factors:

```text
positive_factors
negative_factors
caution_factors
missing_data_factors
no_signal_reasons
```

- Explanation sources may include:

```text
Elo difference
Poisson expected goals
league personality
team style matchup
set-piece matchup
market movement
uncertainty buffer
data freshness
lineup availability later only
```

- Explanations must be short enough for match cards.

### Tests / confirmation

- Every prediction response includes explanation JSON.
- `NO_SIGNAL` responses include at least one clear reason.
- Explanations never use post-match data.
- Explanations include caution factors when the signal is blocked.

### Acceptance criteria

```text
The user never sees a probability without a plain-English reason.
```

### TBD

- Decide tone and wording library for public UI.
- Add SHAP-style explanations only after model stack is stable.

---

# Phase 11: Ensemble, uncertainty, and risk layer

## Goal

Blend models and protect the product from overconfident signals.

## Why this phase exists

Football is noisy. The risk layer is the guardrail that stops a decent model from becoming a reckless one.

## Added in this phase

```text
weighted ensemble
model disagreement score
uncertainty buffer
conservative probability
value signal rules
staking placeholder
```

---

## Milestone 11.1: Ensemble model

### Tasks

- Implement `src/fp/models/ensemble.py`.
- Blend eligible model outputs:

```text
Poisson
Dixon-Coles
Elo
ML outcome
```

- Use fixed weights first.
- Later learn weights by validation fold.

### Tests / confirmation

- Ensemble probabilities sum to 1 for 1X2.
- Missing model output triggers fallback or explicit failure.
- Bad model output is excluded.

### Acceptance criteria

```text
A final model probability can be produced from multiple independent signals.
```

### TBD

- Default weights.
- Whether market probability is used as feature. For value scanner, prefer no live market in core forecast.

---

## Milestone 11.2: Uncertainty buffer

### Tasks

- Implement `src/fp/risk/uncertainty.py`.
- Compute uncertainty from:

```text
model_disagreement
league personality risk
league calibration gap
low sample size
missing current odds
stale current data
promoted/relegated team flag
lineups unavailable, later only
sharp odds movement, later only
```

Example:

```text
uncertainty_buffer = base_buffer
                   + disagreement_penalty
                   + stale_data_penalty
                   + calibration_penalty
                   + sparse_team_penalty
```

### Tests / confirmation

- Higher model disagreement increases buffer.
- Stale data increases buffer.
- Perfect data and low disagreement produce lower buffer.
- Buffer is capped to reasonable range.

### Acceptance criteria

```text
The app can say, “we think 58%, but safely we treat it as 52%.”
```

### TBD

- Exact penalty values.
- Per-market buffer values.

---

## Milestone 11.3: Conservative edge and recommendations

### Tasks

- Compute:

```text
p_conservative = max(0, p_calibrated - uncertainty_buffer)
edge = p_conservative - p_market_clean
```

- Add recommendation labels:

```text
NO_ODDS
NO_SIGNAL
WATCH
VALUE_CANDIDATE
HIGH_VALUE_CANDIDATE
BLOCKED_DATA_STALE
BLOCKED_MODEL_DRIFT
BLOCKED_MARKET_TOO_EFFICIENT
BLOCKED_DATA_INCOMPLETE
```

### Tests / confirmation

- High raw probability but high uncertainty can still become `WATCH`.
- Low uncertainty and positive edge can become `VALUE_CANDIDATE`.
- Stale data blocks recommendations.
- Efficient market or tiny edge returns `NO_SIGNAL` or `BLOCKED_MARKET_TOO_EFFICIENT`.
- Incomplete data returns `BLOCKED_DATA_INCOMPLETE`.
- Every non-value state includes a plain-English reason.

### Acceptance criteria

```text
Recommendations are cautious by default, and no-signal days are treated as professional output.
```

### TBD

- Whether to show “bet” wording or only “value signal” wording. Recommended: value signal only.

---

## Milestone 11.4: Staking placeholder, not execution

### Tasks

- Add staking module but keep it disabled by default.
- Implement theoretical fractional Kelly calculator for simulation only.
- Add hard caps:

```text
max stake per signal
max daily exposure
max league exposure
max correlated market exposure
```

### Tests / confirmation

- Negative edge produces zero stake.
- Kelly output is capped.
- Simulation mode cannot place real bets.

### Acceptance criteria

```text
The app can run economic simulations without becoming an auto-betting product.
```

### TBD

- Legal/compliance review before any execution features.

---

# Phase 12: Product API and UI

## Goal

Expose predictions through an API and simple dashboard.

## Why this phase exists

A model trapped in a notebook is a lantern under a bucket. The product needs daily visibility.

## Added in this phase

```text
FastAPI backend
match prediction endpoints
daily fixtures endpoint
model health endpoint
simple web dashboard
admin backtest dashboard
```

---

## Milestone 12.1: FastAPI backend

### Tasks

- Implement `src/fp/api/main.py`.
- Endpoints:

```text
GET /health
GET /matches/today
GET /matches/upcoming
GET /matches/{match_id}
GET /predictions/{match_id}
GET /model-health
GET /reviews/{match_id}
```

### Tests / confirmation

- API health returns 200.
- Upcoming matches endpoint returns canonical match IDs.
- Prediction endpoint returns probabilities and explanation.

### Acceptance criteria

```text
Frontend or mobile app can consume predictions through stable JSON.
```

### TBD

- Auth requirements.
- Public versus internal endpoints.

---

## Milestone 12.2: Match card UI

### Tasks

Build a simple UI card:

```text
Liverpool vs Tottenham
Kickoff: 20:00 UTC

1X2
Home 57%
Draw 23%
Away 20%

Goals
Over 2.5 61%
BTTS Yes 56%

Market
Best home odds: 1.92
Market home probability: 54%
Our conservative probability: 55%
Edge: +1%

Signal
WATCH

Why?
+ Home Elo advantage
+ Strong home attack form
+ Set-piece matchup is favorable
- Edge too small after uncertainty
- No strong value signal if market is efficient
```

### Tests / confirmation

- UI handles missing odds.
- UI handles missing prediction.
- UI handles `NO_SIGNAL` without looking broken.
- Probability display rounds consistently.
- Explanation factors render positive, negative, and caution reasons.

### Acceptance criteria

```text
A non-technical user understands the prediction in under 20 seconds.
```

### TBD

- Frontend framework: Next.js, plain React, or internal admin template.

---

## Milestone 12.3: Model health dashboard

### Tasks

Show:

```text
Brier by league
log loss by league
calibration by probability bucket
prediction count
edge count
ROI simulation later
data freshness
API usage
```

### Tests / confirmation

- Dashboard loads with sample metrics.
- Empty metrics do not crash UI.

### Acceptance criteria

```text
The team can see if the model is healthy or drifting.
```

### TBD

- Chart library.
- Alerting thresholds.

---

## Milestone 12.4: Deployment setup

### Tasks

- Add Dockerfile.
- Add docker-compose for local:

```text
api
postgres
optional adminer
```

- Add cron/workers for:

```text
ingest historical
refresh fixtures
refresh odds
run predictions
```

### Tests / confirmation

- `docker compose up` runs API locally.
- Scheduled jobs can run manually.

### Acceptance criteria

```text
The whole MVP can run locally and later deploy cheaply.
```

### TBD

- Deployment host: Render, Fly.io, Railway, Hetzner, VPS, or Supabase + serverless.

---

# Phase 13: Optional xG/event-data lab

## Goal

Explore xG only after the cheap pre-match product works.

## Why this phase exists

xG is valuable, but production xG needs event data. Code is cheap; event data is the toll bridge.

## Added in this phase

```text
StatsBomb Open Data research loader
soccer_xg lab
shot-level xG model experiment
shot-level model comparison: logistic regression, random forest, XGBoost
xG explanation experiment
team rolling xG features
commercial data decision memo
```

Important source rule:

```text
Use StatsBomb Open Data for research/lab experiments.
Do not use StatsBomb Open Data as commercial production data unless terms are reviewed and permission is clear.
Use no-license xG repos as methodology inspiration only; do not copy their code into the app.
```

---

## Milestone 13.1: StatsBomb Open Data research loader

### Tasks

- Add research-only loader under `research/notebooks` or `src/fp/data_sources/statsbomb_open.py` with clear non-production label.
- Use StatsBomb Open Data as the first research event-data source.
- Load competitions, matches, events, and shots from StatsBomb Open Data.
- Do not mix research-only event data into production forecast without license review.
- Store raw StatsBomb Open Data payloads/snapshots separately from production data.

### Tests / confirmation

- Shot events parse into research dataframe.
- x/y coordinates valid.
- Goal labels valid.
- StatsBomb Open Data rows are tagged as `research_only`.

### Acceptance criteria

```text
We can experiment with xG without pretending we have a commercial event feed.
```

### TBD

- Commercial event-data provider decision.

---

## Milestone 13.2: `soccer_xg` methodology experiment

### Tasks

- Study `ML-KULeuven/soccer_xg`.
- Train or run xG experiment on StatsBomb Open Data.
- Document useful features:

```text
shot distance
shot angle
body part
play pattern
previous action
pressure/context if available
freeze-frame defender/goalkeeper context if available
```

- Compare simple shot-level xG models:

```text
logistic regression
random forest
XGBoost
```

- Evaluate with:

```text
ROC AUC
Brier score
log loss
calibration curve
expected calibration error
xG/goals ratio
```

- Add explanation experiment:

```text
feature importance for all models
SHAP-style explanations for tree models if runtime is acceptable
plain-English explanation factors for sample shots
```

### Tests / confirmation

- Research notebook reproduces a basic xG model.
- Brier/calibration reported.
- ROC AUC and xG/goals ratio reported.
- Logistic regression, random forest, and XGBoost results are compared on the same split.
- Explanation output exists for a small sample of shots.
- No production import from research notebook.

### Acceptance criteria

```text
The team understands what data is needed for real xG, how different shot-level models perform, and whether explanations are useful enough for the product.
```

### TBD

- Whether paid event data is worth the cost.
- Whether SHAP is worth the runtime and dependency cost.
- Whether xG explanations should appear in user UI or stay in analyst/admin views.

---

## Milestone 13.3: Team xG aggregate features

### Tasks

If event data becomes available, aggregate:

```text
rolling_xg_for_last_5
rolling_xg_against_last_5
rolling_xg_for_last_10
rolling_xg_against_last_10
home_xg_for
away_xg_for
set_piece_xg_for
set_piece_xg_against
```

### Tests / confirmation

- xG aggregates use previous matches only.
- xG values are non-negative.
- Aggregates improve or fail honestly in walk-forward backtests.

### Acceptance criteria

```text
xG enters ML only if it improves out-of-sample performance.
```

### TBD

- Provider mapping to canonical teams and matches.

---

# Phase 14: Monitoring, retraining, and operating rhythm

## Goal

Make the app maintainable after MVP.

## Why this phase exists

Models decay. APIs change. Team names mutate. Odds move. The machine needs gauges.

## Added in this phase

```text
data freshness checks
API usage checks
model drift checks
weekly retraining
monthly model review
post-match prediction review
alerting
```

---

## Milestone 14.1: Data freshness monitor

### Tasks

- Track latest successful fetch per provider.
- Alert if stale:

```text
fixtures stale > 24h
odds stale > configured snapshot window
historical refresh failed
```

### Tests / confirmation

- Fake stale provider triggers alert record.
- Healthy provider stays green.

### Acceptance criteria

```text
Bad or stale data cannot quietly poison predictions.
```

### TBD

- Alert channel: email, Slack, Discord, Telegram.

---

## Milestone 14.2: Model drift monitor

### Tasks

Track:

```text
Brier rolling 30 days
log loss rolling 30 days
calibration gap
prediction distribution drift
edge frequency drift
```

### Tests / confirmation

- Synthetic drift triggers warning.
- Normal variance does not spam alerts.

### Acceptance criteria

```text
The team knows when model performance starts degrading.
```

### TBD

- Thresholds by league and market.

---

## Milestone 14.3: Retraining workflow

### Tasks

- Add command:

```bash
python -m fp.cli.main retrain --model ensemble --as-of 2026-08-01
```

- Save:

```text
model artifact
feature version
training data date range
metrics
model card update
```

### Tests / confirmation

- Retraining is deterministic with fixed seed.
- Old model artifact remains available.
- New model does not replace production model unless metrics gate passes.

### Acceptance criteria

```text
Model updates are controlled, not accidental.
```

### TBD

- Model registry: filesystem first, MLflow later.

---

## Milestone 14.4: Post-match learning loop

### Tasks

- Implement `src/fp/review/post_match.py`.
- After a match finishes, compare stored prediction against outcome, market movement, and available match events.
- Create review labels:

```text
GOOD_PREDICTION_GOOD_OUTCOME
GOOD_PREDICTION_BAD_OUTCOME
BAD_PREDICTION_LUCKY_OUTCOME
BAD_PREDICTION_BAD_OUTCOME
NOISY_MATCH_IGNORE_FOR_MODEL_LEARNING
```

- Store review facts:

```text
predicted_probability
conservative_probability
market_probability_at_forecast
closing_market_probability if available
actual_outcome
edge_at_forecast
closing_line_value
red_card_flag if available
penalty_flag if available
lineup_surprise_flag later only
review_label
review_notes
```

- Separate outcome quality from prediction quality.

Example:

```text
Good prediction, bad outcome:
  Model had fair value.
  Market later moved in our direction.
  Team lost because of a red card.
  Do not punish the model too aggressively.
```

### Tests / confirmation

- Finished match with stored prediction gets one review record.
- Noisy-match label can exclude a match from some model-learning reports.
- Lucky wins are not counted as proof that the model was good.
- Review never changes the original stored prediction.

### Acceptance criteria

```text
The app learns from predictions after matches finish, without confusing luck with skill.
```

### TBD

- Decide which event sources supply red cards, penalties, injuries, and lineup surprises.
- Decide which review labels feed retraining versus human audit only.

---

## Milestone 14.5: Educational benchmark suite

### Purpose

Create a clean, reusable model-comparison lab that can be run whenever the team wants to learn how common algorithms behave on the current football dataset.

This is not production inference. It is an educational and diagnostic tool.

### Tasks

- Implement benchmark runner under:

```text
src/fp/backtest/educational_benchmarks.py
```

- Add CLI command:

```bash
python -m fp.cli.main benchmark-educational --market 1X2 --as-of 2026-08-01
```

- Compare these models on the same feature matrix and walk-forward folds:

```text
logistic regression
kNN
SVM
decision tree
random forest
AdaBoost
sklearn HistGradientBoosting
XGBoost, if installed
LightGBM, if installed
small neural network experiment, optional
```

- Always include serious baselines:

```text
naive league-frequency baseline
Poisson
Elo
Dixon-Coles, if implemented
current production model, if available
```

- Write reports to:

```text
reports/educational_benchmarks/{run_id}/metrics.json
reports/educational_benchmarks/{run_id}/summary.md
reports/educational_benchmarks/{run_id}/confusion_matrices.json
reports/educational_benchmarks/{run_id}/calibration_tables.json
```

- Report:

```text
Brier score
log loss
accuracy, secondary only
confusion matrix
calibration by probability bucket
per-league performance
draw performance
Over/Under 2.5 performance, if market selected
BTTS performance, if market selected
runtime
dependency notes
overfitting warning
```

### Hard boundary

```text
Educational benchmark models do not enter production automatically.
They cannot produce user-facing recommendations.
They cannot replace the production model without a separate promotion review.
They must use the same leakage rules as production backtests.
```

### Tests / confirmation

- Benchmark runner works with a tiny sample dataset.
- All benchmark models use identical folds.
- Missing optional libraries skip cleanly with a clear note.
- Reports are generated even when some models fail.
- Output clearly labels the run as educational.

### Acceptance criteria

```text
The team can run a clean educational model comparison whenever it wants, without polluting the production prediction engine.
```

### TBD

- Decide whether benchmark reports appear in the admin UI.
- Decide if notebooks should be generated from benchmark results.

---

# 15. End-state user experience

At the end of the MVP, the user sees a calm, readable dashboard.

```text
⚽ Smart Football Predictor

Today
────────────────────────────────────

Liverpool vs Tottenham
Kickoff: 20:00 UTC

Prediction
Home win       57%
Draw           23%
Away win       20%

Goals
Over 2.5       61%
BTTS           56%
Expected score 2.0 - 1.1

Market
Best home odds:                 1.92
Market home probability:         54%
Our calibrated probability:      58%
Our conservative probability:    55%
Edge after uncertainty:          +1%

Signal
WATCH

Why?
+ Liverpool stronger Elo
+ Stronger home attacking form
+ Tottenham away defense weak recently
+ Set-piece matchup is favorable
- Edge too small after uncertainty
- Lineups not confirmed

Review after match:
Good prediction, bad outcome
Reason: red card changed the match state
```

The important emotional design: the app should not shout. It should explain.

---

# 16. Backlog after MVP

Do not build these before the base product proves itself:

```text
in-play prediction
automatic betting execution
premium event/xG feed
player props
Asian handicap full support
exact score productization
mobile app
public subscriptions
affiliate sportsbook integrations
video tracking
```

Build later, in this order:

```text
1. Better market margin removal
2. Closing-line value tracking
3. Team news and lineups
4. API-Football / Sportmonks enrichment
5. xG from licensed event data
6. Bayesian hierarchical model for sparse leagues
7. Asian handicap and alternate totals
8. Responsible-gaming/compliance layer if betting UX deepens
```

---

# 17. Forum/community sanity check

Use forum signals as weak smoke, not truth.

Observed community mood from recent and older football-betting/data discussions:

```text
Poisson and Elo are widely treated as useful baselines.
Most experienced builders are skeptical that a simple public-data model consistently beats bookmakers.
Cheap/free API sourcing is a recurring pain point.
The Odds API is often mentioned as an easy odds source for small projects, but free credits are limited.
People repeatedly run into the same wall: data quality and leakage matter more than algorithm glamour.
```

Implementation consequence:

```text
Do not sell confidence.
Sell calibrated probabilities, transparent assumptions, and careful edge filtering.
```

---

# 18. Definition of done by product layer

## Data layer done

```text
Historical matches loaded
Canonical teams mapped
Raw snapshots registered
Data quality checks pass
```

## Model layer done

```text
Poisson works
Elo works
League personality exists
Team style and matchup features exist
Set-piece features are available or explicitly marked unavailable
Walk-forward backtest works
Metrics are reported
No leakage tests fail
```

## Market layer done

```text
Odds snapshots load
Market probabilities are margin-cleaned
Edge is calculated safely
API usage is logged
```

## Risk layer done

```text
Uncertainty buffer exists
Conservative probability exists
Stale data blocks signals
Recommendations are cautious
NO_SIGNAL is a first-class output with reasons
```

## Product layer done

```text
API returns predictions
Dashboard shows match cards
Model health page exists
Explanations render for signals and non-signals
Post-match review labels exist
Educational benchmark suite can run without affecting production
Docs explain every model
```

---

# 19. Initial Codex task order

Start here.

```text
Task 1: Create repo scaffold and tests from Phase 1.
Task 2: Implement football-data.co.uk parser with sample CSV tests.
Task 3: Implement canonical team/match schema and local DB.
Task 4: Build rolling features with leakage tests.
Task 5: Implement Poisson model and CLI.
Task 6: Implement internal Elo and backtest.
Task 7: Add metrics and walk-forward report.
Task 8: Add league personality profiles and league features.
Task 9: Add team style, set-piece, and matchup features.
Task 10: Add fixtures and odds adapters with mocked tests.
Task 11: Add market probability and edge calculation.
Task 12: Add explanation engine and no-signal reasons.
Task 13: Add ML model comparison after the first ML classifier works.
Task 14: Add UI/API after model output is stable.
Task 15: Add post-match review loop after stored predictions exist.
Task 16: Add educational benchmark suite as a non-production lab.
```

Codex should not start ML until Task 7 is complete.

---

# 20. Source notes

This Blue Book is based on:

```text
- Uploaded OSS repo review notes
- Uploaded football betting/data deep-dive PDF
- Official API/provider pages checked during planning
- Official OSS/project pages checked during planning
- Community/forum sanity-check searches, treated as weak qualitative input only
```

Provider facts and pricing change. Before coding paid integrations, re-check current provider terms, pricing, rate limits, and commercial-use rules.

---

# 21. Plain-language build summary

Build the cheap predictor like this:

```text
First, build memory.
Then, build Poisson.
Then, build Elo.
Then, prove them with walk-forward backtests.
Then, build league personality.
Then, build team style and set-piece matchups.
Then, add odds.
Then, add Dixon-Coles.
Then, add ML.
Then, compare LightGBM, XGBoost, and a neural-net experiment.
Then, add ensemble and risk.
Then, add explanations and post-match learning.
Then, add educational benchmarks as a separate lab.
Then, polish the dashboard.
```

The winning product is not “AI predicts football.”

The winning product is:

```text
good data
+ clean identities
+ no leakage
+ league personality
+ team style matchups
+ set-piece awareness
+ honest ML model comparison
+ calibrated probabilities
+ market comparison
+ conservative uncertainty
+ clear explanations
+ professional no-signal days
+ post-match learning
+ educational benchmarks kept out of production
```

That is the machine Codex should build. 🧭
