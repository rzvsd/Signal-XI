"""Paper-bet tracking routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(prefix="/paper-bets", tags=["paper-bets"])


@router.post("/place-from-plan")
def place_from_plan(bankroll: float, limit: int = 50) -> dict:
    return service.place_paper_bets_from_plan(bankroll=bankroll, limit=limit)


@router.get("")
def list_paper_bets(status: str | None = None, limit: int = 100) -> dict:
    return service.paper_bets(status=status, limit=limit)


@router.post("/settle")
def settle_paper_bets(limit: int = 100) -> dict:
    return service.settle_paper_bets(limit=limit)
