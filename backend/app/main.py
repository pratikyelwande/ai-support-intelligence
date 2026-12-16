"""FastAPI application factory. Startup owns the database pool and local model."""

import json
import logging
import os
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ml.inference.intent import Predictor, load_model
from rag.runtime import Runtime
from rag.runtime import Unavailable as RagUnavailable

from . import auth, knowledge, responses, staff, tickets
from .analysis import SPEC, Analyzer, Unavailable
from .models import Chunk, Rule
from .schemas import ErrorEnvelope

logger = logging.getLogger("uvicorn.error")
LIMIT = 32768


def error(status: int, code: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code}}, status_code=status, headers=headers)


class RequestGuard:
    """Bound even chunked input before parsing. Never log queries, bodies or credentials."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = perf_counter()
        request_id = uuid4().hex
        status = 500
        started_response = False

        async def respond(message: Message) -> None:
            nonlocal status, started_response
            if message["type"] == "http.response.start":
                started_response = True
                status = message["status"]
                message["headers"].extend(
                    [
                        (b"x-request-id", request_id.encode()),
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                        (b"x-frame-options", b"DENY"),
                    ]
                )
            await send(message)

        try:
            body = bytearray()
            while True:
                part = await receive()
                if part["type"] == "http.disconnect":
                    return
                if len(body) + len(part["body"]) > LIMIT:
                    await error(413, "request_too_large")(scope, receive, respond)
                    return
                body.extend(part["body"])
                if not part.get("more_body"):
                    break
            sent = False

            async def replay() -> Message:
                nonlocal sent
                if sent:
                    return await receive()
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            await self.app(scope, replay, respond)
        except Exception as exc:  # noqa: BLE001 - outer ASGI error boundary
            # Framework tracebacks can include input, URLs and database details.
            logger.error(
                json.dumps(
                    {
                        "event": "request_failed",
                        "id": request_id,
                        "kind": type(exc).__name__,
                    }
                )
            )
            if started_response:
                raise RuntimeError("Response interrupted") from None
            await error(500, "internal_error")(scope, receive, respond)
        finally:
            logger.info(
                json.dumps(
                    {
                        "event": "request",
                        "id": request_id,
                        "route": getattr(scope.get("route"), "path", "unmatched"),
                        "status": status,
                        "duration_ms": round((perf_counter() - started) * 1000, 1),
                    }
                )
            )


def create_app(
    *,
    engine: Engine | None = None,
    secret: str | None = None,
    loader: Callable[[], Predictor | None] = load_model,
    timeout: float = 5,
    rag: Runtime | None = None,
) -> FastAPI:
    secret = secret or os.environ.get("JWT_SECRET", "")
    if len(secret.encode()) < 32:
        raise RuntimeError("Set JWT_SECRET to a random key of at least 32 bytes")
    database = (
        engine
        if engine is not None
        else create_engine(
            os.environ["DATABASE_URL"],
            pool_pre_ping=True,
            hide_parameters=True,
            pool_timeout=5,
            connect_args={"connect_timeout": 5},
        )
    )

    @asynccontextmanager
    async def lifecycle(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = database
        app.state.secret = secret
        app.state.dummy_hash = auth.hasher.hash(secrets.token_urlsafe())
        try:
            predictor = loader()
        except (OSError, ImportError, RuntimeError, ValueError, KeyError) as exc:
            logger.error(
                json.dumps({"event": "model_unavailable", "kind": type(exc).__name__})
            )
            predictor = None
        app.state.analyzer = Analyzer(predictor, timeout)
        app.state.rag = rag or Runtime.configured()
        try:
            yield
        finally:
            app.state.rag.close()
            app.state.analyzer.close()
            if engine is None:
                database.dispose()

    app = FastAPI(
        title="Support Intelligence API",
        version="1.0.0",
        lifespan=lifecycle,
        responses={
            code: {"model": ErrorEnvelope}
            for code in (401, 403, 404, 409, 413, 422, 500, 503)
        },
    )
    app.add_middleware(RequestGuard)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return error(exc.status_code, exc.detail, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error(422, "invalid_request")

    @app.exception_handler(SQLAlchemyError)
    async def storage(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        if isinstance(exc, IntegrityError):
            return error(409, "conflict")
        return error(503, "database_unavailable")

    @app.exception_handler(Unavailable)
    async def unavailable(request: Request, exc: Unavailable) -> JSONResponse:
        return error(503, "inference_unavailable")

    @app.exception_handler(RagUnavailable)
    async def rag_error(request: Request, exc: RagUnavailable) -> JSONResponse:
        return error(503, str(exc))

    @app.get("/health")
    def health() -> dict:
        return {"status": "alive"}

    @app.get("/ready/core")
    def core(db: auth.DB) -> dict:
        if db.scalar(text("SELECT version_num FROM alembic_version")) != "0002" or set(
            db.scalars(select(Rule.intent))
        ) != set(SPEC["labels"]):
            raise HTTPException(503, "migration_required")
        return {"status": "ready"}

    @app.get("/ready/rag")
    def policies(request: Request, db: auth.DB) -> dict:
        core(db)
        if (
            request.app.state.rag.pipeline is None
            or not knowledge.fresh(knowledge.state(db))
            or db.scalar(select(Chunk.document_id).limit(1)) is None
        ):
            raise HTTPException(503, "rag_unavailable")
        return {"status": "ready"}

    @app.get("/ready")
    def ready(request: Request, db: auth.DB) -> dict:
        core(db)
        if request.app.state.analyzer.predict is None:
            raise Unavailable
        return {"status": "ready"}

    for router in (
        auth.router,
        tickets.router,
        staff.router,
        knowledge.router,
        responses.router,
    ):
        app.include_router(router, prefix="/api/v1")
    return app
