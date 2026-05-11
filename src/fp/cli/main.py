"""Command line entrypoint for Signal XI."""

from __future__ import annotations

import argparse
import json
from typing import Any

from fp.api.services import service


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m fp.cli.main", description="Signal XI CLI")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("health", help="Show API/service health.")
    subparsers.add_parser("provider-readiness", help="Show live provider key readiness.")
    subparsers.add_parser("live-freshness", help="Check whether live fixture and odds artifacts are fresh.")
    subparsers.add_parser("production-readiness", help="Check live provider, freshness, security, and latest-run readiness.")
    subparsers.add_parser("production-backup", help="Create a zip backup of local data and report artifacts.")
    backup_verify_parser = subparsers.add_parser("production-backup-verify", help="Verify backup zip manifest and checksums.")
    backup_verify_parser.add_argument("--backup-path")
    subparsers.add_parser("signal-digest", help="Create a local Markdown/JSON digest from latest production reports.")
    live_sync_parser = subparsers.add_parser("live-sync", help="Fetch key-gated live fixtures and odds snapshots.")
    live_sync_parser.add_argument("--competition-code")
    live_sync_parser.add_argument("--sport-key")
    live_sync_parser.add_argument("--date-from")
    live_sync_parser.add_argument("--date-to")
    fixtures_parser = subparsers.add_parser("sync-live-fixtures", help="Fetch football-data.org fixture snapshot.")
    fixtures_parser.add_argument("--competition-code")
    fixtures_parser.add_argument("--date-from")
    fixtures_parser.add_argument("--date-to")
    odds_parser = subparsers.add_parser("sync-live-odds", help="Fetch The Odds API odds snapshot.")
    odds_parser.add_argument("--sport-key")
    odds_parser.add_argument("--regions")
    odds_parser.add_argument("--markets", default="h2h")
    odds_history_parser = subparsers.add_parser("odds-history", help="List persisted normalized odds history rows.")
    odds_history_parser.add_argument("--limit", type=int, default=100)
    live_predict_parser = subparsers.add_parser("predict-live-odds", help="Create predictions from the latest normalized live odds report.")
    live_predict_parser.add_argument("--limit", type=int, default=50)
    api_football_parser = subparsers.add_parser("sync-api-football-fixtures", help="Fetch API-Football fixture snapshot.")
    api_football_parser.add_argument("--league", type=int)
    api_football_parser.add_argument("--season", type=int)
    api_football_parser.add_argument("--next-count", type=int)
    subparsers.add_parser("matches-today", help="List today's matches.")
    subparsers.add_parser("matches-upcoming", help="List upcoming matches.")
    subparsers.add_parser("matches-stored", help="List matches persisted in the local SQLite DB.")
    teams_parser = subparsers.add_parser("teams", help="List teams known from the local SQLite DB.")
    teams_parser.add_argument("--search")
    team_identity_parser = subparsers.add_parser(
        "team-identity-report",
        help="Audit provider team-name aliases and canonical team IDs.",
    )
    team_identity_parser.add_argument("--search")
    team_identity_parser.add_argument("--limit", type=int, default=100)
    subparsers.add_parser("league-personality", help="Summarize league scoring, draw, BTTS, and over/under behavior.")
    subparsers.add_parser("model-health", help="Show model health metrics.")
    history_parser = subparsers.add_parser("prediction-history", help="List stored prediction summaries.")
    history_parser.add_argument("--limit", type=int, default=50)
    review_history_parser = subparsers.add_parser("review-history", help="List stored review summaries.")
    review_history_parser.add_argument("--limit", type=int, default=50)
    board_parser = subparsers.add_parser("signal-board", help="Build the current Signal XI board.")
    board_parser.add_argument("--limit", type=int, default=50)
    staking_parser = subparsers.add_parser("staking-plan", help="Build a fractional-Kelly staking plan from the board.")
    staking_parser.add_argument("--bankroll", type=float, required=True)
    staking_parser.add_argument("--limit", type=int, default=50)
    staking_parser.add_argument("--kelly-multiplier", type=float, default=0.25)
    staking_parser.add_argument("--max-stake-fraction", type=float, default=0.01)
    paper_place_parser = subparsers.add_parser("paper-bets-place", help="Record staking-plan decisions as paper bets.")
    paper_place_parser.add_argument("--bankroll", type=float, required=True)
    paper_place_parser.add_argument("--limit", type=int, default=50)
    paper_list_parser = subparsers.add_parser("paper-bets", help="List tracked paper bets.")
    paper_list_parser.add_argument("--status")
    paper_list_parser.add_argument("--limit", type=int, default=100)
    paper_settle_parser = subparsers.add_parser("paper-bets-settle", help="Settle open paper bets from stored scores.")
    paper_settle_parser.add_argument("--limit", type=int, default=100)
    pre_bet_parser = subparsers.add_parser("pre-bet-run", help="Run the full pre-bet gate, board, staking, and optional paper placement.")
    pre_bet_parser.add_argument("--bankroll", type=float, required=True)
    pre_bet_parser.add_argument("--limit", type=int, default=50)
    pre_bet_parser.add_argument("--place-paper", action="store_true")
    pre_bet_parser.add_argument("--require-live", action="store_true")
    production_parser = subparsers.add_parser("production-run", help="Run the full live production operator chain.")
    production_parser.add_argument("--bankroll", type=float, required=True)
    production_parser.add_argument("--limit", type=int, default=50)
    production_parser.add_argument("--place-paper", action="store_true")
    production_parser.add_argument("--skip-sync", action="store_true")
    production_parser.add_argument("--date-from")
    production_parser.add_argument("--date-to")
    subparsers.add_parser("data-quality", help="Run a local pre-bet data-quality audit.")

    match_parser = subparsers.add_parser("match", help="Show a match by canonical match ID.")
    match_parser.add_argument("match_id")

    prediction_parser = subparsers.add_parser("prediction", help="Show prediction by match ID.")
    prediction_parser.add_argument("match_id")

    matchup_parser = subparsers.add_parser("predict-matchup", help="Predict an arbitrary matchup from stored team history.")
    matchup_parser.add_argument("--home", required=True)
    matchup_parser.add_argument("--away", required=True)
    matchup_parser.add_argument("--kickoff-utc")
    matchup_parser.add_argument("--odds-home", type=float)
    matchup_parser.add_argument("--odds-draw", type=float)
    matchup_parser.add_argument("--odds-away", type=float)

    poisson_parser = subparsers.add_parser(
        "predict-poisson",
        help="Compatibility command for the future Poisson model surface.",
    )
    poisson_parser.add_argument("--home", required=True)
    poisson_parser.add_argument("--away", required=True)
    poisson_parser.add_argument("--date")

    benchmark_parser = subparsers.add_parser(
        "benchmark-educational",
        help="Compatibility command for the future educational benchmark suite.",
    )
    benchmark_parser.add_argument("--market", default="1X2")
    benchmark_parser.add_argument("--as-of")
    subparsers.add_parser(
        "performance-report",
        help="Build a historical walk-forward report for 1X2, over/under 2.5, and GG/NG.",
    )
    optimizer_parser = subparsers.add_parser(
        "optimize-ensemble",
        help="Run epoch-based research optimization for bluebook ensemble weights.",
    )
    optimizer_parser.add_argument("--epochs", type=int, default=100)
    optimizer_parser.add_argument("--markets", default="1X2,OU_2_5,BTTS")
    optimizer_parser.add_argument(
        "--season-ids",
        default="season:2023-2024,season:2024-2025,season:2025-2026",
    )
    optimizer_parser.add_argument("--competition-id", default="competition:eng:premier-league")
    optimizer_parser.add_argument("--min-train-matches", type=int, default=120)
    optimizer_parser.add_argument("--seed", type=int, default=11)
    optimizer_parser.add_argument("--max-test-matches", type=int)
    lab_parser = subparsers.add_parser(
        "experiment-1x2-lab",
        help="Run the isolated experimental 1X2 Strategy Lab without changing production picks.",
    )
    lab_parser.add_argument(
        "--season-ids",
        default="season:2023-2024,season:2024-2025,season:2025-2026",
    )
    lab_parser.add_argument("--competition-id", default="competition:eng:premier-league")
    lab_parser.add_argument("--min-train-matches", type=int, default=120)
    lab_parser.add_argument("--max-test-matches", type=int)
    meta_stack_parser = subparsers.add_parser(
        "experiment-1x2-meta-stack",
        help="Run the isolated 1X2 Meta-Stack research scenario without changing production picks.",
    )
    meta_stack_parser.add_argument(
        "--season-ids",
        default="season:2023-2024,season:2024-2025,season:2025-2026",
    )
    meta_stack_parser.add_argument("--competition-id", default="competition:eng:premier-league")
    meta_stack_parser.add_argument("--min-train-matches", type=int, default=120)
    meta_stack_parser.add_argument("--max-test-matches", type=int)

    subparsers.add_parser("ingest-sample", help="Compatibility command for sample ingestion.")
    ingest_fd_parser = subparsers.add_parser(
        "ingest-football-data",
        help="Download and ingest one football-data.co.uk historical CSV.",
    )
    ingest_fd_parser.add_argument("--season-code", required=True, help="football-data.co.uk code, e.g. 2425")
    ingest_fd_parser.add_argument("--season-label", required=True, help="Canonical label, e.g. 2024-2025")
    ingest_fd_parser.add_argument("--league-code", required=True, help="football-data.co.uk league code, e.g. E0")
    ingest_fd_parser.add_argument("--country-code", default="eng", help="Fallback country code for team IDs")
    ingest_batch_parser = subparsers.add_parser(
        "ingest-football-data-batch",
        help="Download and ingest several football-data.co.uk league CSVs for one season.",
    )
    ingest_batch_parser.add_argument("--season-code", required=True)
    ingest_batch_parser.add_argument("--season-label", required=True)
    ingest_batch_parser.add_argument("--league-codes", required=True, help="Comma-separated codes, e.g. E0,SP1,D1")
    ingest_batch_parser.add_argument("--country-code", default="eng")

    subparsers.add_parser("init-db", help="Initialize the local SQLite schema.")
    subparsers.add_parser("train-baseline", help="Compatibility command for baseline training.")
    subparsers.add_parser("backtest-baseline", help="Compatibility command for baseline backtests.")
    review_parser = subparsers.add_parser("review", help="Generate a post-match review label.")
    review_parser.add_argument("match_id")
    xg_parser = subparsers.add_parser(
        "xg-statsbomb-events",
        help="Fetch StatsBomb Open Data events for one match and produce shot-level xG.",
    )
    xg_parser.add_argument("--match-id", required=True)
    subparsers.add_parser(
        "statsbomb-open-competitions",
        help="Fetch the free StatsBomb Open Data competition catalog from GitHub.",
    )
    statsbomb_matches_parser = subparsers.add_parser(
        "statsbomb-open-matches",
        help="Fetch the free StatsBomb Open Data match catalog for one competition/season.",
    )
    statsbomb_matches_parser.add_argument("--competition-id", required=True)
    statsbomb_matches_parser.add_argument("--season-id", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    if argv is not None and any(arg in {"-h", "--help"} for arg in argv):
        parser.print_help()
        return 0

    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "health":
        _print_json(service.health())
    elif args.command == "provider-readiness":
        _print_json(service.provider_readiness())
    elif args.command == "live-freshness":
        _print_json(service.live_freshness())
    elif args.command == "production-readiness":
        _print_json(service.production_readiness())
    elif args.command == "production-backup":
        _print_json(service.production_backup())
    elif args.command == "production-backup-verify":
        _print_json(service.verify_backup(backup_path=args.backup_path))
    elif args.command == "signal-digest":
        _print_json(service.signal_digest())
    elif args.command == "live-sync":
        _print_json(
            service.live_sync(
                competition_code=args.competition_code,
                sport_key=args.sport_key,
                date_from=args.date_from,
                date_to=args.date_to,
            )
        )
    elif args.command == "sync-live-fixtures":
        _print_json(
            service.sync_football_data_org_fixtures(
                competition_code=args.competition_code,
                date_from=args.date_from,
                date_to=args.date_to,
            )
        )
    elif args.command == "sync-live-odds":
        _print_json(service.sync_odds(sport_key=args.sport_key, regions=args.regions, markets=args.markets))
    elif args.command == "odds-history":
        _print_json(service.odds_history(limit=args.limit))
    elif args.command == "predict-live-odds":
        _print_json(service.predict_live_odds(limit=args.limit))
    elif args.command == "sync-api-football-fixtures":
        _print_json(
            service.sync_api_football_fixtures(
                league=args.league,
                season=args.season,
                next_count=args.next_count,
            )
        )
    elif args.command == "matches-today":
        _print_json(service.matches_today())
    elif args.command == "matches-upcoming":
        _print_json(service.matches_upcoming())
    elif args.command == "matches-stored":
        _print_json(service.stored_matches())
    elif args.command == "teams":
        _print_json(service.teams(args.search))
    elif args.command == "team-identity-report":
        _print_json(service.team_identity_report(search=args.search, limit=args.limit))
    elif args.command == "league-personality":
        _print_json(service.league_personality())
    elif args.command == "model-health":
        _print_json(service.model_health())
    elif args.command == "prediction-history":
        _print_json(service.prediction_history(args.limit))
    elif args.command == "review-history":
        _print_json(service.review_history(args.limit))
    elif args.command == "signal-board":
        _print_json(service.signal_board(args.limit))
    elif args.command == "staking-plan":
        _print_json(
            service.staking_plan(
                bankroll=args.bankroll,
                limit=args.limit,
                kelly_multiplier=args.kelly_multiplier,
                max_stake_fraction=args.max_stake_fraction,
            )
        )
    elif args.command == "paper-bets-place":
        _print_json(service.place_paper_bets_from_plan(bankroll=args.bankroll, limit=args.limit))
    elif args.command == "paper-bets":
        _print_json(service.paper_bets(status=args.status, limit=args.limit))
    elif args.command == "paper-bets-settle":
        _print_json(service.settle_paper_bets(limit=args.limit))
    elif args.command == "pre-bet-run":
        _print_json(
            service.pre_bet_run(
                bankroll=args.bankroll,
                limit=args.limit,
                place_paper=args.place_paper,
                require_live=args.require_live,
            )
        )
    elif args.command == "production-run":
        _print_json(
            service.production_run(
                bankroll=args.bankroll,
                limit=args.limit,
                place_paper=args.place_paper,
                sync_first=not args.skip_sync,
                date_from=args.date_from,
                date_to=args.date_to,
            )
        )
    elif args.command == "data-quality":
        _print_json(service.data_quality_audit())
    elif args.command == "match":
        _print_json(service.match_detail(args.match_id))
    elif args.command == "prediction":
        _print_json(service.prediction(args.match_id))
    elif args.command == "predict-matchup":
        _print_json(
            service.predict_matchup(
                home=args.home,
                away=args.away,
                kickoff_utc=args.kickoff_utc,
                odds_home=args.odds_home,
                odds_draw=args.odds_draw,
                odds_away=args.odds_away,
            )
        )
    elif args.command == "predict-poisson":
        _print_json(service.prediction("sample-match-1") | {"requested_home": args.home, "requested_away": args.away})
    elif args.command == "benchmark-educational":
        _print_json(service.educational_benchmark(args.market) | {"as_of": args.as_of})
    elif args.command == "performance-report":
        _print_json(service.performance_report())
    elif args.command == "optimize-ensemble":
        _print_json(
            service.ensemble_optimizer(
                epochs=args.epochs,
                markets=[market.strip() for market in args.markets.split(",") if market.strip()],
                season_ids=[season.strip() for season in args.season_ids.split(",") if season.strip()],
                competition_id=args.competition_id,
                min_train_matches=args.min_train_matches,
                seed=args.seed,
                max_test_matches=args.max_test_matches,
            )
        )
    elif args.command == "experiment-1x2-lab":
        _print_json(
            service.one_x_two_strategy_lab(
                season_ids=[season.strip() for season in args.season_ids.split(",") if season.strip()],
                competition_id=args.competition_id,
                min_train_matches=args.min_train_matches,
                max_test_matches=args.max_test_matches,
            )
        )
    elif args.command == "experiment-1x2-meta-stack":
        _print_json(
            service.one_x_two_meta_stack(
                season_ids=[season.strip() for season in args.season_ids.split(",") if season.strip()],
                competition_id=args.competition_id,
                min_train_matches=args.min_train_matches,
                max_test_matches=args.max_test_matches,
            )
        )
    elif args.command == "init-db":
        _print_json(service.init_db())
    elif args.command == "ingest-football-data":
        _print_json(
            service.ingest_football_data(
                season_code=args.season_code,
                season_label=args.season_label,
                league_code=args.league_code,
                country_code=args.country_code,
            )
        )
    elif args.command == "ingest-football-data-batch":
        _print_json(
            service.ingest_football_data_batch(
                season_code=args.season_code,
                season_label=args.season_label,
                league_codes=[code.strip() for code in args.league_codes.split(",") if code.strip()],
                country_code=args.country_code,
            )
        )
    elif args.command == "review":
        _print_json(service.review(args.match_id))
    elif args.command == "xg-statsbomb-events":
        _print_json(service.statsbomb_xg_events(args.match_id))
    elif args.command == "statsbomb-open-competitions":
        _print_json(service.statsbomb_open_competitions())
    elif args.command == "statsbomb-open-matches":
        _print_json(
            service.statsbomb_open_matches(
                competition_id=args.competition_id,
                season_id=args.season_id,
            )
        )
    elif args.command in {"ingest-sample", "train-baseline", "backtest-baseline"}:
        if args.command == "ingest-sample":
            _print_json(service.ingest_sample())
        elif args.command == "train-baseline":
            _print_json(service.train_baseline())
        else:
            _print_json(service.backtest_baseline())
    else:
        parser.error(f"Unknown command: {args.command}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
