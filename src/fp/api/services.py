"""API-facing service adapters for the local offline Signal XI bot."""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import tempfile
import zipfile
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from io import StringIO
from math import log
from pathlib import Path
from statistics import mean
from typing import Any

from fp import __version__
from fp.api.contracts import (
    MatchSummary,
    ModelHealthResponse,
    PredictionResponse,
    ReviewResponse,
    ServiceState,
    UpstreamStatus,
    today_iso,
)
from fp.backtest.educational_benchmarks import run_educational_benchmark
from fp.backtest.ensemble_optimizer import (
    DEFAULT_COMPETITION_ID,
    DEFAULT_SEASON_IDS,
    _outcome_for_market,
    optimize_bluebook_ensemble,
)
from fp.backtest.one_x_two_lab import EXPERIMENT_ARTIFACT, run_one_x_two_strategy_lab
from fp.backtest.one_x_two_meta_stack import (
    META_STACK_ACCEPTED_CSV,
    META_STACK_ARTIFACT,
    META_STACK_BASELINE_CSV,
    META_STACK_CALIBRATION_CSV,
    META_STACK_REJECTED_CSV,
    META_STACK_SUMMARY,
    render_meta_stack_summary,
    run_one_x_two_meta_stack,
)
from fp.canonical.ids import canonical_match_id, canonical_season_id, normalize_name
from fp.canonical.schemas import CanonicalMatch
from fp.canonical.team_identity import resolve_team_identity
from fp.data_sources.api_football import ApiFootballAdapter
from fp.data_sources.base import NORMALIZATION, ProviderError, ProviderSnapshot
from fp.data_sources.football_data_co_uk import fetch_csv_snapshot
from fp.data_sources.football_data_org import FootballDataOrgAdapter
from fp.data_sources.live_normalizers import api_football_fixtures_to_canonical, football_data_org_matches_to_canonical
from fp.data_sources.odds_normalizers import odds_api_events_to_normalized
from fp.data_sources.odds_api import TheOddsApiAdapter
from fp.data_sources.statsbomb_open_data import (
    fetch_competitions_snapshot,
    fetch_events_snapshot,
    fetch_matches_snapshot,
    shots_to_rows,
)
from fp.explain.engine import ExplanationInput, build_explanation
from fp.models.bluebook_ensemble import BluebookMarketEnsemble
from fp.models.elo import EloEngine
from fp.models.market import clean_market_probabilities
from fp.models.dixon_coles import DixonColesGoalModel
from fp.models.ml_outcome import MLOutcomeModel
from fp.models.poisson import PoissonGoalModel
from fp.models.xg import ShotXGModel
from fp.review.post_match import PostMatchFacts, review_prediction
from fp.risk.staking import fractional_kelly_stake
from fp.risk.uncertainty import UncertaintyInput, compute_uncertainty_buffer, conservative_probability
from fp.risk.value import decide_value
from fp.sample_data import sample_matches, sample_training_rows
from fp.storage.artifacts import ArtifactStore
from fp.storage.sqlite_store import SQLiteStore


