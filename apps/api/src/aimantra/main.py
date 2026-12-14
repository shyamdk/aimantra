"""FastAPI application. Route handlers stay thin; domain modules own their logic."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from aimantra import __version__
from aimantra.core.config import get_settings
from aimantra.core.health import router as health_router
from aimantra.core.logging import configure_logging, get_logger
from aimantra.identity.routes import router as identity_router
from aimantra.identity.service import IdentityError

ERROR_STATUS = {"not_found": 404, "exists": 409, "last_owner": 409}
# Every router the app serves. The role-matrix test walks this list (docs/05 F1).
ROUTERS = (health_router, identity_router)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    app = FastAPI(
        title=settings.app_name, version=__version__, docs_url=None if settings.env == "studio" else "/docs"
    )
    log = get_logger("api")

    @app.middleware("http")
    async def request_id(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        structlog.contextvars.bind_contextvars(request_id=rid)
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
        response.headers["x-request-id"] = rid
        if not request.url.path.startswith("/health"):
            log.info("request", method=request.method, path=request.url.path, status=response.status_code)
        return response

    @app.exception_handler(IdentityError)
    async def identity_error(_request: Request, exc: IdentityError) -> JSONResponse:
        return JSONResponse(
            {"detail": str(exc), "code": exc.code}, status_code=ERROR_STATUS.get(exc.code, 400)
        )

    for router in ROUTERS:
        app.include_router(router)
    return app


app = create_app()
