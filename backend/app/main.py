from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.db import get_database, init_database
from app.errors import ApiError
from app.security import csrf
from app.security.redaction import install_log_redaction
from app.services import sessions
from app.telegram.service import TelegramService, build_telegram_service, set_telegram_service

log = logging.getLogger("sentinelgate")


def run_migrations(url: str) -> None:
    from alembic.config import Config

    from alembic import command

    here = Path(__file__).resolve().parent.parent
    cfg = Config(str(here / "alembic.ini"))
    cfg.set_main_option("script_location", str(here / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


def create_app(*, telegram: TelegramService | None = None, start_workers: bool = True,
               migrate: bool | None = None) -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    install_log_redaction()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = get_database()
        if migrate if migrate is not None else settings.environment == "development":
            run_migrations(db.url)
        tg = telegram or build_telegram_service(settings)
        set_telegram_service(tg)
        worker = None
        if start_workers and settings.telegram_mode == "polling":
            from app.telegram.polling import PollingWorker

            worker = PollingWorker(tg)
            worker.start()
        log.info("SentinelGate started env=%s telegram_mode=%s", settings.environment, settings.telegram_mode)
        yield
        if worker:
            worker.stop()

    app = FastAPI(title="SentinelGate API", version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs" if settings.environment != "production" else None,
                  redoc_url=None, openapi_url="/api/openapi.json" if settings.environment != "production" else None)

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        request.state.request_id = str(uuid.uuid4())
        err = csrf.check(request.method, request.url.path, request.headers.get("origin"),
                         request.cookies.get(sessions.cookie_name(sessions.CSRF_COOKIE)),
                         request.headers.get(csrf.HEADER))
        if err:
            msg = ("Request origin not allowed." if err == "origin_not_allowed"
                   else "Security token missing or invalid. Refresh the page and try again.")
            response = JSONResponse({"error": {"code": err, "message": msg}}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            if not request.url.path.startswith("/api/docs"):
                response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        else:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(_: Request, exc: ApiError):
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        body = {"error": {"code": exc.code, "message": exc.message, **exc.extra}}
        if exc.retry_after:
            body["error"]["retry_after"] = exc.retry_after
        return JSONResponse(body, status_code=exc.status, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError):
        fields = {}
        for e in exc.errors():
            loc = [str(p) for p in e.get("loc", []) if p not in ("body", "query", "path")]
            fields[".".join(loc) or "request"] = e.get("msg", "Invalid value")
        return JSONResponse({"error": {"code": "validation_error", "message": "Invalid request.", "fields": fields}},
                            status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(_: Request, exc: StarletteHTTPException):
        return JSONResponse({"error": {"code": "http_error", "message": str(exc.detail)}}, status_code=exc.status_code)

    @app.exception_handler(OperationalError)
    async def db_unavailable(_: Request, exc: OperationalError):
        log.error("database operational error: %s", type(exc).__name__)
        return JSONResponse({"error": {"code": "service_unavailable",
                                       "message": "The service is temporarily unavailable. Please try again."}},
                            status_code=503, headers={"Retry-After": "5"})

    @app.exception_handler(SQLAlchemyError)
    async def db_error(_: Request, exc: SQLAlchemyError):
        log.error("database error: %s", type(exc).__name__)
        return JSONResponse({"error": {"code": "internal_error", "message": "An internal error occurred."}},
                            status_code=500)

    from app.api import account, admin, auth
    from app.api import telegram as telegram_api

    app.include_router(auth.router)
    app.include_router(account.router)
    app.include_router(telegram_api.router)
    app.include_router(admin.router)
    if settings.is_dev_outbox:
        from app.api import dev

        app.include_router(dev.router)

    @app.get("/api/health", tags=["health"])
    def liveness():
        return {"status": "ok"}

    dist = settings.serve_frontend_dist
    if dist and Path(dist).is_dir():
        root = Path(dist).resolve()

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse({"error": {"code": "not_found", "message": "Not found."}}, status_code=404)
            candidate = (root / full_path).resolve()
            if full_path and candidate.is_file() and root in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(root / "index.html")

    return app


def factory() -> FastAPI:
    init_database(get_settings().database_url)
    return create_app()


# Run with: uvicorn app.main:factory --factory
