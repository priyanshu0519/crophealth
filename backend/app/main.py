from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import app.models
from app.api.routes import (
    admin,
    analytics,
    auth,
    farms,
    fields,
    location,
    ndvi,
    processing_jobs,
    reports,
    satellite_images,
    segmentation,
    sharing,
    users,
)
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.logging import logger
from app.core.storage import storage_service
from app.services.seed_service import seed_demo_data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    try:
        storage_service.ensure_bucket()
    except Exception as exc:
        logger.warning("Object storage bucket initialization deferred: %s", exc)
    db = SessionLocal()
    try:
        seed_demo_data(db)
    finally:
        db.close()
    logger.info("Backend startup complete (dialect=%s).", engine.dialect.name)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    docs_url = "/docs" if settings.app_env != "production" else None
    redoc_url = "/redoc" if settings.app_env != "production" else None

    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Geospatial crop health monitoring, NDVI analytics, and U-Net stress region segmentation API.",
        docs_url=docs_url,
        redoc_url=redoc_url,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
    )

    @application.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self)"
        if request.url.path.startswith("/api/auth"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(Exception)
    async def safe_unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled server exception: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected internal error occurred."},
        )

    @application.get("/api/health", tags=["System"])
    def public_health() -> dict[str, str]:
        return {"status": "ok"}

    prefix = settings.api_v1_prefix
    application.include_router(auth.router, prefix=prefix)
    application.include_router(users.router, prefix=prefix)
    application.include_router(farms.router, prefix=prefix)
    application.include_router(fields.router, prefix=prefix)
    application.include_router(location.router, prefix=prefix)
    application.include_router(satellite_images.router, prefix=prefix)
    application.include_router(processing_jobs.router, prefix=prefix)
    application.include_router(ndvi.router, prefix=prefix)
    application.include_router(segmentation.router, prefix=prefix)
    application.include_router(analytics.router, prefix=prefix)
    application.include_router(reports.router, prefix=prefix)
    application.include_router(sharing.router, prefix=prefix)
    application.include_router(admin.router, prefix=prefix)

    return application


app = create_app()
