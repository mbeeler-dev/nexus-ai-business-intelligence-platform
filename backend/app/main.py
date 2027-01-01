import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.ai import evals, workforce
from app.api import (
    agents,
    assistant,
    auth,
    dashboard,
    integrations,
    intelligence,
    knowledge,
    observatory,
    organization,
    research,
    workflows,
)
from app.api.deps import DB
from app.config import get_settings
from app.schemas import HealthOut
from app.services.embeddings import ModelMissing
from app.services.forecast import NotEnoughHistory
from app.services.metrics import EmptyRange, NoBusinessData
from app.services.parsing import MAX_BYTES
from app.services.predictions import NotTrained
from app.workflows import engine

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(
        logging.getLevelNamesMapping()[get_settings().log_level.upper()]
    ),
)
log = structlog.get_logger()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    workforce.fail_interrupted()
    evals.fail_interrupted()
    engine.start_up()
    yield
    engine.shut_down()
    evals.shut_down()
    workforce.shut_down()


app = FastAPI(
    title="NEXUS AI API",
    version="0.6.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)


app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)


@app.middleware("http")
async def log_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = uuid.uuid4().hex[:12]
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        request_id=request_id, method=request.method, path=request.url.path
    )
    started = time.perf_counter()
    # Checked before the body is read, because FastAPI parses uploads before it checks sign-in.
    length = request.headers.get("content-length", "0")
    chunked = "transfer-encoding" in request.headers
    try:
        if chunked or not length.isdigit() or int(length) > MAX_BYTES + 100_000:
            response: Response = JSONResponse({"detail": "Files can be up to 10 MB."}, 413)
        else:
            response = await call_next(request)
    except Exception:
        log.exception("request_failed")
        response = JSONResponse(
            {"detail": f"Something went wrong on the server. Reference: {request_id}"}, 500
        )
    log.info(
        "request",
        status=response.status_code,
        ms=round((time.perf_counter() - started) * 1000, 1),
    )
    response.headers["X-Request-ID"] = request_id
    # Answers hold business data, so neither the browser nor a proxy may keep them.
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(NoBusinessData)
async def no_data(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse({"detail": "This organization has no orders yet."}, 409)


@app.exception_handler(NotTrained)
@app.exception_handler(NotEnoughHistory)
async def not_enough_history(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 409)


@app.exception_handler(EmptyRange)
async def empty_range(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 422)


@app.exception_handler(ModelMissing)
async def model_missing(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 503)


api = APIRouter(prefix="/api/v1")
api.include_router(auth.router)
api.include_router(dashboard.router)
api.include_router(intelligence.router)
api.include_router(organization.router)
api.include_router(knowledge.router)
api.include_router(assistant.router)
api.include_router(agents.router)
api.include_router(research.router)
api.include_router(workflows.router)
api.include_router(integrations.router)
api.include_router(observatory.router)


@api.get("/health", tags=["health"])
def health(db: DB) -> HealthOut:
    db.execute(text("select 1"))
    return HealthOut()


app.include_router(api)
