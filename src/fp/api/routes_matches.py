"""Match routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(prefix="/matches", tags=["matches"])


@router.get("/today")
def matches_today() -> dict:
    return service.matches_today()


@router.get("/upcoming")
def matches_upcoming() -> dict:
    return service.matches_upcoming()


@router.get("/stored")
def matches_stored() -> dict:
    return service.stored_matches()


@router.get("/teams")
def teams(search: str | None = None) -> dict:
    return service.teams(search)


@router.get("/team-identity")
def team_identity(search: str | None = None, limit: int = 100) -> dict:
    return service.team_identity_report(search=search, limit=limit)


@router.get("/league-personality")
def league_personality() -> dict:
    return service.league_personality()


@router.get("/{match_id}")
def match_detail(match_id: str) -> dict:
    return service.match_detail(match_id)