class ProductReadService:
    """Read-only facade for product API and CLI surfaces."""

    def __init__(self) -> None:
        self.matches = sample_matches()
        self.training_rows = sample_training_rows()
        self.store = ArtifactStore()
        self.db = SQLiteStore()

    def health(self) -> dict:
        payload = asdict(
            ServiceState.current(
                version=__version__,
                upstream_status={
                    "fixtures": UpstreamStatus.READY,
                    "predictions": UpstreamStatus.READY,
                    "reviews": UpstreamStatus.READY,
                },
            )
        )
        payload["app"] = "Signal XI"
        payload["database_counts"] = self.db.counts()
        payload["live_ready"] = self.store.settings.live_ready
        payload["api_auth_configured"] = bool(self.store.settings.signal_xi_api_key)
        return payload

    def provider_readiness(self) -> dict:
        settings = self.store.settings
        providers = [
            {
                "provider": "football-data.org",
                "env_var": "FOOTBALL_DATA_ORG_API_KEY",
                "configured": bool(settings.football_data_org_api_key),
                "role": "current fixtures, schedules, standings",
            },
            {
                "provider": "the-odds-api",
                "env_var": "THE_ODDS_API_KEY",
                "configured": bool(settings.the_odds_api_key),
                "role": "current bookmaker odds",
            },
            {
                "provider": "api-football",
                "env_var": "API_FOOTBALL_KEY",
                "configured": bool(settings.api_football_key),
                "role": "optional lineups, injuries, and broader fixture coverage",
            },
        ]
        for provider in providers:
            provider["status"] = "READY" if provider["configured"] else "BLOCKED_CONFIG"
        required_ready = all(provider["configured"] for provider in providers[:2])
        return {
            "run_status": "READY" if required_ready else "BLOCKED_CONFIG",
            "providers": providers,
            "required_for_live_pre_bet": ["football-data.org", "the-odds-api"],
            "optional_for_live_pre_bet": ["api-football"],
            "data_status": UpstreamStatus.READY.value,
        }

    def live_freshness(self) -> dict:
        settings = self.store.settings
        checks = {
            "live_sync": _artifact_freshness(
                self.store.report_dir / "live_sync" / "latest.json",
                timestamp_paths=(("generated_at",),),
                max_age_minutes=settings.max_live_fixture_age_minutes,
            ),
            "fixtures": _artifact_freshness(
                self.store.report_dir / "live_sync" / "latest.json",
                timestamp_paths=(("results", "fixtures", "snapshot", "fetched_at"),),
                max_age_minutes=settings.max_live_fixture_age_minutes,
            ),
            "odds": _artifact_freshness(
                self.store.report_dir / "live_odds" / "latest.json",
                timestamp_paths=(("fetched_at",), ("generated_at",)),
                max_age_minutes=settings.max_live_odds_age_minutes,
            ),
        }
        blocking = [
            {"check": name, "status": check["status"], "reason": check["reason"]}
            for name, check in checks.items()
            if check["status"] != "FRESH"
        ]
        payload = {
            "run_status": "READY" if not blocking else "BLOCKED_DATA_STALE",
            "checks": checks,
            "blocking": blocking,
            "data_status": UpstreamStatus.READY.value if not blocking else UpstreamStatus.UNAVAILABLE.value,
        }
        path = self.store.write_report("live_freshness/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def odds_history(self, limit: int = 100) -> dict:
        rows = self.db.list_odds_snapshots(limit=limit)
        return {
            "run_status": UpstreamStatus.READY.value,
            "count": len(rows),
            "odds_snapshots": rows,
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value,
        }

    def production_readiness(self) -> dict:
        settings = self.store.settings
        provider = self.provider_readiness()
        freshness = self.live_freshness()
        audit = self.data_quality_audit()
        latest_run = _latest_artifact_summary(
            self.store.report_dir / "production_run" / "latest.json",
            timestamp_paths=(("generated_at",),),
        )

        checks = [
            {
                "check": "required_live_providers",
                "status": "READY" if provider["run_status"] == "READY" else "BLOCKED",
                "summary": provider["run_status"],
                "required": provider["required_for_live_pre_bet"],
            },
            {
                "check": "live_freshness",
                "status": "READY" if freshness["run_status"] == "READY" else "BLOCKED",
                "summary": freshness["run_status"],
                "blocking": freshness["blocking"],
            },
            {
                "check": "data_quality",
                "status": "BLOCKED"
                if audit.get("production_scope_status") == "BLOCKED"
                else audit.get("production_scope_status", audit["run_status"]),
                "summary": audit.get("production_scope_status", audit["run_status"]),
                "warnings": audit.get("scopes", {})
                .get("live_pre_bet_quality", {})
                .get("warnings", audit["warnings"]),
                "blocks": audit.get("scopes", {}).get("live_pre_bet_quality", {}).get("blocks", audit["blocks"]),
            },
            _api_auth_check(settings.app_env, bool(settings.signal_xi_api_key)),
            {
                "check": "latest_production_run",
                "status": latest_run["status"],
                "summary": latest_run["summary"],
                "artifact_path": latest_run["artifact_path"],
                "generated_at": latest_run["generated_at"],
            },
        ]

        blocks = [
            f"{check['check']}: {check['summary']}"
            for check in checks
            if check["status"] == "BLOCKED"
        ]
        warnings = [
            f"{check['check']}: {check['summary']}"
            for check in checks
            if check["status"] in {"WARN", "MISSING"}
        ]
        run_status = "BLOCKED" if blocks else "WARN" if warnings else "READY"
        payload = {
            "run_status": run_status,
            "generated_at": datetime.now(UTC).isoformat(),
            "app_env": settings.app_env,
            "checks": checks,
            "warnings": warnings,
            "blocks": blocks,
            "database_counts": self.db.counts(),
            "artifacts": {
                "live_freshness": freshness["artifact_path"],
                "data_quality": audit["artifact_path"],
                "latest_production_run": latest_run["artifact_path"],
            },
            "data_status": UpstreamStatus.READY.value if not blocks else UpstreamStatus.UNAVAILABLE.value,
        }
        artifact_path = self.store.report_dir / "production_readiness" / "latest.json"
        payload["artifact_path"] = str(artifact_path)
        self.store.write_report("production_readiness/latest.json", payload)
        return payload

    def production_backup(self) -> dict:
        generated_at = datetime.now(UTC)
        backup_dir = self.store.report_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_id = generated_at.strftime("%Y%m%dT%H%M%SZ")
        backup_path = backup_dir / f"signal_xi_backup_{backup_id}.zip"

        included_files: list[str] = []
        manifest_files: list[dict] = []
        skipped_files: list[str] = []
        with zipfile.ZipFile(backup_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for root in (self.store.data_dir, self.store.report_dir):
                if not root.exists():
                    skipped_files.append(str(root))
                    continue
                for path in sorted(root.rglob("*")):
                    if not path.is_file():
                        continue
                    if backup_dir in path.parents:
                        continue
                    if path.name.lower() == ".env":
                        skipped_files.append(str(path))
                        continue
                    archive_name = path.relative_to(root.parent).as_posix()
                    archive.write(path, archive_name)
                    included_files.append(archive_name)
                    manifest_files.append(
                        {
                            "path": archive_name,
                            "size_bytes": path.stat().st_size,
                            "sha256": _sha256_file(path),
                            "modified_at": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
                            "artifact_type": archive_name.split("/", 1)[0],
                        }
                    )
            manifest_payload = {
                "schema_version": 1,
                "app_name": "Signal XI",
                "app_version": __version__,
                "backup_id": backup_id,
                "generated_at": generated_at.isoformat(),
                "root_map": {"data": str(self.store.data_dir), "reports": str(self.store.report_dir)},
                "file_count": len(manifest_files),
                "total_size_bytes": sum(int(row["size_bytes"]) for row in manifest_files),
                "files": manifest_files,
            }
            manifest_bytes = json.dumps(manifest_payload, indent=2, sort_keys=True).encode("utf-8")
            archive.writestr("backup_manifest.json", manifest_bytes)

        payload = {
            "run_status": "READY",
            "generated_at": generated_at.isoformat(),
            "backup_path": str(backup_path),
            "included_file_count": len(included_files),
            "included_files": included_files,
            "manifest_archive_path": "backup_manifest.json",
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "skipped_files": skipped_files,
            "notes": [
                "Backup includes local data and report artifacts.",
                "Secrets are not included; keep .env managed separately.",
                "Backup includes backup_manifest.json with SHA-256 checksums for every archived file.",
            ],
            "data_status": UpstreamStatus.READY.value,
        }
        artifact_path = self.store.report_dir / "backups" / "latest.json"
        manifest_artifact_path = self.store.report_dir / "backups" / "latest_manifest.json"
        payload["artifact_path"] = str(artifact_path)
        payload["manifest_artifact_path"] = str(manifest_artifact_path)
        self.store.write_report("backups/latest.json", payload)
        self.store.write_report("backups/latest_manifest.json", manifest_payload)
        return payload

    def verify_backup(self, backup_path: str | None = None) -> dict:
        latest = _read_json_if_exists(self.store.report_dir / "backups" / "latest.json")
        resolved = Path(backup_path or (latest or {}).get("backup_path", ""))
        errors: list[str] = []
        verified_files: list[dict] = []
        dry_restore: dict | None = None
        if not str(resolved):
            errors.append("No backup path supplied and reports/backups/latest.json has no backup_path.")
        elif not resolved.exists():
            errors.append(f"Backup path does not exist: {resolved}")
        if errors:
            payload = _backup_verify_payload(resolved, errors, verified_files)
            payload["artifact_path"] = str(self.store.report_dir / "backups" / "verify_latest.json")
            self.store.write_report("backups/verify_latest.json", payload)
            return payload
        try:
            with zipfile.ZipFile(resolved) as archive:
                corrupt = archive.testzip()
                if corrupt:
                    errors.append(f"Zip integrity check failed at member: {corrupt}")
                names = set(archive.namelist())
                if "backup_manifest.json" not in names:
                    errors.append("Backup is missing backup_manifest.json.")
                else:
                    manifest_bytes = archive.read("backup_manifest.json")
                    manifest = json.loads(manifest_bytes.decode("utf-8"))
                    latest_backup_path = (latest or {}).get("backup_path")
                    expected_manifest_sha = (
                        (latest or {}).get("manifest_sha256")
                        if latest_backup_path and Path(str(latest_backup_path)) == resolved
                        else None
                    )
                    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
                    if expected_manifest_sha and manifest_sha != expected_manifest_sha:
                        errors.append("Embedded manifest checksum does not match latest backup metadata.")
                    manifest_files = _valid_manifest_rows(manifest, errors)
                    manifest_members = {str(row["path"]) for row in manifest_files}
                    extra_members = sorted(names - manifest_members - {"backup_manifest.json"})
                    if extra_members:
                        errors.append(f"Zip contains unmanifested members: {', '.join(extra_members[:5])}.")
                    with tempfile.TemporaryDirectory(prefix="signal_xi_backup_verify_") as temp_dir:
                        restore_root = Path(temp_dir)
                        for row in manifest_files:
                            member = str(row["path"])
                            safe_parts = _safe_backup_member_parts(member, errors)
                            if safe_parts is None:
                                continue
                            if member not in names:
                                errors.append(f"Manifest member missing from zip: {member}")
                                continue
                            data = archive.read(member)
                            digest = hashlib.sha256(data).hexdigest()
                            if digest != row["sha256"]:
                                errors.append(f"Checksum mismatch for {member}.")
                            if len(data) != int(row["size_bytes"]):
                                errors.append(f"Size mismatch for {member}.")
                            target = restore_root.joinpath(*safe_parts)
                            target.parent.mkdir(parents=True, exist_ok=True)
                            target.write_bytes(data)
                            verified_files.append(
                                {
                                    "path": member,
                                    "size_bytes": len(data),
                                    "sha256": digest,
                                }
                            )
                        dry_restore = _dry_restore_summary(restore_root)
        except (OSError, zipfile.BadZipFile, json.JSONDecodeError) as exc:
            errors.append(f"Backup verification failed: {exc}")
        payload = _backup_verify_payload(resolved, errors, verified_files, dry_restore=dry_restore)
        payload["artifact_path"] = str(self.store.report_dir / "backups" / "verify_latest.json")
        self.store.write_report("backups/verify_latest.json", payload)
        return payload

    def signal_digest(self) -> dict:
        production = _read_json_if_exists(self.store.report_dir / "production_run" / "latest.json")
        board = _read_json_if_exists(self.store.report_dir / "signal_board" / "latest.json")
        staking = _read_json_if_exists(self.store.report_dir / "staking" / "latest.json")
        readiness = _read_json_if_exists(self.store.report_dir / "production_readiness" / "latest.json")
        if production is None:
            production = self.production_run(bankroll=1000, limit=20, place_paper=False, sync_first=False)
        if board is None:
            board = self.signal_board(limit=20)
        if staking is None:
            staking = self.staking_plan(bankroll=1000, limit=20)
        if readiness is None:
            readiness = self.production_readiness()

        value_candidates = [_with_match_context(self.db, row) for row in board.get("value_candidates", [])]
        decisions = [_with_match_context(self.db, row) for row in staking.get("decisions", [])]
        decisions_by_match = {str(decision.get("canonical_match_id")): decision for decision in decisions}
        all_games = []
        for row in [*value_candidates, *board.get("no_signal_or_watch", [])]:
            item = _with_match_context(self.db, row)
            decision = decisions_by_match.get(str(row.get("canonical_match_id")))
            item["is_value_candidate"] = "VALUE" in str(row.get("recommendation_flag"))
            item["stake_amount"] = None if decision is None else decision.get("stake_amount")
            item["decimal_odds"] = None if decision is None else decision.get("decimal_odds")
            item["selection_label"] = _selection_label(item, item.get("top_selection"))
            item["value_selection_label"] = _selection_label(item, item.get("value_selection"))
            all_games.append(item)
        reviewed_since = (datetime.now(UTC) - timedelta(days=7)).replace(microsecond=0).isoformat()
        previous_7_days = self.db.paper_bet_summary_since(reviewed_since)
        payload = {
            "run_status": UpstreamStatus.READY.value,
            "generated_at": datetime.now(UTC).isoformat(),
            "production_status": production.get("run_status"),
            "readiness_status": readiness.get("run_status"),
            "board_counts": board.get("counts", {}),
            "staking": {
                "total_stake": staking.get("total_stake", 0.0),
                "total_exposure_fraction": staking.get("total_exposure_fraction", 0.0),
                "decision_count": len(decisions),
            },
            "paper_settlement": production.get("paper_settlement"),
            "paper_bets": (production.get("pre_bet") or {}).get("paper_bets"),
            "previous_7_days": {
                "reviewed_since": reviewed_since,
                "paper_roi": previous_7_days,
            },
            "value_candidates": value_candidates,
            "staking_decisions": decisions,
            "all_games": all_games,
            "no_signal_count": len(board.get("no_signal_or_watch", [])),
            "source_artifacts": {
                "production_run": str(self.store.report_dir / "production_run" / "latest.json"),
                "signal_board": str(self.store.report_dir / "signal_board" / "latest.json"),
                "staking": str(self.store.report_dir / "staking" / "latest.json"),
                "production_readiness": str(self.store.report_dir / "production_readiness" / "latest.json"),
            },
            "data_status": UpstreamStatus.READY.value,
        }
        json_path = self.store.report_dir / "signal_digest" / "latest.json"
        md_path = self.store.report_dir / "signal_digest" / "latest.md"
        payload["artifact_path"] = str(json_path)
        payload["markdown_artifact_path"] = str(md_path)
        self.store.write_report("signal_digest/latest.json", payload)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(_signal_digest_markdown(payload), encoding="utf-8")
        return payload

    def matches_today(self) -> dict:
        return {
            "date": today_iso(),
            "matches": [self._match_summary(match) for match in self.matches if match.status == "SCHEDULED"],
            "data_status": UpstreamStatus.READY.value,
            "notes": ["Using built-in offline sample fixtures until provider adapters are configured."],
        }

    def matches_upcoming(self) -> dict:
        return {
            "matches": [self._match_summary(match) for match in self.matches if match.status == "SCHEDULED"],
            "data_status": UpstreamStatus.READY.value,
            "notes": ["Using built-in offline sample fixtures until provider adapters are configured."],
        }

    def stored_matches(self) -> dict:
        rows = self.db.list_matches()
        return {
            "matches": rows,
            "count": len(rows),
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value,
        }

    def teams(self, search: str | None = None) -> dict:
        rows = self.db.list_teams(search=search)
        return {
            "teams": rows,
            "count": len(rows),
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value,
        }

    def team_identity_report(self, search: str | None = None, limit: int = 100) -> dict:
        report = self.db.team_identity_report(limit=10000)
        teams = report["teams"]
        duplicates = report["duplicate_alias_groups"]
        if search:
            search_identity = resolve_team_identity(search, provider="search")
            search_key = normalize_name(search)
            teams = [
                row
                for row in teams
                if row["team_id"] == search_identity.canonical_team_id
                or search_key in normalize_name(" ".join([row["team_name"], *row.get("aliases", [])]))
            ]
            duplicates = [
                row
                for row in duplicates
                if row["team_id"] == search_identity.canonical_team_id
                or search_key in normalize_name(" ".join([row["team_name"], *row.get("aliases", [])]))
            ]
        payload = {
            "run_status": UpstreamStatus.READY.value,
            "generated_at": datetime.now(UTC).isoformat(),
            "search": search,
            "canonical_team_count": report["canonical_team_count"],
            "alias_count": report["alias_count"],
            "verified_alias_count": report["verified_alias_count"],
            "teams": teams[:limit],
            "duplicate_alias_groups": duplicates[:limit],
            "database_path": str(self.db.path),
            "notes": [
                "Provider team names are resolved into one canonical team identity before training and prediction.",
                "Aliases keep names such as Man United, Man Utd, and Manchester United FC on the same team ID.",
            ],
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("team_identity/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def match_detail(self, match_id: str) -> dict:
        match = self._find_match(match_id)
        if match is None:
            return asdict(
                MatchSummary(match_id, "UNKNOWN", "UNKNOWN", None, None, "sample", UpstreamStatus.UNAVAILABLE.value)
            )
        return self._match_summary(match)

    def prediction(self, match_id: str) -> dict:
        match = self._find_match(match_id)
        if match is None:
            return {
                "canonical_match_id": match_id,
                "recommendation_flag": "NO_SIGNAL",
                "probabilities": {},
                "explanation": {"no_signal_reasons": ["MATCH_NOT_FOUND"]},
                "model_status": UpstreamStatus.UNAVAILABLE.value,
                "data_status": UpstreamStatus.UNAVAILABLE.value,
            }
        return self._prediction_for_match(match, persist=True)

    def predict_matchup(
        self,
        home: str,
        away: str,
        kickoff_utc: str | None = None,
        odds_home: float | None = None,
        odds_draw: float | None = None,
        odds_away: float | None = None,
    ) -> dict:
        home_team = self._resolve_team(home)
        away_team = self._resolve_team(away)
        kickoff = datetime.fromisoformat(kickoff_utc) if kickoff_utc else datetime.now(UTC)
        if kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=UTC)
        odds = {
            key: value
            for key, value in {"home": odds_home, "draw": odds_draw, "away": odds_away}.items()
            if value is not None
        }
        competition_id = "competition:custom:signal-xi"
        season_id = canonical_season_id(f"custom-{kickoff.date().isoformat()}")
        match = CanonicalMatch(
            canonical_match_id=canonical_match_id(
                competition_id,
                season_id,
                kickoff,
                str(home_team["team_id"]),
                str(away_team["team_id"]),
            ),
            competition_id=competition_id,
            season_id=season_id,
            kickoff_utc=kickoff,
            home_team_id=str(home_team["team_id"]),
            away_team_id=str(away_team["team_id"]),
            home_team_name=str(home_team["team_name"]),
            away_team_name=str(away_team["team_name"]),
            home_goals=None,
            away_goals=None,
            status="SCHEDULED",
            source_system="custom-matchup",
            source_match_id=f"custom:{home}:{away}:{kickoff.isoformat()}",
            odds=odds,
        )
        payload = self._prediction_for_match(match, persist=True)
        payload["requested_matchup"] = {"home": home, "away": away}
        payload["resolved_matchup"] = {
            "home_team_id": match.home_team_id,
            "home_team_name": match.home_team_name,
            "away_team_id": match.away_team_id,
            "away_team_name": match.away_team_name,
        }
        return payload

    def _prediction_for_match(self, match: CanonicalMatch, persist: bool) -> dict:
        training_rows = self._training_rows()
        bluebook = BluebookMarketEnsemble().fit(training_rows).predict(
            {
                "competition_id": match.competition_id,
                "season_id": match.season_id,
                "kickoff_utc": match.kickoff_utc,
                "home_team_id": match.home_team_id,
                "away_team_id": match.away_team_id,
            }
        )
        poisson_prediction = bluebook.poisson_prediction
        primary_market = bluebook.markets["1X2"]
        probabilities = primary_market.probabilities
        raw_market = {
            "HOME": match.odds.get("home", 1.92),
            "DRAW": match.odds.get("draw", 3.55),
            "AWAY": match.odds.get("away", 4.4),
        }
        market = clean_market_probabilities(raw_market)
        buffer = compute_uncertainty_buffer(
            UncertaintyInput(model_disagreement=primary_market.disagreement, missing_current_odds=not bool(match.odds))
        )
        top_selection = max(probabilities, key=probabilities.get)
        p_home_conservative = conservative_probability(probabilities["HOME"], buffer)
        home_edge = p_home_conservative - market["HOME"]
        value = decide_value(
            probabilities[top_selection],
            market[top_selection],
            decimal_odds=raw_market[top_selection],
            uncertainty_buffer=buffer,
        )
        one_x_two_picker = _production_1x2_meta_stack_signal(
            probabilities=probabilities,
            market_probabilities=dict(market.items()),
            raw_market_odds=raw_market,
            market_payload=primary_market.as_dict(),
            missing_current_odds=not bool(match.odds),
        )
        final_recommendation = value.recommendation.value
        final_reasons = list(value.reasons)
        if one_x_two_picker["decision"] == "NO_SIGNAL":
            final_recommendation = "NO_SIGNAL"
            final_reasons = [f"1X2 meta-stack gate rejected: {one_x_two_picker['rejection_reason']}"]
        elif float(one_x_two_picker["ev_vs_available_odds"]) >= 0.08:
            final_recommendation = "HIGH_VALUE_CANDIDATE"
            final_reasons = ["1X2 meta-stack production picker accepted a high-EV signal."]
        else:
            final_recommendation = "VALUE_CANDIDATE"
            final_reasons = ["1X2 meta-stack production picker accepted a value signal."]
        explanation_obj = build_explanation(
            ExplanationInput(
                recommendation=final_recommendation,
                model_probability=probabilities[top_selection],
                market_probability=market[top_selection],
                edge=one_x_two_picker["edge_vs_clean_market"],
                uncertainty_buffer=buffer,
                expected_home_goals=poisson_prediction.expected_home_goals,
                expected_away_goals=poisson_prediction.expected_away_goals,
                missing_data=_prediction_missing_data(match, bluebook.as_dict()),
                caution_notes=final_reasons,
            )
        )
        explanation = explanation_obj.as_dict()
        explanation["no_signal_reasons"] = (
            [] if "VALUE" in final_recommendation else [str(one_x_two_picker["rejection_reason"])]
        )
        prediction = PredictionResponse(
            canonical_match_id=match.canonical_match_id,
            recommendation_flag=final_recommendation,
            probabilities={key: round(probability, 6) for key, probability in probabilities.items()},
            explanation=explanation,
            model_status=UpstreamStatus.READY.value,
            data_status=UpstreamStatus.READY.value,
        )
        payload = asdict(prediction)
        payload.update(
            {
                "home_expected_goals": round(poisson_prediction.expected_home_goals, 4),
                "away_expected_goals": round(poisson_prediction.expected_away_goals, 4),
                "raw_market_odds": raw_market,
                "market_probabilities": {key: round(value, 6) for key, value in market.items()},
                "conservative_home_probability": round(p_home_conservative, 6),
                "value_selection": top_selection,
                "conservative_selected_probability": round(probabilities[top_selection], 6),
                "edge_selected": round(float(one_x_two_picker["edge_vs_clean_market"]), 6),
                "ev_selected": round(float(one_x_two_picker["ev_vs_available_odds"]), 6)
                if one_x_two_picker["ev_vs_available_odds"] is not None
                else None,
                "one_x_two_picker": one_x_two_picker,
                "edge_home": round(home_edge, 6),
                "most_likely_scorelines": [
                    {"home_goals": home, "away_goals": away, "probability": round(probability, 6)}
                    for home, away, probability in poisson_prediction.most_likely_scorelines
                ],
                "market_predictions": _market_prediction_summary(bluebook.as_dict()["markets"]),
                "bluebook_ensemble": bluebook.as_dict(),
                "model_weights_used": primary_market.model_weights_used,
                "model_disagreement": round(primary_market.disagreement, 6),
                "excluded_models": primary_market.excluded_models,
                "training_match_count": len(training_rows),
                "training_source": "sqlite" if training_rows != self.training_rows else "built-in sample",
                "home_team": match.home_team_name,
                "away_team": match.away_team_name,
                "kickoff_utc": match.kickoff_utc.isoformat(),
                "competition_id": match.competition_id,
                "match_label": f"{match.home_team_name} vs {match.away_team_name}",
            }
        )
        payload.update(_accepted_market_signals(payload, self.store.report_dir))
        payload.update(_signal_confidence_payload(payload))
        if persist:
            path = self.store.write_data(f"predictions/{match.canonical_match_id}.json", payload)
            payload["artifact_path"] = str(path)
            self.db.upsert_payload("predictions", match.canonical_match_id, payload)
        return payload

    def model_health(self) -> dict:
        training_rows = self._training_rows()
        benchmark = run_educational_benchmark(training_rows)
        predictions = self.db.list_payloads("predictions", limit=10000)
        prediction_summaries = [_prediction_summary(row) for row in predictions]
        edge_count = sum(
            1
            for row in prediction_summaries
            if "VALUE" in str(row.get("recommendation_flag"))
            or (row.get("edge_selected") is not None and float(row["edge_selected"]) > 0)
        )
        settings = self.store.settings
        live_artifacts = {
            "fixtures": _artifact_freshness(
                self.store.report_dir / "live_sync" / "latest.json",
                timestamp_paths=(("results", "fixtures", "snapshot", "fetched_at"),),
                max_age_minutes=settings.max_live_fixture_age_minutes,
            ),
            "odds": _artifact_freshness(
                self.store.report_dir / "live_odds" / "latest.json",
                timestamp_paths=(("fetched_at",), ("generated_at",)),
                max_age_minutes=settings.max_live_odds_age_minutes,
            ),
            "production_run": _latest_artifact_summary(
                self.store.report_dir / "production_run" / "latest.json",
                timestamp_paths=(("generated_at",),),
            ),
        }
        health = ModelHealthResponse(
            status=UpstreamStatus.READY.value,
            metrics={
                "brier_by_league": {"sample": benchmark.metrics["bluebook_ensemble"]["brier_1x2"]},
                "log_loss_by_league": {"sample": benchmark.metrics["bluebook_ensemble"]["log_loss"]},
                "calibration_by_bucket": _stored_prediction_calibration(predictions, self.db),
                "training_match_count": len(training_rows),
                "stored_prediction_count": len(predictions),
                "edge_count": edge_count,
                "review_count": self.db.counts()["reviews"],
                "database_counts": self.db.counts(),
                "live_artifacts": live_artifacts,
                "educational_benchmark": benchmark.metrics,
                "production_benchmark_model": "bluebook_ensemble",
            },
            notes=[
                "Uses SQLite finished matches when available, otherwise built-in sample rows.",
                "Calibration uses stored predictions only when final scores are present for those match IDs.",
            ],
        )
        payload = asdict(health)
        artifact_path = self.store.report_dir / "model_health" / "latest.json"
        payload["artifact_path"] = str(artifact_path)
        self.store.write_report("model_health/latest.json", payload)
        return payload

    def league_personality(self) -> dict:
        summaries = []
        for row in self.db.league_summaries():
            summaries.append(
                {
                    "competition_id": row["competition_id"],
                    "match_count": int(row["match_count"]),
                    "avg_total_goals": round(float(row["avg_total_goals"]), 4),
                    "draw_rate": round(float(row["draw_rate"]), 4),
                    "btts_rate": round(float(row["btts_rate"]), 4),
                    "over_2_5_rate": round(float(row["over_2_5_rate"]), 4),
                    "avg_home_goals": round(float(row["avg_home_goals"]), 4),
                    "avg_away_goals": round(float(row["avg_away_goals"]), 4),
                    "personality_tags": _league_personality_tags(row),
                }
            )
        return {
            "leagues": summaries,
            "count": len(summaries),
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value if summaries else UpstreamStatus.UNAVAILABLE.value,
        }

    def prediction_history(self, limit: int = 50) -> dict:
        rows = self.db.list_payloads("predictions", limit=limit)
        return {
            "predictions": [_prediction_summary(row) for row in rows],
            "count": len(rows),
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value,
        }

    def review_history(self, limit: int = 50) -> dict:
        rows = self.db.list_payloads("reviews", limit=limit)
        return {
            "reviews": [_review_summary(row) for row in rows],
            "count": len(rows),
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value,
        }

    def signal_board(self, limit: int = 50, match_ids: list[str] | None = None) -> dict:
        if match_ids is None:
            predictions = self.db.list_payloads("predictions", limit=limit)
        else:
            predictions = [
                prediction
                for match_id in match_ids[:limit]
                if (prediction := self.db.get_payload("predictions", match_id)) is not None
            ]
        reviews = {row["canonical_match_id"]: row for row in self.db.list_payloads("reviews", limit=limit)}
        rows = []
        for prediction in predictions:
            summary = _prediction_summary(prediction)
            summary = _with_match_context(self.db, summary)
            review = reviews.get(str(summary["canonical_match_id"]))
            if review:
                summary["review"] = _review_summary(review)
            rows.append(summary)
        value_candidates = [
            row
            for row in rows
            if "VALUE" in str(row["recommendation_flag"]) or row.get("accepted_strategy_signals")
        ]
        no_signal = [row for row in rows if row not in value_candidates]
        board = {
            "value_candidates": value_candidates,
            "no_signal_or_watch": no_signal,
            "counts": {
                "total_predictions": len(rows),
                "value_candidates": len(value_candidates),
                "accepted_strategy_signals": sum(
                    len(row.get("accepted_strategy_signals") or []) for row in rows
                ),
                "no_signal_or_watch": len(no_signal),
                "reviewed": sum(1 for row in rows if "review" in row),
            },
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("signal_board/latest.json", board)
        csv_path = self.store.report_dir / "signal_board" / "latest.csv"
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        csv_path.write_text(_signal_board_csv(rows), encoding="utf-8")
        board["artifact_path"] = str(path)
        board["csv_artifact_path"] = str(csv_path)
        return board

    def predict_live_odds(self, limit: int = 50) -> dict:
        odds_path = self.store.report_dir / "live_odds" / "latest.json"
        if not odds_path.exists():
            return {
                "run_status": "BLOCKED_DATA_INCOMPLETE",
                "reason": "No normalized live odds report exists. Run live-sync first.",
                "data_status": UpstreamStatus.UNAVAILABLE.value,
            }
        odds_report = self.store.read_json(odds_path)
        freshness = _artifact_freshness(
            odds_path,
            timestamp_paths=(("fetched_at",), ("generated_at",)),
            max_age_minutes=self.store.settings.max_live_odds_age_minutes,
        )
        if freshness["status"] != "FRESH":
            return {
                "run_status": "BLOCKED_DATA_STALE",
                "reason": freshness["reason"],
                "freshness": freshness,
                "source_odds_artifact": str(odds_path),
                "data_status": UpstreamStatus.UNAVAILABLE.value,
            }
        predictions = []
        errors = []
        for event in odds_report.get("events", [])[:limit]:
            try:
                odds = event["best_decimal_odds"]
                payload = self.predict_matchup(
                    home=event["home_team"],
                    away=event["away_team"],
                    kickoff_utc=event["commence_time"],
                    odds_home=odds["HOME"],
                    odds_draw=odds["DRAW"],
                    odds_away=odds["AWAY"],
                )
                payload["live_odds_context"] = {
                    "source_event_id": event["source_event_id"],
                    "bookmaker_count": event["bookmaker_count"],
                    "overround": event["overround"],
                    "raw_snapshot_path": event["raw_snapshot_path"],
                }
                self.db.upsert_payload("predictions", payload["canonical_match_id"], payload)
                self.store.write_data(f"predictions/{payload['canonical_match_id']}.json", payload)
                predictions.append(_prediction_summary(payload))
            except Exception as exc:
                errors.append(
                    {
                        "source_event_id": event.get("source_event_id"),
                        "home_team": event.get("home_team"),
                        "away_team": event.get("away_team"),
                        "error": str(exc),
                    }
                )
        payload = {
            "run_status": "READY" if not errors else "PARTIAL",
            "predictions_created": len(predictions),
            "errors": errors,
            "predictions": predictions,
            "source_odds_artifact": str(odds_path),
            "source_freshness": freshness,
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("live_predictions/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def staking_plan(
        self,
        bankroll: float,
        limit: int = 50,
        kelly_multiplier: float = 0.25,
        max_stake_fraction: float = 0.01,
        match_ids: list[str] | None = None,
    ) -> dict:
        board = self.signal_board(limit=limit, match_ids=match_ids)
        decisions = []
        total_stake = 0.0
        for row in board["value_candidates"]:
            prediction = self.db.get_payload("predictions", str(row["canonical_match_id"])) or {}
            market_signals = row.get("accepted_strategy_signals") or []
            for signal in market_signals:
                decision = fractional_kelly_stake(
                    bankroll=bankroll,
                    selection_key=f"{signal['market']}:{signal['selection']}",
                    model_probability=float(signal.get("probability") or 0.0),
                    decimal_odds=None,
                    edge=None,
                    kelly_multiplier=kelly_multiplier,
                    max_stake_fraction=max_stake_fraction,
                )
                item = asdict(decision)
                item.update(
                    {
                        "canonical_match_id": row["canonical_match_id"],
                        "home_team": row.get("home_team"),
                        "away_team": row.get("away_team"),
                        "kickoff_utc": row.get("kickoff_utc"),
                        "match_label": row.get("match_label"),
                        "market": signal["market"],
                        "selection": signal["selection"],
                        "recommendation_flag": signal["recommendation_flag"],
                        "accepted_strategy_rule_id": signal["rule_id"],
                        "accepted_strategy_note": signal["note"],
                    }
                )
                decisions.append(item)
                total_stake += decision.stake_amount
            if market_signals:
                continue
            selection = row.get("top_selection") or "HOME"
            decimal_odds = _decimal_odds_for_selection(prediction, str(selection))
            edge = prediction.get("edge_selected")
            if edge is None and selection == "HOME":
                edge = prediction.get("edge_home")
            probability = prediction.get("conservative_selected_probability")
            if probability is None:
                probability = prediction.get("conservative_home_probability") if selection == "HOME" else row.get("top_probability")
            decision = fractional_kelly_stake(
                bankroll=bankroll,
                selection_key=str(selection),
                model_probability=float(probability or 0.0),
                decimal_odds=decimal_odds,
                edge=None if edge is None else float(edge),
                kelly_multiplier=kelly_multiplier,
                max_stake_fraction=max_stake_fraction,
            )
            item = asdict(decision)
            item["canonical_match_id"] = row["canonical_match_id"]
            item["home_team"] = row.get("home_team")
            item["away_team"] = row.get("away_team")
            item["kickoff_utc"] = row.get("kickoff_utc")
            item["match_label"] = row.get("match_label")
            item["market"] = "1X2"
            item["selection"] = selection
            item["recommendation_flag"] = row["recommendation_flag"]
            decisions.append(item)
            total_stake += decision.stake_amount
        payload = {
            "bankroll": bankroll,
            "kelly_multiplier": kelly_multiplier,
            "max_stake_fraction": max_stake_fraction,
            "total_stake": round(total_stake, 2),
            "total_exposure_fraction": round(total_stake / bankroll, 6) if bankroll > 0 else 0.0,
            "decisions": decisions,
            "source_board_artifact": board.get("artifact_path"),
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("staking/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def operator_rounds(self, limit: int = 12) -> dict:
        rounds = _completed_rounds(self._training_rows())
        normalized_limit = max(1, int(limit))
        return {
            "run_status": UpstreamStatus.READY.value if rounds else UpstreamStatus.UNAVAILABLE.value,
            "generated_at": datetime.now(UTC).isoformat(),
            "rounds": rounds[:normalized_limit],
            "count": min(len(rounds), normalized_limit),
            "total_available_rounds": len(rounds),
            "notes": [
                "Rounds are built from completed stored matches in 10-match blocks, newest first.",
                "Use /operator/round-backtest?round_id=... to run strict walk-forward details.",
            ],
        }

    def operator_round_backtest(self, round_id: str | None = None) -> dict:
        rows = self._training_rows()
        rounds = _completed_rounds(rows)
        selected = (
            rounds[0]
            if round_id is None and rounds
            else next((item for item in rounds if item["round_id"] == round_id), None)
        )
        if selected is None:
            return {
                "run_status": UpstreamStatus.UNAVAILABLE.value,
                "reason": "No completed round matched the requested round_id.",
                "round_id": round_id,
                "available_rounds": rounds[:12],
            }
        finished = _finished_rows_sorted(rows)
        matches = [
            row
            for row in finished
            if selected["from_kickoff_utc"] <= str(row.get("kickoff_utc") or "") <= selected["to_kickoff_utc"]
        ]
        details = [_walk_forward_round_prediction(match, finished) for match in matches]
        return {
            "run_status": UpstreamStatus.READY.value,
            "generated_at": datetime.now(UTC).isoformat(),
            "round": selected,
            "backtest_type": "strict_walk_forward_no_future_matches",
            "leakage_policy": "Each match is fit only on matches with kickoff_utc earlier than that match.",
            "odds_note": (
                "ROI is only available when historical odds exist for the selected round. "
                "If odds are missing, 1X2 picker decisions are correctly blocked as MISSING_CURRENT_ODDS."
            ),
            "metrics": {
                "1x2_lean_accuracy": _rate(details, "correct_1x2_lean"),
                "ou_2_5_accuracy": _rate(details, "correct_ou_2_5"),
                "gg_ng_accuracy": _rate(details, "correct_gg_ng"),
                "1x2_picker_bets": sum(1 for item in details if item["picker_decision_1x2"] != "NO_SIGNAL"),
                "roi": _round_roi(details),
            },
            "matches": details,
        }

    def place_paper_bets_from_plan(
        self,
        bankroll: float,
        limit: int = 50,
        match_ids: list[str] | None = None,
    ) -> dict:
        plan = self.staking_plan(bankroll=bankroll, limit=limit, match_ids=match_ids)
        placed = []
        skipped = []
        open_bet_ids = {str(bet["bet_id"]) for bet in self.db.list_paper_bets(status="OPEN", limit=10000)}
        for decision in plan["decisions"]:
            if float(decision["stake_amount"]) <= 0:
                skipped.append(
                    {
                        "canonical_match_id": decision["canonical_match_id"],
                        "reason": "stake_amount_is_zero",
                    }
                )
                continue
            bet_id = _paper_bet_id(decision["canonical_match_id"], decision["selection_key"])
            if bet_id in open_bet_ids:
                skipped.append(
                    {
                        "canonical_match_id": decision["canonical_match_id"],
                        "selection_key": decision["selection_key"],
                        "reason": "paper_bet_already_open",
                    }
                )
                continue
            bet = {
                "bet_id": bet_id,
                "canonical_match_id": decision["canonical_match_id"],
                "selection_key": decision["selection_key"],
                "decimal_odds": decision["decimal_odds"],
                "stake_amount": decision["stake_amount"],
                "model_probability": decision["model_probability"],
                "recommendation_flag": decision["recommendation_flag"],
                "status": "OPEN",
                "profit_loss": 0.0,
                "source_staking_artifact": plan["artifact_path"],
            }
            self.db.upsert_paper_bet(bet)
            placed.append(bet)
        payload = {
            "run_status": UpstreamStatus.READY.value,
            "placed": placed,
            "skipped": skipped,
            "scope_match_count": None if match_ids is None else len(match_ids[:limit]),
            "summary": self.db.paper_bet_summary(),
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("paper_bets/placed_latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def paper_bets(self, status: str | None = None, limit: int = 100) -> dict:
        return {
            "paper_bets": self.db.list_paper_bets(status=status, limit=limit),
            "summary": self.db.paper_bet_summary(),
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value,
        }

    def settle_paper_bets(self, limit: int = 100) -> dict:
        open_bets = self.db.list_paper_bets(status="OPEN", limit=limit)
        settled = []
        still_open = []
        for bet in open_bets:
            match = self._find_match(str(bet["canonical_match_id"]))
            if match is None or match.home_goals is None or match.away_goals is None:
                still_open.append({"bet_id": bet["bet_id"], "reason": "match_not_finished"})
                continue
            actual = _actual_outcome(match.home_goals, match.away_goals)
            won = str(bet["selection_key"]) == actual
            stake = float(bet["stake_amount"])
            odds = float(bet["decimal_odds"])
            profit_loss = round(stake * (odds - 1.0), 2) if won else round(-stake, 2)
            updated = dict(bet)
            updated["status"] = "WON" if won else "LOST"
            updated["actual_outcome"] = actual
            updated["profit_loss"] = profit_loss
            updated["settled_at"] = datetime.now(UTC).isoformat()
            self.db.upsert_paper_bet(updated)
            settled.append(updated)
        payload = {
            "run_status": UpstreamStatus.READY.value,
            "settled": settled,
            "still_open": still_open,
            "summary": self.db.paper_bet_summary(),
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("paper_bets/settled_latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def pre_bet_run(
        self,
        bankroll: float,
        limit: int = 50,
        place_paper: bool = False,
        require_live: bool = False,
    ) -> dict:
        live = self.provider_readiness()
        freshness = self.live_freshness() if require_live else None
        audit = self.data_quality_audit()
        board = self.signal_board(limit=limit)
        staking = self.staking_plan(bankroll=bankroll, limit=limit)
        paper = None
        live_predictions = None
        live_match_ids = None
        blocks = list(audit.get("blocks", []))
        warnings = list(audit.get("warnings", []))
        if require_live and live["run_status"] != "READY":
            run_status = "BLOCKED"
            blocks.append("Live production mode requires football-data.org and The Odds API keys.")
        elif require_live and freshness and freshness["run_status"] != "READY":
            run_status = "BLOCKED"
            blocks.append("Live production mode requires fresh fixture and odds snapshots.")
        elif require_live:
            live_predictions = self.predict_live_odds(limit=limit)
            if live_predictions["run_status"] not in {"READY", "PARTIAL"}:
                blocks.append("Live production mode requires normalized odds predictions.")
                run_status = "BLOCKED"
            elif live_predictions.get("predictions_created", 0) == 0:
                blocks.append("No live odds predictions could be created.")
                run_status = "BLOCKED"
            else:
                if live_predictions["run_status"] == "PARTIAL":
                    warnings.append(
                        f"{len(live_predictions.get('errors', []))} live odds events could not be predicted."
                    )
                live_match_ids = [row["canonical_match_id"] for row in live_predictions["predictions"]]
                board = self.signal_board(limit=limit, match_ids=live_match_ids)
                staking = self.staking_plan(bankroll=bankroll, limit=limit, match_ids=live_match_ids)
                run_status = "READY"
        elif audit["run_status"] == "BLOCKED":
            run_status = "BLOCKED"
        elif not board["value_candidates"]:
            run_status = "NO_SIGNAL"
            warnings.append("No value candidates are currently on the board.")
        else:
            run_status = "READY"
        if place_paper and run_status == "READY":
            paper = self.place_paper_bets_from_plan(bankroll=bankroll, limit=limit, match_ids=live_match_ids)
        elif place_paper and run_status != "READY":
            warnings.append("Paper-bet placement skipped because the pre-bet run is not READY.")
        payload = {
            "run_status": run_status,
            "generated_at": datetime.now(UTC).isoformat(),
            "bankroll": bankroll,
            "limit": limit,
            "place_paper": place_paper,
            "require_live": require_live,
            "live_status": live["run_status"],
            "audit_status": audit["run_status"],
            "live_freshness": None
            if freshness is None
            else {
                "run_status": freshness["run_status"],
                "blocking": freshness["blocking"],
                "artifact_path": freshness["artifact_path"],
            },
            "live_predictions": None
            if live_predictions is None
            else {
                "run_status": live_predictions["run_status"],
                "predictions_created": live_predictions["predictions_created"],
                "error_count": len(live_predictions.get("errors", [])),
                "artifact_path": live_predictions["artifact_path"],
                "source_odds_artifact": live_predictions["source_odds_artifact"],
            },
            "board_counts": board["counts"],
            "staking": {
                "total_stake": staking["total_stake"],
                "total_exposure_fraction": staking["total_exposure_fraction"],
                "decision_count": len(staking["decisions"]),
                "artifact_path": staking["artifact_path"],
            },
            "paper_bets": None if paper is None else {
                "placed_count": len(paper["placed"]),
                "skipped_count": len(paper["skipped"]),
                "artifact_path": paper["artifact_path"],
            },
            "artifacts": {
                "data_quality": audit["artifact_path"],
                "signal_board": board["artifact_path"],
                "signal_board_csv": board["csv_artifact_path"],
                "staking": staking["artifact_path"],
                "live_predictions": None if live_predictions is None else live_predictions["artifact_path"],
                "live_freshness": None if freshness is None else freshness["artifact_path"],
            },
            "provider_readiness": live,
            "warnings": warnings,
            "blocks": blocks,
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("pre_bet/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def production_run(
        self,
        bankroll: float,
        limit: int = 50,
        place_paper: bool = False,
        sync_first: bool = True,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict:
        readiness = self.provider_readiness()
        sync = None
        if sync_first and readiness["run_status"] == "READY":
            sync = self.live_sync(date_from=date_from, date_to=date_to)
        freshness = self.live_freshness()
        pre_bet = None
        paper_settlement_before = self.settle_paper_bets(limit=1000)
        paper_settlement_after = None
        blocks = []
        warnings = []

        if readiness["run_status"] != "READY":
            blocks.append("Required live providers are not configured.")
        if sync is not None and sync["run_status"] != "READY":
            blocks.append("Live sync did not complete successfully.")
        if freshness["run_status"] != "READY":
            blocks.append("Live artifacts are missing or stale.")
        if not blocks:
            pre_bet = self.pre_bet_run(
                bankroll=bankroll,
                limit=limit,
                place_paper=place_paper,
                require_live=True,
            )
            blocks.extend(pre_bet.get("blocks", []))
            warnings.extend(pre_bet.get("warnings", []))
            paper_settlement_after = self.settle_paper_bets(limit=1000)

        run_status = "READY"
        if blocks:
            run_status = "BLOCKED"
        elif pre_bet and pre_bet["run_status"] != "READY":
            run_status = pre_bet["run_status"]

        payload = {
            "run_status": run_status,
            "generated_at": datetime.now(UTC).isoformat(),
            "bankroll": bankroll,
            "limit": limit,
            "place_paper": place_paper,
            "sync_first": sync_first,
            "fixture_window": {
                "date_from": date_from,
                "date_to": date_to,
                "scope": "next_7_days" if date_from and date_to else "provider_default",
            },
            "provider_readiness": {
                "run_status": readiness["run_status"],
                "required_for_live_pre_bet": readiness["required_for_live_pre_bet"],
            },
            "live_sync": None
            if sync is None
            else {
                "run_status": sync["run_status"],
                "artifact_path": sync["artifact_path"],
                "database_counts": sync["database_counts"],
            },
            "live_freshness": {
                "run_status": freshness["run_status"],
                "blocking": freshness["blocking"],
                "artifact_path": freshness["artifact_path"],
            },
            "pre_bet": None
            if pre_bet is None
            else {
                "run_status": pre_bet["run_status"],
                "artifact_path": pre_bet["artifact_path"],
                "live_predictions": pre_bet["live_predictions"],
                "board_counts": pre_bet["board_counts"],
                "staking": pre_bet["staking"],
                "paper_bets": pre_bet["paper_bets"],
            },
            "paper_settlement": {
                "before": _paper_settlement_summary(paper_settlement_before),
                "after": None if paper_settlement_after is None else _paper_settlement_summary(paper_settlement_after),
            },
            "artifacts": {
                "live_sync": None if sync is None else sync["artifact_path"],
                "live_freshness": freshness["artifact_path"],
                "pre_bet": None if pre_bet is None else pre_bet["artifact_path"],
                "paper_settlement_before": paper_settlement_before["artifact_path"],
                "paper_settlement_after": None
                if paper_settlement_after is None
                else paper_settlement_after["artifact_path"],
            },
            "warnings": warnings,
            "blocks": blocks,
            "data_status": UpstreamStatus.READY.value if not blocks else UpstreamStatus.UNAVAILABLE.value,
        }
        path = self.store.write_report("production_run/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def data_quality_audit(self) -> dict:
        summary = self.db.data_quality_summary()
        training_warnings = []
        training_blocks = []
        research_warnings = []
        research_blocks = []
        if summary["total_matches"] == 0:
            training_blocks.append("No matches are stored. Run ingestion before trusting predictions.")
        if summary["finished_matches"] < 50:
            training_warnings.append("Finished-match history is small; model outputs should stay conservative.")
        if summary["missing_odds"] > 0:
            research_warnings.append(f"{summary['missing_odds']} stored matches have missing odds payloads.")
        if summary["missing_finished_stats"] > 0:
            research_warnings.append(
                f"{summary['missing_finished_stats']} finished matches have missing stats payloads."
            )
        if summary["duplicate_source_matches"]:
            training_blocks.append("Duplicate source match IDs detected; review canonicalization before production use.")
        live_checks = {
            "fixtures": _artifact_freshness(
                self.store.report_dir / "live_sync" / "latest.json",
                timestamp_paths=(("results", "fixtures", "snapshot", "fetched_at"),),
                max_age_minutes=self.store.settings.max_live_fixture_age_minutes,
            ),
            "odds": _artifact_freshness(
                self.store.report_dir / "live_odds" / "latest.json",
                timestamp_paths=(("fetched_at",), ("generated_at",)),
                max_age_minutes=self.store.settings.max_live_odds_age_minutes,
            ),
        }
        live_blocks = [
            f"{name} artifact is {check['status']}: {check['reason']}"
            for name, check in live_checks.items()
            if check["status"] != "FRESH"
        ]
        live_warnings: list[str] = []
        sections = {
            "training_quality": _quality_section(training_warnings, training_blocks),
            "live_pre_bet_quality": _quality_section(live_warnings, live_blocks) | {"checks": live_checks},
            "research_optional_quality": _quality_section(research_warnings, research_blocks),
        }
        blocks = training_blocks + live_blocks + research_blocks
        warnings = training_warnings + live_warnings + research_warnings
        status = "BLOCKED" if blocks else "WARN" if warnings else "PASS"
        payload = {
            "run_status": status,
            "production_scope_status": sections["live_pre_bet_quality"]["status"],
            "summary": summary,
            "scopes": sections,
            "warnings": warnings,
            "blocks": blocks,
            "database_path": str(self.db.path),
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("data_quality/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def review(self, match_id: str) -> dict:
        facts = self._review_facts_from_storage(match_id) or PostMatchFacts(
            selection_key="HOME",
            predicted_probability=0.58,
            conservative_probability=0.54,
            market_probability_at_forecast=0.50,
            actual_outcome="HOME",
            edge_at_forecast=0.04,
            notes=["Fallback sample review used because no finished match plus stored prediction was available."],
        )
        record = review_prediction(facts)
        review = ReviewResponse(
            canonical_match_id=match_id,
            review_status=UpstreamStatus.READY.value,
            labels=[record.review_label.value],
            notes=record.review_notes or ["Sample post-match review generated from offline facts."],
        )
        payload = asdict(review)
        path = self.store.write_data(f"reviews/{match_id}.json", payload)
        payload["artifact_path"] = str(path)
        self.db.upsert_payload("reviews", match_id, payload)
        return payload

    def educational_benchmark(self, market: str = "1X2") -> dict:
        report = run_educational_benchmark(self._training_rows(), market=market)
        payload = {
            "market": report.market,
            "educational_only": report.educational_only,
            "metrics": report.metrics,
            "confusion_matrices": report.confusion_matrices,
            "calibration_tables": report.calibration_tables,
            "breakdowns": report.breakdowns,
            "notes": report.notes,
        }
        path = self.store.write_report("educational_benchmarks/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def performance_report(self) -> dict:
        training_rows = self._training_rows()
        reports = {
            market: run_educational_benchmark(training_rows, market=market)
            for market in ("1X2", "OU_2_5", "BTTS")
        }
        markets = {}
        for market, report in reports.items():
            best_model = min(report.metrics, key=lambda name: report.metrics[name]["log_loss"])
            production_model = "bluebook_ensemble"
            markets[market] = {
                "best_model": best_model,
                "best_accuracy": report.metrics[best_model]["accuracy_secondary"],
                "production_model": production_model,
                "production_accuracy": report.metrics[production_model]["accuracy_secondary"],
                "production_metrics": report.metrics[production_model],
                "metrics": report.metrics,
                "confusion_matrices": report.confusion_matrices,
                "calibration_tables": report.calibration_tables,
                "breakdowns": report.breakdowns,
            }
        payload = {
            "run_status": UpstreamStatus.READY.value,
            "generated_at": datetime.now(UTC).isoformat(),
            "educational_only": True,
            "training_matches": len(training_rows),
            "training_source": "sqlite" if training_rows != self.training_rows else "built-in sample",
            "markets": markets,
            "notes": [
                "Walk-forward historical performance report. Use for tuning decisions, not direct betting advice.",
                "Accuracy is top-label hit rate; Brier/log loss measure probability quality.",
            ],
            "data_status": UpstreamStatus.READY.value,
        }
        path = self.store.write_report("performance/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def ensemble_optimizer(
        self,
        epochs: int = 100,
        markets: list[str] | None = None,
        season_ids: list[str] | None = None,
        competition_id: str = DEFAULT_COMPETITION_ID,
        min_train_matches: int = 120,
        seed: int = 11,
        max_test_matches: int | None = None,
    ) -> dict:
        payload = optimize_bluebook_ensemble(
            self._training_rows(),
            markets=markets or ["1X2", "OU_2_5", "BTTS"],
            season_ids=season_ids or list(DEFAULT_SEASON_IDS),
            competition_id=competition_id,
            epochs=epochs,
            min_train_matches=min_train_matches,
            seed=seed,
            max_test_matches=max_test_matches,
        )
        path = self.store.write_report("ensemble_optimizer/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def one_x_two_strategy_lab(
        self,
        season_ids: list[str] | None = None,
        competition_id: str = DEFAULT_COMPETITION_ID,
        min_train_matches: int = 120,
        max_test_matches: int | None = None,
    ) -> dict:
        payload = run_one_x_two_strategy_lab(
            self._training_rows(),
            season_ids=season_ids or list(DEFAULT_SEASON_IDS),
            competition_id=competition_id,
            min_train_matches=min_train_matches,
            max_test_matches=max_test_matches,
        )
        path = self.store.write_report(EXPERIMENT_ARTIFACT, payload)
        payload["artifact_path"] = str(path)
        return payload

    def one_x_two_meta_stack(
        self,
        season_ids: list[str] | None = None,
        competition_id: str = DEFAULT_COMPETITION_ID,
        min_train_matches: int = 120,
        max_test_matches: int | None = None,
    ) -> dict:
        payload = run_one_x_two_meta_stack(
            self._training_rows(),
            season_ids=season_ids or list(DEFAULT_SEASON_IDS),
            competition_id=competition_id,
            min_train_matches=min_train_matches,
            max_test_matches=max_test_matches,
        )
        csv_rows = dict(payload.pop("_csv_rows", {}))
        payload.pop("_summary_markdown", None)
        path = self.store.write_report(META_STACK_ARTIFACT, payload)
        payload["artifact_path"] = str(path)
        self._write_text_report(META_STACK_SUMMARY, render_meta_stack_summary(payload))
        self._write_csv_report(META_STACK_ACCEPTED_CSV, csv_rows.get("accepted_bets", []))
        self._write_csv_report(META_STACK_REJECTED_CSV, csv_rows.get("rejected_matches", []))
        self._write_csv_report(META_STACK_BASELINE_CSV, csv_rows.get("baseline_comparison", []))
        self._write_csv_report(META_STACK_CALIBRATION_CSV, csv_rows.get("calibration_by_segment", []))
        payload["artifact_paths"] = {
            "json": str(path),
            "summary": str(self.store.report_dir / META_STACK_SUMMARY),
            "accepted_bets_csv": str(self.store.report_dir / META_STACK_ACCEPTED_CSV),
            "rejected_matches_csv": str(self.store.report_dir / META_STACK_REJECTED_CSV),
            "baseline_comparison_csv": str(self.store.report_dir / META_STACK_BASELINE_CSV),
            "calibration_by_segment_csv": str(self.store.report_dir / META_STACK_CALIBRATION_CSV),
        }
        return payload

    def _write_text_report(self, relative: str, text: str) -> None:
        path = self.store.report_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _write_csv_report(self, relative: str, rows: list[dict]) -> None:
        path = self.store.report_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = sorted({key for row in rows for key in row}) if rows else ["empty"]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: row.get(key) for key in fieldnames})

    def ingest_sample(self) -> dict:
        self.store.ensure()
        self.db.upsert_matches(self.matches)
        raw_path = self.store.write_data("raw/sample/matches.json", self.matches)
        standardized_path = self.store.write_data("standardized/sample_training_rows.json", self.training_rows)
        return {
            "run_status": UpstreamStatus.READY.value,
            "matches_loaded": len(self.matches),
            "finished_matches": len(self.training_rows),
            "database_counts": self.db.counts(),
            "source": "built-in offline sample",
            "raw_snapshot_path": str(raw_path),
            "standardized_rows_path": str(standardized_path),
            "notes": ["Sample data is available in memory for local MVP workflows."],
        }

    def ingest_football_data(
        self,
        season_code: str,
        season_label: str,
        league_code: str,
        country_code: str = "eng",
    ) -> dict:
        snapshot = fetch_csv_snapshot(
            season_code=season_code,
            league_code=league_code,
            season_label=season_label,
            country_code=country_code,
            store=self.store,
        )
        self.db.upsert_matches(snapshot.matches)
        snapshot_payload = {
            "provider": snapshot.provider,
            "league_code": snapshot.league_code,
            "season_code": snapshot.season_code,
            "season_label": snapshot.season_label,
            "source_url": snapshot.source_url,
            "raw_path": snapshot.raw_path,
            "metadata_path": snapshot.metadata_path,
            "metadata": asdict(snapshot.metadata),
        }
        self.db.upsert_raw_snapshot(
            snapshot_id=f"football-data.co.uk:{season_code}:{league_code}",
            provider=snapshot.provider,
            raw_path=snapshot.raw_path,
            payload=snapshot_payload,
        )
        standardized_path = self.store.write_data(
            f"standardized/football_data_co_uk/{season_code}/{league_code}.matches.json",
            snapshot.matches,
        )
        return {
            "run_status": UpstreamStatus.READY.value,
            "source": snapshot.provider,
            "league_code": league_code,
            "season_code": season_code,
            "season_label": season_label,
            "matches_loaded": len(snapshot.matches),
            "finished_matches": len([match for match in snapshot.matches if match.is_finished]),
            "raw_snapshot_path": snapshot.raw_path,
            "metadata_path": snapshot.metadata_path,
            "standardized_matches_path": str(standardized_path),
            "database_counts": self.db.counts(),
            "notes": ["Live public historical CSV ingested through football-data.co.uk."],
        }

    def ingest_football_data_batch(
        self,
        season_code: str,
        season_label: str,
        league_codes: list[str],
        country_code: str = "eng",
    ) -> dict:
        results = []
        errors = []
        for league_code in league_codes:
            try:
                results.append(
                    self.ingest_football_data(
                        season_code=season_code,
                        season_label=season_label,
                        league_code=league_code,
                        country_code=country_code,
                    )
                )
            except Exception as exc:  # pragma: no cover - live provider errors vary by network/source.
                errors.append({"league_code": league_code, "error": str(exc)})
        return {
            "run_status": UpstreamStatus.READY.value if not errors else "PARTIAL",
            "season_code": season_code,
            "season_label": season_label,
            "requested_league_codes": league_codes,
            "successful_leagues": [result["league_code"] for result in results],
            "failed_leagues": errors,
            "matches_loaded": sum(int(result["matches_loaded"]) for result in results),
            "finished_matches": sum(int(result["finished_matches"]) for result in results),
            "database_counts": self.db.counts(),
            "notes": ["Batch ingestion keeps one raw CSV and one metadata file per league."],
        }

    def sync_football_data_org_fixtures(
        self,
        competition_code: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict:
        settings = self.store.settings
        competition = competition_code or settings.default_football_data_org_competition
        try:
            snapshot = FootballDataOrgAdapter(settings.football_data_org_api_key, self.store).fetch_matches(
                competition,
                date_from=date_from,
                date_to=date_to,
            )
        except ProviderError as exc:
            return _provider_error_payload(exc)
        try:
            canonical_matches = football_data_org_matches_to_canonical(
                snapshot.payload, snapshot.raw_path
            )
        except Exception:
            return _provider_normalization_error(snapshot.provider, snapshot.raw_path)
        return self._record_provider_snapshot(
            snapshot,
            extra={"competition_code": competition},
            canonical_matches=canonical_matches,
        )

    def sync_odds(
        self,
        sport_key: str | None = None,
        regions: str | None = None,
        markets: str = "h2h",
    ) -> dict:
        settings = self.store.settings
        sport = sport_key or settings.default_odds_sport_key
        region = regions or settings.default_odds_regions
        try:
            snapshot = TheOddsApiAdapter(settings.the_odds_api_key, self.store).fetch_odds(
                sport,
                regions=region,
                markets=markets,
            )
        except ProviderError as exc:
            return _provider_error_payload(exc)
        result = self._record_provider_snapshot(
            snapshot,
            extra={"sport_key": sport, "regions": region, "markets": markets},
        )
        try:
            normalized = odds_api_events_to_normalized(snapshot.payload, snapshot.raw_path)
        except Exception:
            return _provider_normalization_error(snapshot.provider, snapshot.raw_path)
        odds_payload = {
            "run_status": UpstreamStatus.READY.value,
            "source": snapshot.provider,
            "fetched_at": snapshot.fetched_at,
            "generated_at": datetime.now(UTC).isoformat(),
            "normalized_event_count": len(normalized),
            "events": [asdict(event) for event in normalized],
            "raw_snapshot_path": snapshot.raw_path,
        }
        odds_report = self.store.write_report("live_odds/latest.json", odds_payload)
        odds_rows_persisted = self.db.upsert_odds_events(
            provider=snapshot.provider,
            observed_at=snapshot.fetched_at,
            events=normalized,
        )
        result["normalized_odds"] = {
            "event_count": len(normalized),
            "rows_persisted": odds_rows_persisted,
            "artifact_path": str(odds_report),
        }
        return result

    def sync_api_football_fixtures(
        self,
        league: int | None = None,
        season: int | None = None,
        next_count: int | None = None,
    ) -> dict:
        settings = self.store.settings
        league_id = league or settings.default_api_football_league
        season_year = season or settings.default_api_football_season
        try:
            snapshot = ApiFootballAdapter(settings.api_football_key, self.store).fetch_fixtures(
                league_id,
                season_year,
                next_count=next_count,
            )
        except ProviderError as exc:
            return _provider_error_payload(exc)
        try:
            canonical_matches = api_football_fixtures_to_canonical(snapshot.payload, snapshot.raw_path)
        except Exception:
            return _provider_normalization_error(snapshot.provider, snapshot.raw_path)
        return self._record_provider_snapshot(
            snapshot,
            extra={"league": league_id, "season": season_year, "next_count": next_count},
            canonical_matches=canonical_matches,
        )

    def live_sync(
        self,
        competition_code: str | None = None,
        sport_key: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict:
        readiness = self.provider_readiness()
        fixture_result = self.sync_football_data_org_fixtures(
            competition_code=competition_code,
            date_from=date_from,
            date_to=date_to,
        )
        odds_result = self.sync_odds(sport_key=sport_key)
        results = {"fixtures": fixture_result, "odds": odds_result}
        blocked = [name for name, result in results.items() if result["run_status"] == "BLOCKED_CONFIG"]
        provider_blocked = [
            name for name, result in results.items() if result["run_status"] == "BLOCKED_PROVIDER"
        ]
        failed = [
            name
            for name, result in results.items()
            if result["run_status"] not in {"READY", "BLOCKED_CONFIG", "BLOCKED_PROVIDER"}
        ]
        status = "READY"
        if blocked:
            status = "BLOCKED_CONFIG"
        elif provider_blocked:
            status = "BLOCKED_PROVIDER"
        elif failed:
            status = "PARTIAL"
        payload = {
            "run_status": status,
            "generated_at": datetime.now(UTC).isoformat(),
            "provider_readiness": readiness,
            "results": results,
            "database_counts": self.db.counts(),
            "data_status": UpstreamStatus.READY.value if status == "READY" else UpstreamStatus.UNAVAILABLE.value,
        }
        path = self.store.write_report("live_sync/latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def statsbomb_xg_events(self, match_id: str) -> dict:
        snapshot = fetch_events_snapshot(match_id=match_id, store=self.store)
        shot_rows = shots_to_rows(snapshot.shots)
        predictions = ShotXGModel().predict_many(shot_rows)
        prediction_rows = [asdict(prediction) for prediction in predictions]
        snapshot_payload = {
            "provider": snapshot.provider,
            "match_id": snapshot.match_id,
            "source_url": snapshot.source_url,
            "raw_path": snapshot.raw_path,
            "metadata_path": snapshot.metadata_path,
            "metadata": asdict(snapshot.metadata),
        }
        self.db.upsert_raw_snapshot(
            snapshot_id=f"statsbomb_open_data:events:{match_id}",
            provider=snapshot.provider,
            raw_path=snapshot.raw_path,
            payload=snapshot_payload,
        )
        shots_path = self.store.write_data(
            f"standardized/statsbomb_open_data/events/{match_id}.shots.json",
            shot_rows,
        )
        report = {
            "run_status": UpstreamStatus.READY.value,
            "source": snapshot.provider,
            "match_id": match_id,
            "event_count": snapshot.metadata.row_count,
            "shot_count": len(shot_rows),
            "team_xg": _sum_xg_by_team(shot_rows, prediction_rows),
            "raw_snapshot_path": snapshot.raw_path,
            "metadata_path": snapshot.metadata_path,
            "standardized_shots_path": str(shots_path),
            "shot_predictions": prediction_rows,
            "notes": [
                "StatsBomb Open Data shot events converted into local xG predictions.",
                "Single-match command uses the transparent fallback model to avoid fitting on the evaluated match.",
            ],
        }
        report_path = self.store.write_report(f"xg/statsbomb_events_{match_id}.json", report)
        report["artifact_path"] = str(report_path)
        report["database_counts"] = self.db.counts()
        return report

    def statsbomb_open_competitions(self) -> dict:
        snapshot = fetch_competitions_snapshot(store=self.store)
        snapshot_payload = {
            "provider": snapshot.provider,
            "catalog_type": snapshot.catalog_type,
            "source_url": snapshot.source_url,
            "raw_path": snapshot.raw_path,
            "metadata_path": snapshot.metadata_path,
            "metadata": asdict(snapshot.metadata),
        }
        self.db.upsert_raw_snapshot(
            snapshot_id="statsbomb_open_data:competitions",
            provider=snapshot.provider,
            raw_path=snapshot.raw_path,
            payload=snapshot_payload,
        )
        standardized_path = self.store.write_data(
            "standardized/statsbomb_open_data/competitions.json",
            snapshot.rows,
        )
        report = {
            "run_status": UpstreamStatus.READY.value,
            "source": snapshot.provider,
            "catalog_type": snapshot.catalog_type,
            "competition_count": len(snapshot.rows),
            "raw_snapshot_path": snapshot.raw_path,
            "metadata_path": snapshot.metadata_path,
            "standardized_path": str(standardized_path),
            "competitions": snapshot.rows,
            "notes": ["StatsBomb Open Data catalog fetched from the public GitHub JSON path."],
            "data_status": UpstreamStatus.READY.value,
        }
        report_path = self.store.write_report("statsbomb_open_data/competitions_latest.json", report)
        report["artifact_path"] = str(report_path)
        report["database_counts"] = self.db.counts()
        return report

    def statsbomb_open_matches(self, competition_id: int | str, season_id: int | str) -> dict:
        snapshot = fetch_matches_snapshot(competition_id, season_id, store=self.store)
        snapshot_payload = {
            "provider": snapshot.provider,
            "catalog_type": snapshot.catalog_type,
            "competition_id": competition_id,
            "season_id": season_id,
            "source_url": snapshot.source_url,
            "raw_path": snapshot.raw_path,
            "metadata_path": snapshot.metadata_path,
            "metadata": asdict(snapshot.metadata),
        }
        self.db.upsert_raw_snapshot(
            snapshot_id=f"statsbomb_open_data:matches:{competition_id}:{season_id}",
            provider=snapshot.provider,
            raw_path=snapshot.raw_path,
            payload=snapshot_payload,
        )
        standardized_path = self.store.write_data(
            f"standardized/statsbomb_open_data/matches/{competition_id}_{season_id}.json",
            snapshot.rows,
        )
        report = {
            "run_status": UpstreamStatus.READY.value,
            "source": snapshot.provider,
            "catalog_type": snapshot.catalog_type,
            "competition_id": competition_id,
            "season_id": season_id,
            "match_count": len(snapshot.rows),
            "raw_snapshot_path": snapshot.raw_path,
            "metadata_path": snapshot.metadata_path,
            "standardized_path": str(standardized_path),
            "matches": snapshot.rows,
            "notes": [
                "StatsBomb Open Data match catalog fetched from public GitHub JSON.",
                "Use xg-statsbomb-events with one StatsBomb match_id to pull shot events for xG research.",
            ],
            "data_status": UpstreamStatus.READY.value,
        }
        report_path = self.store.write_report(
            f"statsbomb_open_data/matches_{competition_id}_{season_id}.json",
            report,
        )
        report["artifact_path"] = str(report_path)
        report["database_counts"] = self.db.counts()
        return report

    def init_db(self) -> dict:
        self.db.init_schema()
        return {
            "run_status": UpstreamStatus.READY.value,
            "database_path": str(self.db.path),
            "database_counts": self.db.counts(),
        }

    def train_baseline(self) -> dict:
        training_rows = self._training_rows()
        poisson = PoissonGoalModel().fit(training_rows)
        elo = EloEngine().fit(training_rows)
        dixon_coles = DixonColesGoalModel().fit(training_rows)
        ml = MLOutcomeModel().fit(training_rows)
        bluebook = BluebookMarketEnsemble().fit(training_rows)
        scheduled = next(match for match in self.matches if match.status == "SCHEDULED")
        bluebook_prediction = bluebook.predict(
            {
                "competition_id": scheduled.competition_id,
                "season_id": scheduled.season_id,
                "kickoff_utc": scheduled.kickoff_utc,
                "home_team_id": scheduled.home_team_id,
                "away_team_id": scheduled.away_team_id,
            }
        )
        payload = {
            "run_status": UpstreamStatus.READY.value,
            "models": ["poisson", "elo", "dixon_coles", "ml_outcome", "bluebook_ensemble"],
            "training_matches": len(training_rows),
            "training_source": "sqlite" if training_rows != self.training_rows else "built-in sample",
            "sample_prediction": {
                "match_id": scheduled.canonical_match_id,
                "poisson": poisson.predict_match(scheduled.home_team_id, scheduled.away_team_id).markets[
                    "1X2"
                ].probabilities,
                "elo": elo.predict_1x2(scheduled.home_team_id, scheduled.away_team_id).probabilities,
                "dixon_coles": dixon_coles.predict_match(scheduled.home_team_id, scheduled.away_team_id).markets[
                    "1X2"
                ].probabilities,
                "ml_outcome": ml.predict_1x2(
                    {"home_team_id": scheduled.home_team_id, "away_team_id": scheduled.away_team_id}
                ).probabilities,
                "bluebook_ensemble": _market_prediction_summary(bluebook_prediction.as_dict()["markets"]),
            },
        }
        path = self.store.write_data("models/baseline_training_latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def _record_provider_snapshot(
        self,
        snapshot: ProviderSnapshot,
        extra: dict | None = None,
        canonical_matches: list[CanonicalMatch] | None = None,
    ) -> dict:
        matches = canonical_matches or []
        if matches:
            self.db.upsert_matches(matches)
        payload = {
            "provider": snapshot.provider,
            "endpoint": snapshot.endpoint,
            "fetched_at": snapshot.fetched_at,
            "raw_path": snapshot.raw_path,
            "payload_count": _payload_count(snapshot.payload),
            "canonical_matches_loaded": len(matches),
            "extra": extra or {},
        }
        snapshot_id = f"{snapshot.provider}:{snapshot.endpoint}:{snapshot.fetched_at}"
        self.db.upsert_raw_snapshot(snapshot_id, snapshot.provider, snapshot.raw_path, payload)
        return {
            "run_status": UpstreamStatus.READY.value,
            "snapshot": payload,
            "database_counts": self.db.counts(),
            "data_status": UpstreamStatus.READY.value,
        }

    def backtest_baseline(self) -> dict:
        training_rows = self._training_rows()
        reports = {
            market: run_educational_benchmark(training_rows, market=market)
            for market in ("1X2", "OU_2_5", "BTTS")
        }
        payload = {
            "run_status": UpstreamStatus.READY.value,
            "educational_only": True,
            "training_matches": len(training_rows),
            "training_source": "sqlite" if training_rows != self.training_rows else "built-in sample",
            "baseline_metrics": {market: report.metrics for market, report in reports.items()},
            "breakdowns": {market: report.breakdowns for market, report in reports.items()},
            "notes": ["Walk-forward baseline report generated from SQLite data when available."],
        }
        path = self.store.write_report("backtests/baseline_latest.json", payload)
        payload["artifact_path"] = str(path)
        return payload

    def _find_match(self, match_id: str):
        return next((match for match in self.matches if match.canonical_match_id == match_id), None) or self.db.get_match(
            match_id
        )

    def _training_rows(self) -> list[dict]:
        stored_rows = self.db.training_rows()
        return stored_rows or self.training_rows

    def _resolve_team(self, query: str) -> dict:
        candidates = self.db.list_teams(search=query, limit=10)
        if not candidates:
            query_slug = normalize_name(query)
            all_teams = self.db.list_teams(limit=1000)
            candidates = [
                candidate
                for candidate in all_teams
                if query_slug
                and (
                    query_slug in normalize_name(str(candidate["team_name"]))
                    or normalize_name(str(candidate["team_name"])) in query_slug
                )
            ][:10]
        if not candidates:
            sample_candidates = [
                {"team_id": match.home_team_id, "team_name": match.home_team_name, "match_count": 1}
                for match in self.matches
                if query.lower() in match.home_team_name.lower()
            ] + [
                {"team_id": match.away_team_id, "team_name": match.away_team_name, "match_count": 1}
                for match in self.matches
                if query.lower() in match.away_team_name.lower()
            ]
            candidates = sample_candidates
        if not candidates:
            raise ValueError(f"No team found for {query!r}. Run ingestion first or check the team name.")
        exact = [candidate for candidate in candidates if str(candidate["team_name"]).lower() == query.lower()]
        return exact[0] if exact else candidates[0]

    def _review_facts_from_storage(self, match_id: str) -> PostMatchFacts | None:
        match = self._find_match(match_id)
        prediction = self.db.get_payload("predictions", match_id)
        if match is None or prediction is None:
            return None
        if match.home_goals is None or match.away_goals is None:
            probabilities = prediction.get("probabilities", {})
            selection = max(probabilities, key=probabilities.get) if probabilities else "HOME"
            return PostMatchFacts(
                selection_key=selection,
                predicted_probability=float(probabilities.get(selection, 0.0)) if probabilities else 0.0,
                conservative_probability=float(probabilities.get(selection, 0.0)) if probabilities else 0.0,
                market_probability_at_forecast=None,
                actual_outcome="",
                notes=["Stored prediction exists, but the match is not finished."],
            )
        actual = _actual_outcome(match.home_goals, match.away_goals)
        probabilities = prediction.get("probabilities", {})
        if not probabilities:
            return None
        selection = max(probabilities, key=probabilities.get)
        market_probabilities = prediction.get("market_probabilities", {})
        market_probability = market_probabilities.get(selection)
        edge = prediction.get("edge_home") if selection == "HOME" else None
        conservative = (
            prediction.get("conservative_home_probability")
            if selection == "HOME"
            else probabilities.get(selection)
        )
        return PostMatchFacts(
            selection_key=selection,
            predicted_probability=float(probabilities[selection]),
            conservative_probability=float(conservative),
            market_probability_at_forecast=None if market_probability is None else float(market_probability),
            actual_outcome=actual,
            edge_at_forecast=None if edge is None else float(edge),
            notes=["Review generated from stored prediction payload and stored final score."],
        )

    @staticmethod
    def _match_summary(match) -> dict:
        return asdict(
            MatchSummary(
                canonical_match_id=match.canonical_match_id,
                home_team=match.home_team_name,
                away_team=match.away_team_name,
                kickoff_utc=match.kickoff_utc.isoformat(),
                competition=match.competition_id,
                source=match.source_system,
                data_status=UpstreamStatus.READY.value,
            )
        )


service = ProductReadService()


def _sum_xg_by_team(shot_rows: list[dict], prediction_rows: list[dict]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for shot, prediction in zip(shot_rows, prediction_rows, strict=False):
        team_name = str(shot["team_name"])
        totals[team_name] = totals.get(team_name, 0.0) + float(prediction["xg"])
    return {team: round(value, 6) for team, value in sorted(totals.items())}


def _league_personality_tags(row: dict) -> list[str]:
    tags: list[str] = []
    if float(row["avg_total_goals"]) >= 2.8:
        tags.append("high_goal_environment")
    elif float(row["avg_total_goals"]) <= 2.3:
        tags.append("low_goal_environment")
    if float(row["draw_rate"]) >= 0.28:
        tags.append("draw_heavy")
    if float(row["btts_rate"]) >= 0.55:
        tags.append("btts_friendly")
    if float(row["over_2_5_rate"]) >= 0.55:
        tags.append("over_2_5_friendly")
    if not tags:
        tags.append("balanced")
    return tags


def _actual_outcome(home_goals: int, away_goals: int) -> str:
    if home_goals > away_goals:
        return "HOME"
    if home_goals < away_goals:
        return "AWAY"
    return "DRAW"


def _finished_rows_sorted(rows: list[dict]) -> list[dict]:
    return sorted(
        [
            row
            for row in rows
            if row.get("home_goals") is not None
            and row.get("away_goals") is not None
            and row.get("kickoff_utc")
        ],
        key=lambda row: str(row.get("kickoff_utc") or ""),
    )


def _completed_rounds(rows: list[dict], round_size: int = 10) -> list[dict]:
    finished = _finished_rows_sorted(rows)
    chunks = [finished[index : index + round_size] for index in range(0, len(finished), round_size)]
    rounds = []
    for index, chunk in enumerate(chunks):
        if len(chunk) < round_size:
            continue
        from_kickoff = str(chunk[0].get("kickoff_utc") or "")
        to_kickoff = str(chunk[-1].get("kickoff_utc") or "")
        season_id = str(chunk[-1].get("season_id") or "")
        round_id = f"round:{season_id}:{from_kickoff[:10]}:{to_kickoff[:10]}:{index}"
        rounds.append(
            {
                "round_id": round_id,
                "label": f"{from_kickoff[:10]} to {to_kickoff[:10]}",
                "season_id": season_id,
                "from_kickoff_utc": from_kickoff,
                "to_kickoff_utc": to_kickoff,
                "match_count": len(chunk),
                "matches": [
                    {
                        "home_team": row.get("home_team_name") or row.get("home_team"),
                        "away_team": row.get("away_team_name") or row.get("away_team"),
                        "kickoff_utc": row.get("kickoff_utc"),
                    }
                    for row in chunk
                ],
            }
        )
    return list(reversed(rounds))


def _walk_forward_round_prediction(match: dict, finished_rows: list[dict]) -> dict:
    kickoff = str(match.get("kickoff_utc") or "")
    train = [row for row in finished_rows if str(row.get("kickoff_utc") or "") < kickoff]
    prediction = BluebookMarketEnsemble().fit(train).predict(match)
    markets = prediction.as_dict()["markets"]
    one_x_two = markets["1X2"]["probabilities"]
    ou_2_5 = markets["OU_2_5"]["probabilities"]
    btts = markets["BTTS"]["probabilities"]
    odds = {
        "HOME": _float_or_none(match.get("odds_home")),
        "DRAW": _float_or_none(match.get("odds_draw")),
        "AWAY": _float_or_none(match.get("odds_away")),
    }
    odds = {key: value for key, value in odds.items() if value is not None}
    has_odds = set(odds) == {"HOME", "DRAW", "AWAY"}
    market = dict(clean_market_probabilities(odds).items()) if has_odds else {key: 1 / 3 for key in ("HOME", "DRAW", "AWAY")}
    picker = _production_1x2_meta_stack_signal(
        probabilities=one_x_two,
        market_probabilities=market,
        raw_market_odds=odds,
        market_payload=markets["1X2"],
        missing_current_odds=not has_odds,
    )
    actual_1x2 = _outcome_for_market(match, "1X2")
    actual_ou = _outcome_for_market(match, "OU_2_5")
    actual_btts = _outcome_for_market(match, "BTTS")
    pred_1x2 = max(one_x_two, key=one_x_two.get)
    pred_ou = max(ou_2_5, key=ou_2_5.get)
    pred_btts = max(btts, key=btts.get)
    profit = _historical_profit(match, picker)
    return {
        "canonical_match_id": match.get("canonical_match_id") or match.get("match_id"),
        "kickoff_utc": kickoff,
        "home_team": match.get("home_team_name") or match.get("home_team"),
        "away_team": match.get("away_team_name") or match.get("away_team"),
        "score": f"{int(match['home_goals'])}-{int(match['away_goals'])}",
        "train_matches_before_kickoff": len(train),
        "actual_1x2": actual_1x2,
        "pred_1x2": pred_1x2,
        "pred_1x2_prob": round(float(one_x_two[pred_1x2]), 6),
        "correct_1x2_lean": pred_1x2 == actual_1x2,
        "picker_decision_1x2": picker["decision"],
        "picker_rejection_1x2": picker["rejection_reason"],
        "picker_edge_1x2": picker["edge_vs_clean_market"],
        "picker_ev_1x2": picker["ev_vs_available_odds"],
        "picker_draw_risk": picker["draw_risk"],
        "actual_ou_2_5": actual_ou,
        "pred_ou_2_5": pred_ou,
        "pred_ou_2_5_prob": round(float(ou_2_5[pred_ou]), 6),
        "correct_ou_2_5": pred_ou == actual_ou,
        "actual_gg_ng": actual_btts,
        "pred_gg_ng": pred_btts,
        "pred_gg_ng_prob": round(float(btts[pred_btts]), 6),
        "correct_gg_ng": pred_btts == actual_btts,
        "home_xg_proxy": round(prediction.poisson_prediction.expected_home_goals, 6),
        "away_xg_proxy": round(prediction.poisson_prediction.expected_away_goals, 6),
        "odds_available": has_odds,
        "profit_loss": profit,
    }


def _historical_profit(match: dict, picker: dict) -> float | None:
    decision = str(picker.get("decision") or "")
    if decision == "NO_SIGNAL":
        return 0.0
    odds = _float_or_none(match.get(f"odds_{decision.lower()}"))
    if odds is None:
        return None
    actual = _outcome_for_market(match, "1X2")
    return round(10.0 * (odds - 1.0), 2) if decision == actual else -10.0


def _rate(rows: list[dict], key: str) -> float | None:
    if not rows:
        return None
    return sum(1 for row in rows if row.get(key)) / len(rows)


def _round_roi(rows: list[dict]) -> float | None:
    profits = [row.get("profit_loss") for row in rows if row.get("profit_loss") is not None]
    bet_count = sum(1 for row in rows if row.get("picker_decision_1x2") != "NO_SIGNAL")
    if not profits or bet_count <= 0:
        return None
    return sum(float(value) for value in profits) / (bet_count * 10.0)


def _float_or_none(value: object) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 1.0 else None


def _prediction_summary(payload: dict) -> dict:
    probabilities = payload.get("probabilities", {})
    top_selection = max(probabilities, key=probabilities.get) if probabilities else None
    resolved = payload.get("resolved_matchup") or {}
    markets = payload.get("market_predictions") or {}
    return {
        "canonical_match_id": payload.get("canonical_match_id") or payload.get("_stored", {}).get("canonical_match_id"),
        "home_team": payload.get("home_team") or resolved.get("home_team_name"),
        "away_team": payload.get("away_team") or resolved.get("away_team_name"),
        "kickoff_utc": payload.get("kickoff_utc"),
        "competition_id": payload.get("competition_id"),
        "match_label": payload.get("match_label"),
        "recommendation_flag": payload.get("recommendation_flag"),
        "signal_label": payload.get("signal_label"),
        "signal_confidence": payload.get("signal_confidence"),
        "signal_caution": payload.get("signal_caution"),
        "top_selection": top_selection,
        "top_probability": None if top_selection is None else probabilities.get(top_selection),
        "market_predictions": markets,
        "over_under_2_5": (markets.get("OU_2_5") or {}).get("probabilities"),
        "gg_ng": (markets.get("BTTS") or {}).get("probabilities"),
        "value_selection": payload.get("value_selection"),
        "edge_selected": payload.get("edge_selected"),
        "ev_selected": payload.get("ev_selected"),
        "one_x_two_picker": payload.get("one_x_two_picker"),
        "edge_home": payload.get("edge_home"),
        "accepted_strategy_signals": payload.get("accepted_strategy_signals") or [],
        "home_expected_goals": payload.get("home_expected_goals"),
        "away_expected_goals": payload.get("away_expected_goals"),
        "training_source": payload.get("training_source"),
        "artifact_path": payload.get("artifact_path"),
        "created_at": payload.get("_stored", {}).get("created_at"),
    }


def _accepted_market_signals(payload: dict, report_dir: Path) -> dict:
    accepted = _read_json_if_exists(report_dir / "accepted_strategies" / "ou_btts_locked_latest.json")
    markets = accepted.get("markets") if isinstance(accepted, dict) else None
    if not isinstance(markets, dict):
        return {
            "accepted_strategy_signals": [],
            "accepted_strategy_source": "MISSING",
        }
    summaries = payload.get("market_predictions") or {}
    signals = []
    for market in ("OU_2_5", "BTTS"):
        locked = markets.get(market)
        market_payload = summaries.get(market) or {}
        probabilities = market_payload.get("probabilities") or {}
        if not isinstance(locked, dict) or not probabilities:
            continue
        signal = _accepted_market_signal(market, locked, market_payload)
        if signal is not None:
            signals.append(signal)
    return {
        "accepted_strategy_signals": signals,
        "accepted_strategy_source": "accepted_strategies/ou_btts_locked_latest.json",
    }


def _accepted_market_signal(
    market: str,
    locked: dict,
    market_payload: dict,
) -> dict | None:
    rule = locked.get("rule") or {}
    probabilities = market_payload.get("probabilities") or {}
    if not rule:
        return None
    selection = max(probabilities, key=probabilities.get)
    probability = float(probabilities.get(selection) or 0.0)
    runner_up = max((float(value) for key, value in probabilities.items() if key != selection), default=0.0)
    channel_count, agreement = _market_channel_agreement(market_payload, selection)
    if probability < float(rule.get("min_probability") or 0.0):
        return None
    if probability - runner_up < float(rule.get("min_margin") or 0.0):
        return None
    if channel_count < int(rule.get("min_channel_count") or 0):
        return None
    if agreement < float(rule.get("min_agreement") or 0.0):
        return None
    return {
        "market": market,
        "selection": selection,
        "probability": round(probability, 6),
        "runner_up_probability": round(runner_up, 6),
        "margin": round(probability - runner_up, 6),
        "channel_count": channel_count,
        "agreement": round(agreement, 6),
        "recommendation_flag": f"ACCEPTED_STRATEGY_{market}",
        "rule_id": rule.get("rule_id"),
        "locked_winrate": locked.get("winrate"),
        "locked_selected_bets": locked.get("selected_bets"),
        "note": "Accepted historical accuracy strategy; stake remains zero unless live odds for this market are configured.",
    }


def _production_1x2_meta_stack_signal(
    *,
    probabilities: dict[str, float],
    market_probabilities: dict[str, float],
    raw_market_odds: dict[str, float],
    market_payload: dict,
    missing_current_odds: bool,
) -> dict:
    """Production-facing 1X2 picker gate derived from the meta-stack lab.

    This does not train a new live model. It applies the tested research gate to
    the current Bluebook 1X2 probability package and live odds.
    """

    ordered = sorted(probabilities.items(), key=lambda pair: pair[1], reverse=True)
    selection, probability = ordered[0]
    second_selection, second_probability = ordered[1] if len(ordered) > 1 else ("", 0.0)
    odds = raw_market_odds.get(selection)
    market_probability = float(market_probabilities.get(selection) or 0.0)
    edge = float(probability) - market_probability
    ev = None if odds is None else (float(probability) * float(odds)) - 1.0
    entropy = _probability_entropy(probabilities)
    disagreement = float(market_payload.get("disagreement") or 0.0)
    draw_risk = _production_draw_risk(probabilities, market_probabilities, market_payload)
    data_quality = _production_1x2_data_quality(market_payload, missing_current_odds)
    primary_segment = _production_1x2_segment(probabilities, market_probabilities)
    risk_flags = _production_1x2_risk_flags(
        entropy=entropy,
        disagreement=disagreement,
        edge=edge,
        draw_risk=draw_risk,
        data_quality=data_quality,
        missing_current_odds=missing_current_odds,
    )
    rejection = _production_1x2_rejection_reason(
        selection=selection,
        probability=float(probability),
        second_probability=float(second_probability),
        odds=odds,
        ev=ev,
        edge=edge,
        entropy=entropy,
        disagreement=disagreement,
        draw_risk=draw_risk,
        data_quality=data_quality,
        primary_segment=primary_segment,
        missing_current_odds=missing_current_odds,
    )
    return {
        "strategy_id": "1x2_meta_stack_production_gate_v1",
        "source": "implemented_from_1x2_meta_stack_research_harness",
        "research_reference": "reports/experiments/1x2_meta_stack/latest.json",
        "decision": "NO_SIGNAL" if rejection else selection,
        "selection": selection,
        "second_selection": second_selection,
        "primary_segment": primary_segment,
        "risk_flags": risk_flags,
        "rejection_reason": rejection,
        "probability": round(float(probability), 6),
        "draw_probability": round(float(probabilities.get("DRAW") or 0.0), 6),
        "market_probability": round(market_probability, 6),
        "actual_odds": None if odds is None else float(odds),
        "edge_vs_clean_market": round(edge, 6),
        "ev_vs_available_odds": None if ev is None else round(ev, 6),
        "break_even_probability": None if odds is None else round(1.0 / float(odds), 6),
        "top_margin": round(float(probability) - float(second_probability), 6),
        "entropy": round(entropy, 6),
        "draw_risk": round(draw_risk, 6),
        "disagreement": round(disagreement, 6),
        "data_quality": round(data_quality, 6),
        "gate_thresholds": {
            "min_ev": 0.04,
            "min_market_edge": 0.025,
            "max_entropy": 1.02,
            "min_top_margin": 0.035,
            "max_draw_risk": 0.38,
            "min_selected_vs_draw_risk_margin": 0.08,
            "max_disagreement": 0.55,
            "min_data_quality": 0.60,
            "min_home_probability": 0.54,
            "min_away_probability": 0.49,
        },
    }


def _production_1x2_rejection_reason(
    *,
    selection: str,
    probability: float,
    second_probability: float,
    odds: float | None,
    ev: float | None,
    edge: float,
    entropy: float,
    disagreement: float,
    draw_risk: float,
    data_quality: float,
    primary_segment: str,
    missing_current_odds: bool,
) -> str | None:
    if missing_current_odds:
        return "MISSING_CURRENT_ODDS"
    if selection == "DRAW":
        return "DRAW_TOP_LABEL_RESEARCH_SKIP"
    if data_quality < 0.60:
        return "LOW_DATA_QUALITY"
    if odds is None or ev is None:
        return "MISSING_AVAILABLE_ODDS"
    if ev < 0.04:
        return "EV_BELOW_PRODUCTION_GATE"
    if edge < 0.025:
        return "MARKET_EDGE_TOO_SMALL"
    if entropy > 1.02:
        return "HIGH_ENTROPY"
    if probability - second_probability < 0.035:
        return "TOP_MARGIN_TOO_SMALL"
    if draw_risk >= 0.38:
        return "DRAW_RISK_VETO"
    if probability - draw_risk < 0.08:
        return "SELECTED_TOO_CLOSE_TO_DRAW_RISK"
    if disagreement > 0.55:
        return "HIGH_MODEL_DISAGREEMENT"
    if selection == "HOME" and probability < 0.54:
        return "LOW_HOME_CONFIDENCE"
    if selection == "AWAY" and probability < 0.49:
        return "LOW_AWAY_CONFIDENCE"
    if "LONGSHOT" in primary_segment:
        return "LONGSHOT_SUSPENDED"
    return None


def _production_draw_risk(
    probabilities: dict[str, float],
    market_probabilities: dict[str, float],
    market_payload: dict,
) -> float:
    draws = [float(probabilities.get("DRAW") or 0.0), float(market_probabilities.get("DRAW") or 0.0)]
    for name in ("davidson", "dixon_coles", "poisson", "skellam"):
        channel = ((market_payload.get("channels") or {}).get(name) or {}).get("probabilities") or {}
        if "DRAW" in channel:
            draws.append(float(channel["DRAW"]))
    home_away_gap = abs(float(probabilities.get("HOME") or 0.0) - float(probabilities.get("AWAY") or 0.0))
    closeness = max(0.0, 0.34 - home_away_gap) * 0.35
    return min(1.0, max(draws) * 0.72 + mean(draws) * 0.18 + closeness)


def _production_1x2_data_quality(market_payload: dict, missing_current_odds: bool) -> float:
    ready_channels = [
        channel
        for channel in (market_payload.get("channels") or {}).values()
        if (channel.get("probabilities") or {}) and channel.get("status") != "UNAVAILABLE"
    ]
    channel_score = min(1.0, len(ready_channels) / 8.0)
    odds_score = 0.0 if missing_current_odds else 1.0
    return (channel_score * 0.70) + (odds_score * 0.30)


def _production_1x2_segment(probabilities: dict[str, float], market_probabilities: dict[str, float]) -> str:
    home = float(probabilities.get("HOME") or 0.0)
    away = float(probabilities.get("AWAY") or 0.0)
    if home >= 0.50 and home >= away:
        return "HOME_FAVORITE"
    if away >= 0.45 and away > home:
        return "AWAY_FAVORITE"
    if float(market_probabilities.get("HOME") or 0.0) >= 0.50 and home < 0.36:
        return "AWAY_LONGSHOT"
    if float(market_probabilities.get("AWAY") or 0.0) >= 0.45 and away < 0.33:
        return "HOME_LONGSHOT"
    return "TOSS_UP"


def _production_1x2_risk_flags(
    *,
    entropy: float,
    disagreement: float,
    edge: float,
    draw_risk: float,
    data_quality: float,
    missing_current_odds: bool,
) -> list[str]:
    flags = []
    if draw_risk >= 0.38:
        flags.append("DRAW_PRONE")
    if entropy > 1.02:
        flags.append("HIGH_ENTROPY")
    if disagreement > 0.55:
        flags.append("HIGH_DISAGREEMENT")
    if edge < 0.025:
        flags.append("MARKET_TOO_EFFICIENT")
    if data_quality < 0.60 or missing_current_odds:
        flags.append("LOW_DATA_QUALITY")
    return flags


def _probability_entropy(probabilities: dict[str, float]) -> float:
    return -sum(float(value) * log(max(1e-12, float(value))) for value in probabilities.values())


def _market_channel_agreement(market_payload: dict, selection: str) -> tuple[int, float]:
    ready = []
    for channel in (market_payload.get("channels") or {}).values():
        probabilities = channel.get("probabilities") or {}
        if probabilities:
            ready.append(probabilities)
    if not ready:
        return 0, 0.0
    agree = sum(1 for probabilities in ready if max(probabilities, key=probabilities.get) == selection)
    return len(ready), agree / len(ready)


def _signal_confidence_payload(payload: dict) -> dict:
    probabilities = payload.get("probabilities") or {}
    if not probabilities:
        return {
            "signal_label": "No signal",
            "signal_confidence": "NONE",
            "signal_caution": "No usable probabilities were produced.",
        }
    top_selection = max(probabilities, key=probabilities.get)
    top_probability = float(probabilities[top_selection])
    recommendation = str(payload.get("recommendation_flag") or "")
    if "VALUE" not in recommendation:
        return {
            "signal_label": "No bet / watch",
            "signal_confidence": "NO_SIGNAL",
            "signal_caution": "Edge is not strong enough after uncertainty adjustment.",
        }
    if top_probability < 0.40:
        return {
            "signal_label": "Value lean, high variance",
            "signal_confidence": "LOW_CONFIDENCE_VALUE",
            "signal_caution": "The price looks wrong, but the model does not see a clear favorite.",
        }
    if top_probability < 0.46:
        return {
            "signal_label": "Value candidate",
            "signal_confidence": "MEDIUM_CONFIDENCE_VALUE",
            "signal_caution": "There is a value edge, but football variance remains material.",
        }
    return {
        "signal_label": "Strong value candidate",
        "signal_confidence": "HIGH_CONFIDENCE_VALUE",
        "signal_caution": "The model sees both a value edge and a clearer top outcome.",
    }


def _market_prediction_summary(markets: dict) -> dict:
    summary = {}
    for market, result in markets.items():
        probabilities = {
            key: round(float(value), 6)
            for key, value in (result.get("probabilities") or {}).items()
        }
        top_selection = max(probabilities, key=probabilities.get) if probabilities else None
        summary[market] = {
            "probabilities": probabilities,
            "top_selection": top_selection,
            "top_probability": None if top_selection is None else probabilities[top_selection],
            "model_weights_used": {
                key: round(float(value), 6)
                for key, value in (result.get("model_weights_used") or {}).items()
            },
            "disagreement": round(float(result.get("disagreement") or 0.0), 6),
            "channels": {
                name: {
                    "status": channel.get("status"),
                    "configured_weight": channel.get("configured_weight"),
                    "reason": channel.get("reason"),
                    "probabilities": channel.get("probabilities"),
                    "metadata": channel.get("metadata") or {},
                }
                for name, channel in (result.get("channels") or {}).items()
            },
            "excluded_models": result.get("excluded_models") or {},
        }
    return summary


def _prediction_missing_data(match: CanonicalMatch, bluebook_payload: dict) -> list[str]:
    missing = [] if match.odds else ["Current odds"]
    seen = set(missing)
    for market, result in (bluebook_payload.get("markets") or {}).items():
        for name, channel in (result.get("channels") or {}).items():
            if channel.get("status") != "UNAVAILABLE":
                continue
            label = f"{market} {name}: {channel.get('reason') or 'unavailable'}"
            if label not in seen:
                missing.append(label)
                seen.add(label)
    return missing


def _match_context(db: SQLiteStore, canonical_match_id: str) -> dict:
    match = db.get_match(canonical_match_id) if canonical_match_id else None
    if match is None:
        return {
            "home_team": None,
            "away_team": None,
            "kickoff_utc": None,
            "competition_id": None,
            "match_label": canonical_match_id,
        }
    kickoff = match.kickoff_utc.isoformat() if hasattr(match.kickoff_utc, "isoformat") else match.kickoff_utc
    return {
        "home_team": match.home_team_name,
        "away_team": match.away_team_name,
        "kickoff_utc": kickoff,
        "competition_id": match.competition_id,
        "match_label": f"{match.home_team_name} vs {match.away_team_name}",
    }


def _with_match_context(db: SQLiteStore, row: dict) -> dict:
    enriched = dict(row)
    if not enriched.get("match_label") and enriched.get("home_team") and enriched.get("away_team"):
        enriched["match_label"] = f"{enriched['home_team']} vs {enriched['away_team']}"
    if not enriched.get("match_label"):
        enriched.update(_match_context(db, str(enriched.get("canonical_match_id") or "")))
    return enriched


def _review_summary(payload: dict) -> dict:
    return {
        "canonical_match_id": payload.get("canonical_match_id") or payload.get("_stored", {}).get("canonical_match_id"),
        "labels": payload.get("labels", []),
        "notes": payload.get("notes", []),
        "artifact_path": payload.get("artifact_path"),
        "created_at": payload.get("_stored", {}).get("created_at"),
    }


def _stored_prediction_calibration(predictions: list[dict], db: SQLiteStore) -> dict:
    buckets: dict[str, dict[str, float | int]] = {}
    for prediction in predictions:
        probabilities = prediction.get("probabilities") or {}
        if not probabilities:
            continue
        canonical_match_id = str(
            prediction.get("canonical_match_id") or prediction.get("_stored", {}).get("canonical_match_id") or ""
        )
        match = db.get_match(canonical_match_id)
        if match is None or match.home_goals is None or match.away_goals is None:
            continue
        top_selection = max(probabilities, key=probabilities.get)
        confidence = float(probabilities[top_selection])
        bucket_floor = int(confidence * 10) / 10
        bucket_key = f"{bucket_floor:.1f}-{min(bucket_floor + 0.1, 1.0):.1f}"
        actual = _actual_outcome(int(match.home_goals), int(match.away_goals))
        row = buckets.setdefault(
            bucket_key,
            {
                "count": 0,
                "confidence_sum": 0.0,
                "hit_count": 0,
            },
        )
        row["count"] = int(row["count"]) + 1
        row["confidence_sum"] = float(row["confidence_sum"]) + confidence
        row["hit_count"] = int(row["hit_count"]) + (1 if top_selection == actual else 0)

    result = {}
    for bucket_key, row in sorted(buckets.items()):
        count = int(row["count"])
        result[bucket_key] = {
            "count": count,
            "avg_confidence": round(float(row["confidence_sum"]) / count, 6),
            "accuracy": round(float(row["hit_count"]) / count, 6),
        }
    return result


def _paper_settlement_summary(payload: dict) -> dict:
    return {
        "run_status": payload["run_status"],
        "settled_count": len(payload.get("settled", [])),
        "still_open_count": len(payload.get("still_open", [])),
        "summary": payload.get("summary", {}),
        "artifact_path": payload.get("artifact_path"),
    }


def _quality_section(warnings: list[str], blocks: list[str]) -> dict:
    return {
        "status": "BLOCKED" if blocks else "WARN" if warnings else "PASS",
        "warnings": warnings,
        "blocks": blocks,
    }


def _signal_board_csv(rows: list[dict]) -> str:
    output = StringIO()
    fieldnames = [
        "canonical_match_id",
        "match_label",
        "kickoff_utc",
        "home_team",
        "away_team",
        "recommendation_flag",
        "signal_label",
        "signal_confidence",
        "top_selection",
        "top_probability",
        "over_under_2_5",
        "gg_ng",
        "value_selection",
        "edge_selected",
        "edge_home",
        "home_expected_goals",
        "away_expected_goals",
        "training_source",
        "review_labels",
        "artifact_path",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        review = row.get("review") or {}
        writer.writerow(
            {
                "canonical_match_id": row.get("canonical_match_id"),
                "match_label": row.get("match_label"),
                "kickoff_utc": row.get("kickoff_utc"),
                "home_team": row.get("home_team"),
                "away_team": row.get("away_team"),
                "recommendation_flag": row.get("recommendation_flag"),
                "signal_label": row.get("signal_label"),
                "signal_confidence": row.get("signal_confidence"),
                "top_selection": row.get("top_selection"),
                "top_probability": row.get("top_probability"),
                "over_under_2_5": _market_probability_label(row.get("over_under_2_5")),
                "gg_ng": _market_probability_label(row.get("gg_ng")),
                "value_selection": row.get("value_selection"),
                "edge_selected": row.get("edge_selected"),
                "edge_home": row.get("edge_home"),
                "home_expected_goals": row.get("home_expected_goals"),
                "away_expected_goals": row.get("away_expected_goals"),
                "training_source": row.get("training_source"),
                "review_labels": "|".join(review.get("labels", [])),
                "artifact_path": row.get("artifact_path"),
            }
        )
    return output.getvalue()


def _market_probability_label(probabilities: dict | None) -> str:
    if not probabilities:
        return ""
    selection = max(probabilities, key=probabilities.get)
    return f"{selection}:{float(probabilities[selection]):.3f}"


def _decimal_odds_for_selection(prediction: dict, selection: str) -> float | None:
    odds = prediction.get("raw_market_odds", {})
    key = selection.lower()
    if key in odds:
        return float(odds[key])
    if selection == "HOME" and "home" in odds:
        return float(odds["home"])
    if selection == "DRAW" and "draw" in odds:
        return float(odds["draw"])
    if selection == "AWAY" and "away" in odds:
        return float(odds["away"])
    market_probabilities = prediction.get("market_probabilities", {})
    probability = market_probabilities.get(selection)
    if probability:
        return round(1.0 / float(probability), 6)
    return None


def _paper_bet_id(canonical_match_id: str, selection_key: str) -> str:
    return f"paper:{canonical_match_id}:{selection_key}"


def _provider_error_payload(exc: ProviderError) -> dict:
    status = "BLOCKED_CONFIG" if exc.category == "CONFIG" else "BLOCKED_PROVIDER"
    return {
        "run_status": status,
        "provider": exc.provider,
        "category": exc.category,
        "status_code": exc.status_code,
        "retryable": exc.retryable,
        "reason": exc.safe_message,
        "redacted_url": exc.redacted_url,
        "data_status": UpstreamStatus.UNAVAILABLE.value,
    }


def _provider_normalization_error(provider: str, raw_snapshot_path: str) -> dict:
    return {
        "run_status": "BLOCKED_PROVIDER",
        "provider": provider,
        "category": NORMALIZATION,
        "status_code": None,
        "retryable": False,
        "reason": "Provider payload normalization failed.",
        "raw_snapshot_path": raw_snapshot_path,
        "data_status": UpstreamStatus.UNAVAILABLE.value,
    }


def _payload_count(payload) -> int | None:
    if isinstance(payload, list):
        return len(payload)
    if not isinstance(payload, dict):
        return None
    for key in ("matches", "response", "events", "fixtures"):
        value = payload.get(key)
        if isinstance(value, list):
            return len(value)
    return None


def _artifact_freshness(
    path: Path,
    *,
    timestamp_paths: tuple[tuple[str, ...], ...],
    max_age_minutes: int,
) -> dict:
    base = {
        "artifact_path": str(path),
        "max_age_minutes": max_age_minutes,
    }
    if not path.exists():
        return base | {
            "status": "MISSING",
            "timestamp": None,
            "age_minutes": None,
            "reason": "Required live artifact is missing. Run live-sync first.",
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return base | {
            "status": "INVALID",
            "timestamp": None,
            "age_minutes": None,
            "reason": f"Live artifact is not valid JSON: {exc}",
        }
    timestamp = None
    for timestamp_path in timestamp_paths:
        value = _nested_value(payload, timestamp_path)
        if value:
            timestamp = str(value)
            break
    if timestamp is None:
        return base | {
            "status": "UNKNOWN_TIMESTAMP",
            "timestamp": None,
            "age_minutes": None,
            "reason": "Live artifact has no freshness timestamp. Run live-sync again.",
        }
    try:
        observed_at = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return base | {
            "status": "INVALID_TIMESTAMP",
            "timestamp": timestamp,
            "age_minutes": None,
            "reason": "Live artifact timestamp is not ISO-8601 parseable.",
        }
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=UTC)
    age_minutes = round(max(0.0, (datetime.now(UTC) - observed_at).total_seconds() / 60.0), 3)
    if age_minutes > max_age_minutes:
        return base | {
            "status": "STALE",
            "timestamp": observed_at.isoformat(),
            "age_minutes": age_minutes,
            "reason": f"Live artifact is {age_minutes} minutes old; max allowed is {max_age_minutes}.",
        }
    return base | {
        "status": "FRESH",
        "timestamp": observed_at.isoformat(),
        "age_minutes": age_minutes,
        "reason": "Live artifact is inside the freshness window.",
    }


def _latest_artifact_summary(path: Path, *, timestamp_paths: tuple[tuple[str, ...], ...]) -> dict:
    base = {"artifact_path": str(path), "generated_at": None}
    if not path.exists():
        return base | {"status": "MISSING", "summary": "No previous production run artifact exists."}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return base | {"status": "BLOCKED", "summary": f"Latest artifact is invalid JSON: {exc}"}
    timestamp = None
    for timestamp_path in timestamp_paths:
        value = _nested_value(payload, timestamp_path)
        if value:
            timestamp = str(value)
            break
    run_status = str(payload.get("run_status", "UNKNOWN"))
    status = "READY" if run_status == "READY" else "WARN"
    summary = f"Latest production run status is {run_status}."
    return base | {
        "status": status,
        "summary": summary,
        "generated_at": timestamp,
    }


def _api_auth_check(app_env: str, configured: bool) -> dict:
    if configured:
        return {
            "check": "operator_api_key",
            "status": "READY",
            "summary": "SIGNAL_XI_API_KEY is configured for mutating API routes.",
            "configured": True,
        }
    if app_env.lower() == "production":
        return {
            "check": "operator_api_key",
            "status": "BLOCKED",
            "summary": "APP_ENV=production requires SIGNAL_XI_API_KEY before exposing write routes.",
            "configured": False,
        }
    return {
        "check": "operator_api_key",
        "status": "WARN",
        "summary": "SIGNAL_XI_API_KEY is not configured; write routes are open for local development.",
        "configured": False,
    }


def _read_json_if_exists(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _valid_manifest_rows(manifest: dict[str, Any], errors: list[str]) -> list[dict]:
    rows = manifest.get("files", [])
    if not isinstance(rows, list):
        errors.append("Backup manifest files field is not a list.")
        return []
    valid_rows = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"Manifest row {index} is not an object.")
            continue
        missing = [key for key in ("path", "sha256", "size_bytes") if key not in row]
        if missing:
            errors.append(f"Manifest row {index} is missing fields: {', '.join(missing)}.")
            continue
        try:
            size = int(row["size_bytes"])
        except (TypeError, ValueError):
            errors.append(f"Manifest row {index} has invalid size_bytes.")
            continue
        if size < 0:
            errors.append(f"Manifest row {index} has negative size_bytes.")
            continue
        digest = str(row["sha256"])
        if len(digest) != 64 or any(char not in "0123456789abcdefABCDEF" for char in digest):
            errors.append(f"Manifest row {index} has invalid sha256.")
            continue
        valid_rows.append(row | {"size_bytes": size, "sha256": digest.lower(), "path": str(row["path"])})
    return valid_rows


def _safe_backup_member_parts(member: str, errors: list[str]) -> tuple[str, ...] | None:
    normalized = member.replace("\\", "/")
    parts = tuple(part for part in normalized.split("/") if part)
    if member != normalized:
        errors.append(f"Unsafe backup member uses backslashes: {member}")
        return None
    if not parts:
        errors.append("Unsafe backup member is empty.")
        return None
    if normalized.startswith("/") or normalized.startswith("//"):
        errors.append(f"Unsafe absolute backup member: {member}")
        return None
    if len(parts[0]) == 2 and parts[0][1] == ":":
        errors.append(f"Unsafe Windows drive backup member: {member}")
        return None
    if any(part in {".", ".."} for part in parts):
        errors.append(f"Unsafe path traversal backup member: {member}")
        return None
    if parts[0] not in {"data", "reports"}:
        errors.append(f"Unexpected backup member root: {member}")
        return None
    return parts


def _dry_restore_summary(restore_root: Path) -> dict:
    sqlite_checks = []
    for db_path in sorted(restore_root.rglob("*.db")):
        result = "not_checked"
        error = None
        try:
            connection = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
            try:
                result = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
            finally:
                connection.close()
        except sqlite3.DatabaseError as exc:
            result = "error"
            error = str(exc)
        sqlite_checks.append(
            {
                "path": db_path.relative_to(restore_root).as_posix(),
                "integrity_check": result,
                "error": error,
            }
        )
    return {
        "status": "READY"
        if all(row["integrity_check"] == "ok" for row in sqlite_checks)
        else "BLOCKED"
        if sqlite_checks
        else "READY",
        "data_root_present": (restore_root / "data").exists(),
        "reports_root_present": (restore_root / "reports").exists(),
        "sqlite_integrity_checks": sqlite_checks,
    }


def _backup_verify_payload(
    backup_path: Path,
    errors: list[str],
    verified_files: list[dict],
    *,
    dry_restore: dict | None = None,
) -> dict:
    if dry_restore and dry_restore["status"] != "READY":
        errors.append("Dry restore SQLite integrity check failed.")
    return {
        "run_status": "READY" if not errors else "BLOCKED",
        "generated_at": datetime.now(UTC).isoformat(),
        "backup_path": str(backup_path),
        "verified_file_count": len(verified_files),
        "verified_files": verified_files,
        "dry_restore": dry_restore,
        "errors": errors,
        "data_status": UpstreamStatus.READY.value if not errors else UpstreamStatus.UNAVAILABLE.value,
    }


def _signal_digest_markdown(payload: dict) -> str:
    lines = [
        "# Signal XI Digest",
        "",
        f"Generated: {payload['generated_at']}",
        f"Production status: {payload.get('production_status')}",
        f"Readiness status: {payload.get('readiness_status')}",
        "",
        "## Weekly Review",
    ]
    previous = payload.get("previous_7_days", {})
    paper_roi = previous.get("paper_roi", {})
    lines.extend(
        [
            f"- Reviewed since: {previous.get('reviewed_since')}",
            f"- Paper bets reviewed: {paper_roi.get('bet_count', 0)}",
            f"- Paper P/L: {paper_roi.get('profit_loss', 0.0)}",
            f"- Paper ROI: {paper_roi.get('roi', 0.0)}",
            "",
        ]
    )
    lines.extend(
        [
        "## Board",
        ]
    )
    counts = payload.get("board_counts", {})
    lines.extend(
        [
            f"- Total predictions: {counts.get('total_predictions', 0)}",
            f"- Value candidates: {counts.get('value_candidates', 0)}",
            f"- No signal / watch: {counts.get('no_signal_or_watch', payload.get('no_signal_count', 0))}",
            "",
            "## Staking",
        ]
    )
    staking = payload.get("staking", {})
    lines.extend(
        [
            f"- Decisions: {staking.get('decision_count', 0)}",
            f"- Total stake: {staking.get('total_stake', 0.0)}",
            f"- Exposure fraction: {staking.get('total_exposure_fraction', 0.0)}",
            "",
            "## Picks",
        ]
    )
    decisions = payload.get("staking_decisions", [])
    if not decisions:
        lines.append("No staking decisions. No bet / no signal.")
    else:
        for decision in decisions:
            lines.append(
                "- "
                f"{decision.get('match_label') or decision.get('canonical_match_id')} | "
                f"{_selection_label(decision, decision.get('selection_key'))} | "
                f"odds {decision.get('decimal_odds')} | "
                f"stake {decision.get('stake_amount')} | "
                f"edge {decision.get('edge')}"
            )
    lines.extend(
        [
            "",
            "## All Games",
            "| Match | Kickoff UTC | Signal | 1X2 | O/U 2.5 | GG/NG | Odds | Stake | Edge | xG |",
            "|---|---:|---|---|---|---|---:|---:|---:|---:|",
        ]
    )
    for game in payload.get("all_games", []):
        signal = "EV" if game.get("is_value_candidate") else "No bet"
        lines.append(
            "| "
            f"{game.get('match_label') or game.get('canonical_match_id')} | "
            f"{game.get('kickoff_utc') or ''} | "
            f"{signal} / {game.get('signal_label') or game.get('recommendation_flag')} | "
            f"{game.get('selection_label') or ''} | "
            f"{_market_probability_label(game.get('over_under_2_5'))} | "
            f"{_market_probability_label(game.get('gg_ng'))} | "
            f"{game.get('decimal_odds') or ''} | "
            f"{game.get('stake_amount') or ''} | "
            f"{game.get('edge_selected') or ''} | "
            f"{game.get('home_expected_goals') or ''}-{game.get('away_expected_goals') or ''} |"
        )
    paper = payload.get("paper_bets") or {}
    settlement = payload.get("paper_settlement") or {}
    after = settlement.get("after") or settlement.get("before") or {}
    lines.extend(
        [
            "",
            "## Paper Ledger",
            f"- Placed: {paper.get('placed_count', 0)}",
            f"- Skipped: {paper.get('skipped_count', 0)}",
            f"- Settled this check: {after.get('settled_count', 0)}",
            f"- Still open: {after.get('still_open_count', 0)}",
            "",
            "## Source Artifacts",
        ]
    )
    for name, path in payload.get("source_artifacts", {}).items():
        lines.append(f"- {name}: {path}")
    lines.append("")
    return "\n".join(lines)


def _selection_label(row: dict, selection: object) -> str | None:
    key = str(selection or "")
    if key == "HOME":
        return row.get("home_team") or "Home"
    if key == "AWAY":
        return row.get("away_team") or "Away"
    if key == "DRAW":
        return "Draw"
    return key or None


def _nested_value(payload: dict, path: tuple[str, ...]):
    value = payload
    for part in path:
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value
