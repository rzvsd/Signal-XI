"""Read-only operator dashboard routes."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from fp.api.operator_static import OPERATOR_DASHBOARD_HTML
from fp.api.services import service
from fp.storage.artifacts import ArtifactStore

router = APIRouter(tags=["operator"])


ARTIFACTS: dict[str, tuple[str, ...]] = {
    "readiness": ("production_readiness/latest.json",),
    "production_run": ("production_run/latest.json",),
    "signal_digest": ("signal_digest/latest.json",),
    "performance": ("performance/latest.json",),
    "ensemble_optimizer": ("ensemble_optimizer/latest.json",),
    "one_x_two_strategy_lab": ("experiments/1x2_strategy_lab/latest.json",),
    "one_x_two_meta_stack": ("experiments/1x2_meta_stack/latest.json",),
    "accepted_strategies": ("accepted_strategies/ou_btts_locked_latest.json",),
    "model_health": ("model_health/latest.json",),
    "data_quality": ("data_quality/latest.json",),
    "backup_latest": ("backups/latest.json",),
    "backup_verify": ("backups/verify_latest.json",),
    "scheduler_latest": (
        "scheduler/latest.json",
        "scheduled_task/latest.json",
        "windows_task/latest.json",
    ),
    "scheduler_registration": ("scheduler/task_registration_latest.json",),
}


@router.get("/operator", response_class=HTMLResponse, include_in_schema=False)
def operator_dashboard() -> HTMLResponse:
    return HTMLResponse(OPERATOR_DASHBOARD_HTML)


@router.get("/operator/state")
def operator_state() -> dict[str, Any]:
    store = ArtifactStore()
    artifacts = {
        name: _read_latest_artifact(store.report_dir, candidates)
        for name, candidates in ARTIFACTS.items()
    }
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "artifacts": artifacts,
    }


@router.post("/operator/run-now")
def operator_run_now(bankroll: float = 1000, limit: int = 100, place_paper: bool = False) -> dict[str, Any]:
    now_ro = datetime.now(ZoneInfo("Europe/Bucharest")).date()
    date_from = now_ro.isoformat()
    date_to = (now_ro + timedelta(days=7)).isoformat()
    production = service.production_run(
        bankroll=bankroll,
        limit=limit,
        place_paper=place_paper,
        sync_first=True,
        date_from=date_from,
        date_to=date_to,
    )
    backup = service.production_backup()
    backup_verify = service.verify_backup()
    digest = service.signal_digest()
    return {
        "run_status": "READY"
        if all(item.get("run_status") == "READY" for item in (production, backup, backup_verify, digest))
        else "CHECK_ARTIFACTS",
        "generated_at": datetime.now(UTC).isoformat(),
        "fixture_window": {
            "date_from": date_from,
            "date_to": date_to,
            "timezone": "Europe/Bucharest",
        },
        "production_run": production,
        "backup": backup,
        "backup_verify": backup_verify,
        "signal_digest": digest,
    }


@router.get("/operator/rounds")
def operator_rounds(limit: int = 12) -> dict[str, Any]:
    return service.operator_rounds(limit=limit)


@router.get("/operator/round-backtest")
def operator_round_backtest(round_id: str | None = None) -> dict[str, Any]:
    return service.operator_round_backtest(round_id=round_id)


def _read_latest_artifact(report_dir: Path, candidates: tuple[str, ...]) -> dict[str, Any]:
    resolved_candidates = [report_dir / candidate for candidate in candidates]
    existing = next((path for path in resolved_candidates if path.exists()), None)
    display_path = _display_path(existing or resolved_candidates[0])
    if existing is None:
        return {
            "status": "MISSING",
            "path": display_path,
            "payload": None,
        }
    try:
        return {
            "status": "READY",
            "path": _display_path(existing),
            "payload": json.loads(existing.read_text(encoding="utf-8-sig")),
        }
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "status": "ERROR",
            "path": _display_path(existing),
            "error": str(exc),
            "payload": None,
        }


def _display_path(path: Path) -> str:
    return path.as_posix()
