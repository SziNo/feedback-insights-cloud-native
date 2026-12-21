"""The FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from feedback_insights.db import create_db_engine
from feedback_insights.errors import install_error_handlers
from feedback_insights.middleware import RequestMiddleware
from feedback_insights.routes import (
    auth,
    digests,
    feedback,
    health,
    imports,
    reprocess,
    stats,
    users,
)
from feedback_insights.settings import Settings

# Everything the frontend calls lives under /api: CloudFront sends /api/* to the
# backend and everything else to the static frontend.
api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(imports.router)
api_router.include_router(feedback.router)
api_router.include_router(feedback.lists_router)
api_router.include_router(reprocess.router)
api_router.include_router(digests.router)
api_router.include_router(stats.router)


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The engine connects lazily: the app starts even while the database is
        # down, and /readyz reports it, instead of a crash loop.
        app.state.engine = create_db_engine(settings)
        try:
            yield
        finally:
            app.state.engine.dispose()

    app = FastAPI(
        title="Feedback Insights API",
        lifespan=lifespan,
        # The API docs stay under /api too, so they work through CloudFront.
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.include_router(health.router)
    app.include_router(api_router)
    install_error_handlers(app)
    app.add_middleware(
        RequestMiddleware,
        routes=app.router.routes,
        trusted_proxies=settings.trusted_proxy_cidrs,
    )
    return app
