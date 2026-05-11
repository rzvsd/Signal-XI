"""Health and model-health routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    return service.health()


@router.get("/model-health")
def model_health() -> dict:
    return service.model_health()
