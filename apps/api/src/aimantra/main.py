"""FastAPI application. Route handlers stay thin; domain modules own their logic."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from aimantra import __version__
from aimantra.assets.routes import router as assets_router
from aimantra.audio.routes import router as audio_router
from aimantra.channels.routes import router as channel_router
from aimantra.core.config import get_settings
from aimantra.core.errors import AppError
from aimantra.core.flags import router as flags_router
from aimantra.core.health import router as health_router
from aimantra.core.logging import configure_logging, get_logger
from aimantra.editorial.routes import router as editorial_router
from aimantra.identity.routes import router as identity_router
from aimantra.identity.service import IdentityError
from aimantra.render.routes import router as render_router
from aimantra.research.routes import router as research_router
from aimantra.topics.routes import router as topics_router
from aimantra.trends.routes import router as trends_router

ERROR_STATUS = {"not_found": 404, "exists": 409, "last_owner": 409}
# Every router the app serves. The role-matrix test walks this list (docs/05 F1).
ROUTERS = (
    health_router,
    identity_router,
    channel_router,
    flags_router,
    trends_router,
    topics_router,
    research_router,
    editorial_router,
    assets_router,
    audio_router,
    render_router,
)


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

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "code": exc.code}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = field_errors(exc)
        first = errors[0]
        detail = f"{first['field'] or 'Request'}: {first['message']}" if errors else "Invalid request."
        if len(errors) > 1:
            detail += f" (and {len(errors) - 1} more)"
        return JSONResponse({"detail": detail, "errors": errors}, status_code=422)

    for router in ROUTERS:
        app.include_router(router)
    return app


FRIENDLY: dict[str, str] = {
    "greater_than_equal": "must be at least {ge}",
    "less_than_equal": "must be at most {le}",
    "string_too_short": "can't be empty",
    "string_too_long": "must be at most {max_length} characters",
    "too_long": "can have at most {max_length} items",
    "extra_forbidden": "isn't a known field",
    "missing": "is required",
    "enum": "must be one of: {expected}",
    "literal_error": "must be {expected}",
    "int_parsing": "must be a whole number",
}


def field_errors(exc: RequestValidationError) -> list[dict[str, str]]:
    """Pydantic errors as {field, message} in plain words, e.g. target_seconds: must be at least 15."""
    out = []
    for e in exc.errors():
        loc = [str(p) for p in e.get("loc", ()) if p not in ("body", "query", "path")]
        kind, ctx = str(e.get("type", "")), e.get("ctx") or {}
        msg = str(e.get("msg", "invalid")).removeprefix("Value error, ")
        if kind == "string_pattern_mismatch" and "#" in str(ctx.get("pattern", "")):
            msg = "must be a colour like #1a2b3c"
        elif kind in FRIENDLY:
            try:
                msg = FRIENDLY[kind].format(**{k: str(v) for k, v in ctx.items()})
            except KeyError:
                pass
        out.append({"field": ".".join(loc), "message": msg})
    return out


app = create_app()
