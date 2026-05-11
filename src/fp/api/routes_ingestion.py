"""Ingestion and research-lab routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.post("/football-data")
def ingest_football_data(
    season_code: str,
    season_label: str,
    league_code: str,
    country_code: str = "eng",
) -> dict:
    return service.ingest_football_data(
        season_code=season_code,
        season_label=season_label,
        league_code=league_code,
        country_code=country_code,
    )


@router.post("/football-data-batch")
def ingest_football_data_batch(
    season_code: str,
    season_label: str,
    league_codes: str,
    country_code: str = "eng",
) -> dict:
    return service.ingest_football_data_batch(
        season_code=season_code,
        season_label=season_label,
        league_codes=[code.strip() for code in league_codes.split(",") if code.strip()],
        country_code=country_code,
    )


@router.post("/statsbomb-xg/{match_id}")
def statsbomb_xg(match_id: str) -> dict:
    return service.statsbomb_xg_events(match_id)


@router.post("/statsbomb-open-competitions")
def statsbomb_open_competitions() -> dict:
    return service.statsbomb_open_competitions()


@router.post("/statsbomb-open-matches")
def statsbomb_open_matches(competition_id: int, season_id: int) -> dict:
    return service.statsbomb_open_matches(competition_id=competition_id, season_id=season_id)
