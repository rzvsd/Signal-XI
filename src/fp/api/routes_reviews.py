"""Post-match review routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get("/history")
def review_history(limit: int = 50) -> dict:
    return service.review_history(limit=limit)


@router.get("/{match_id}")
def review(match_id: str) -> dict:
    return service.review(match_id)
