"""Password hashing, session cookies, role checks and login throttling."""

import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Annotated

import jwt
import redis
import structlog
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Cookie, Depends, HTTPException, Request, Response
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Role, User

log = structlog.get_logger()
COOKIE = "nexus_session"
_hasher = PasswordHasher()
# Verified when the email is unknown, so response time does not reveal which accounts exist.
_DUMMY_HASH = _hasher.hash("no-such-user")
_RANK = {role: rank for rank, role in enumerate(Role)}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except VerificationError:
        return False
    return password_hash is not None


def start_session(response: Response, user: User) -> None:
    settings = get_settings()
    lifetime = timedelta(hours=settings.session_hours)
    token = jwt.encode(
        {"sub": str(user.id), "sid": uuid.uuid4().hex, "exp": datetime.now(UTC) + lifetime},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=settings.env == "production",
    )


def current_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> User:
    unauthenticated = HTTPException(401, "Sign in to continue.")
    if token is None:
        raise unauthenticated
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "sid"]},
        )
    except jwt.InvalidTokenError:
        raise unauthenticated from None
    # Loaded on every request so a role change or deactivation applies immediately.
    user = db.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise unauthenticated
    request.state.session_id = claims["sid"]
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def roles_up_to(role: str) -> list[str]:
    """The access levels a role can read."""
    return [r.value for r in Role if _RANK[r] <= _RANK[Role(role)]]


def require(minimum: Role) -> Callable[[User], User]:
    def check(user: CurrentUser) -> User:
        if _RANK[Role(user.role)] < _RANK[minimum]:
            raise HTTPException(403, f"This action needs the {minimum} role or higher.")
        return user

    return check


# Used when NEXUS_REDIS_URL is not set, or Redis can't be reached: each process counts alone.
_attempts: defaultdict[str, deque[float]] = defaultdict(deque)


@lru_cache
def _redis() -> redis.Redis | None:
    if not (url := get_settings().redis_url):
        return None
    # No retries: a request would wait seconds for them, and counting alone is good enough.
    return redis.Redis.from_url(
        url, socket_timeout=1, socket_connect_timeout=1, retry=Retry(NoBackoff(), 0)
    )


def _count_shared(key: str, window_seconds: int) -> int | None:
    """How often this was asked in the current window, over all processes. None without Redis."""
    if (client := _redis()) is None:
        return None
    try:
        # One transaction, so the count can never be left without an end.
        with client.pipeline() as pipe:
            pipe.incr(f"nexus:limit:{key}")
            pipe.expire(f"nexus:limit:{key}", window_seconds, nx=True)
            return int(pipe.execute()[0])
    except redis.RedisError:
        log.warning("redis_unavailable", exc_info=True)
        return None


def throttle(key: str, message: str, limit: int, window_seconds: int = 300) -> None:
    if (count := _count_shared(key, window_seconds)) is not None:
        if count > limit:
            raise HTTPException(429, message)
        return
    now = time.monotonic()
    for old in [k for k, seen in _attempts.items() if seen and now - seen[-1] > window_seconds]:
        del _attempts[old]
    seen = _attempts[key]
    while seen and now - seen[0] > window_seconds:
        seen.popleft()
    if len(seen) >= limit:
        raise HTTPException(429, message)
    seen.append(now)
