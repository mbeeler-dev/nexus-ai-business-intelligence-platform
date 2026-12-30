import logging
import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import auth, dashboard, organization
from app.api.deps import DB
from app.config import get_settings
from app.schemas import HealthOut
from app.services.forecast import NotEnoughHistory
from app.services.metrics import EmptyRange, NoBusinessData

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

app = FastAPI(
    title="NEXUS AI API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)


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
    try:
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
    return response


@app.exception_handler(NoBusinessData)
async def no_data(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse({"detail": "This organization has no orders yet."}, 409)


@app.exception_handler(NotEnoughHistory)
async def not_enough_history(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 409)


@app.exception_handler(EmptyRange)
async def empty_range(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 422)


api = APIRouter(prefix="/api/v1")
api.include_router(auth.router)
api.include_router(dashboard.router)
api.include_router(organization.router)


@api.get("/health", tags=["health"])
def health(db: DB) -> HealthOut:
    db.execute(text("select 1"))
    return HealthOut()


app.include_router(api)
