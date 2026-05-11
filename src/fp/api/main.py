"""FastAPI entrypoint for Signal XI."""

from __future__ import annotations

from hmac import compare_digest

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from fp import __version__
from fp.api.routes_audit import router as audit_router
from fp.api.routes_health import router as health_router
from fp.api.routes_ingestion import router as ingestion_router
from fp.api.routes_live import router as live_router
from fp.api.routes_matches import router as matches_router
from fp.api.routes_operator import router as operator_router
from fp.api.routes_operations import router as operations_router
from fp.api.routes_paper_bets import router as paper_bets_router
from fp.api.routes_predictions import router as predictions_router
from fp.api.routes_reviews import router as reviews_router
from fp.config import load_settings


PUBLIC_PRODUCTION_PATHS = {"/health", "/operator"}


def create_app() -> FastAPI:
    settings = load_settings()
    api = FastAPI(
        title="Signal XI API",
        version=__version__,
        description="Stable product API for fixtures, predictions, model health, and reviews.",
    )

    @api.middleware("http")
    async def require_operator_key(request, call_next):
        production_mode = settings.app_env.lower() == "production"
        protected_method = request.method in {"POST", "PUT", "PATCH", "DELETE"}
        protected_path = production_mode and request.url.path not in PUBLIC_PRODUCTION_PATHS
        if protected_method or protected_path:
            if production_mode and not settings.signal_xi_api_key:
                return JSONResponse(
                    status_code=503,
                    content={
                        "detail": "Production API routes require SIGNAL_XI_API_KEY before they are enabled."
                    },
                )
            if settings.signal_xi_api_key:
                provided = request.headers.get("x-signal-xi-key", "")
                if compare_digest(provided, settings.signal_xi_api_key):
                    return await call_next(request)
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing or invalid Signal XI operator API key."},
                )
        return await call_next(request)

    api.include_router(health_router)
    api.include_router(matches_router)
    api.include_router(predictions_router)
    api.include_router(reviews_router)
    api.include_router(ingestion_router)
    api.include_router(audit_router)
    api.include_router(paper_bets_router)
    api.include_router(operations_router)
    api.include_router(live_router)
    api.include_router(operator_router)
    return api


app = create_app()
