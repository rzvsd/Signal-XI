"""End-to-end operating run routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(prefix="/operations", tags=["operations"])


@router.get("/production-readiness")
def production_readiness() -> dict:
    return service.production_readiness()


@router.post("/backup")
def production_backup() -> dict:
    return service.production_backup()


@router.get("/backup/verify")
def verify_backup(backup_path: str | None = None) -> dict:
    return service.verify_backup(backup_path=backup_path)


@router.get("/signal-digest")
def signal_digest() -> dict:
    return service.signal_digest()


@router.get("/performance-report")
def performance_report() -> dict:
    return service.performance_report()


@router.post("/ensemble-optimizer")
def ensemble_optimizer(
    epochs: int = 100,
    markets: str = "1X2,OU_2_5,BTTS",
    season_ids: str = "season:2023-2024,season:2024-2025,season:2025-2026",
    competition_id: str = "competition:eng:premier-league",
    min_train_matches: int = 120,
    seed: int = 11,
    max_test_matches: int | None = None,
) -> dict:
    return service.ensemble_optimizer(
        epochs=epochs,
        markets=[market.strip() for market in markets.split(",") if market.strip()],
        season_ids=[season.strip() for season in season_ids.split(",") if season.strip()],
        competition_id=competition_id,
        min_train_matches=min_train_matches,
        seed=seed,
        max_test_matches=max_test_matches,
    )


@router.post("/pre-bet-run")
def pre_bet_run(
    bankroll: float,
    limit: int = 50,
    place_paper: bool = False,
    require_live: bool = False,
) -> dict:
    return service.pre_bet_run(
        bankroll=bankroll,
        limit=limit,
        place_paper=place_paper,
        require_live=require_live,
    )


@router.post("/production-run")
def production_run(
    bankroll: float,
    limit: int = 50,
    place_paper: bool = False,
    sync_first: bool = True,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    return service.production_run(
        bankroll=bankroll,
        limit=limit,
        place_paper=place_paper,
        sync_first=sync_first,
        date_from=date_from,
        date_to=date_to,
    )
