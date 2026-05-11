"""Operational audit routes."""

from __future__ import annotations

from fastapi import APIRouter

from fp.api.services import service

router = APIRouter(prefix="/audits", tags=["audits"])


@router.get("/data-quality")
def data_quality() -> dict:
    return service.data_quality_audit()
