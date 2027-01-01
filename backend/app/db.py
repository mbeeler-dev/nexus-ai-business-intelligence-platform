from collections.abc import Iterator
from typing import Any

from sqlalchemy import Connection, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

# Both settings end with the transaction, so a pooled connection never keeps them.
_CONFINE = text(
    "select set_config('role', 'nexus_app', true), set_config('nexus.org_id', :org, true)"
)


@event.listens_for(SessionLocal, "after_begin")
def _confine(session: Session, _: Any, connection: Connection) -> None:
    if org_id := session.info.get("org_id"):
        connection.execute(_CONFINE, {"org": str(org_id)})


def confine(db: Session, org_id: int) -> None:
    """From here on, PostgreSQL itself hides every other organization's rows from this session.
    Queries still filter on org_id. This is the second lock, for the day one of them forgets."""
    db.info["org_id"] = org_id
    if db.in_transaction():
        db.execute(_CONFINE, {"org": str(org_id)})


def org_session(org_id: int) -> Session:
    return SessionLocal(info={"org_id": org_id})


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
