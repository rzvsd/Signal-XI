"""Live provider sync routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(prefix="/live", tags=["live"])


@router.get("/provider-readiness")
def provider_readiness() -> dict:
    return service.provider_readiness()


@router.get("/freshness")
def live_freshness() -> dict:
    return service.live_freshness()


@router.post("/sync")
def live_sync(
    competition_code: str | None = None,
    sport_key: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    return service.live_sync(
        competition_code=competition_code,
        sport_key=sport_key,
        date_from=date_from,
        date_to=date_to,
    )


@router.post("/fixtures/football-data-org")
def football_data_org_fixtures(
    competition_code: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    return service.sync_football_data_org_fixtures(
        competition_code=competition_code,
        date_from=date_from,
        date_to=date_to,
    )


@router.post("/odds")
def odds(sport_key: str | None = None, regions: str | None = None, markets: str = "h2h") -> dict:
    return service.sync_odds(sport_key=sport_key, regions=regions, markets=markets)


@router.get("/odds-history")
def odds_history(limit: int = 100) -> dict:
    return service.odds_history(limit=limit)


@router.post("/predictions")
def predict_live_odds(limit: int = 50) -> dict:
    return service.predict_live_odds(limit=limit)


@router.post("/fixtures/api-football")
def api_football_fixtures(
    league: int | None = None,
    season: int | None = None,
    next_count: int | None = None,
) -> dict:
    return service.sync_api_football_fixtures(league=league, season=season, next_count=next_count)
