"""Prediction routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(prefix="/predictions", tags=["predictions"])


@router.get("/history")
def prediction_history(limit: int = 50) -> dict:
    return service.prediction_history(limit=limit)


@router.get("/signal-board")
def signal_board(limit: int = 50) -> dict:
    return service.signal_board(limit=limit)


@router.get("/staking-plan")
def staking_plan(
    bankroll: float,
    limit: int = 50,
    kelly_multiplier: float = 0.25,
    max_stake_fraction: float = 0.01,
) -> dict:
    return service.staking_plan(
        bankroll=bankroll,
        limit=limit,
        kelly_multiplier=kelly_multiplier,
        max_stake_fraction=max_stake_fraction,
    )


@router.get("/matchup")
def predict_matchup(
    home: str,
    away: str,
    kickoff_utc: str | None = None,
    odds_home: float | None = None,
    odds_draw: float | None = None,
    odds_away: float | None = None,
) -> dict:
    return service.predict_matchup(
        home=home,
        away=away,
        kickoff_utc=kickoff_utc,
        odds_home=odds_home,
        odds_draw=odds_draw,
        odds_away=odds_away,
    )


@router.get("/{match_id}")
def prediction(match_id: str) -> dict:
    return service.prediction(match_id)
