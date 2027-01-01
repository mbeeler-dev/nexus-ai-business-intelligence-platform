"""Saves, tests and uses connections. "Connected" is only ever written after a test call worked."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import httpx2
import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import org_session
from app.integrations import vault
from app.integrations.connectors import (
    CONNECTORS,
    GOOGLE_AUTH,
    GOOGLE_TOKEN,
    Link,
    Rows,
    ServiceError,
)
from app.models import Connection

log = structlog.get_logger()


class BadInput(Exception):
    """What the person typed can't be right. The message is safe to show."""


def http() -> httpx2.Client:
    """Tests replace this. Redirects are never followed, so a key can't be led elsewhere."""
    return httpx2.Client(
        timeout=20, follow_redirects=False, headers={"User-Agent": "nexus-ai-integrations/1.0"}
    )


def find(db: Session, org_id: int, provider: str) -> Connection | None:
    return db.scalar(
        select(Connection).where(Connection.org_id == org_id, Connection.provider == provider)
    )


@contextmanager
def _link(settings: dict[str, Any], secret: dict[str, str]) -> Iterator[Link]:
    with http() as client:
        try:
            yield Link(settings, secret, client)
        except (KeyError, IndexError, TypeError, ValueError, AssertionError) as error:
            log.warning("service_answer_not_understood", exc_info=True)
            raise ServiceError("The service answered in a way NEXUS doesn't understand.") from error


def test(provider: str, settings: dict[str, Any], secret: dict[str, str]) -> str:
    with _link(settings, secret) as link:
        return CONNECTORS[provider].test(link)[:300]


def check_inputs(provider: str, values: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """Split what a person typed into public settings and secrets, after checking each."""
    connector = CONNECTORS[provider]
    settings: dict[str, str] = {}
    secret: dict[str, str] = {}
    if unknown := values.keys() - {i.name for i in connector.inputs}:
        raise BadInput(f"Unexpected settings: {', '.join(sorted(unknown))}.")
    for wanted in connector.inputs:
        value = values.get(wanted.name, "").strip()
        if not re.fullmatch(wanted.pattern, value):
            raise BadInput(f"Check the {wanted.label.lower()}. {wanted.hint}".strip())
        (secret if wanted.secret else settings)[wanted.name] = value
    return settings, secret


def save_tested(
    db: Session,
    org_id: int,
    provider: str,
    settings: dict[str, Any],
    secret: dict[str, str],
    by: str,
) -> Connection:
    """Test first, then save. A key that doesn't work is not kept, and the old one stays."""
    sealed = vault.seal(secret)
    # Nothing is held open in the database while the service answers.
    db.commit()
    account = test(provider, settings, secret)
    connection = find(db, org_id, provider) or Connection(org_id=org_id, provider=provider)
    connection.status, connection.account, connection.error = "connected", account, None
    connection.settings, connection.secret, connection.connected_by = settings, sealed, by
    connection.tested_at = datetime.now(UTC)
    db.add(connection)
    return connection


def retest(db: Session, connection: Connection) -> None:
    """Try a saved connection again and record how it went."""
    settings, sealed, provider = connection.settings, connection.secret, connection.provider
    db.commit()
    try:
        account = test(provider, settings, vault.unseal(sealed))
        connection.status, connection.account, connection.error = "connected", account, None
    except (ServiceError, vault.VaultError) as error:
        connection.status, connection.error = "failed", str(error)
    connection.tested_at = datetime.now(UTC)


def _open(org_id: int, provider: str) -> Connection:
    with org_session(org_id) as db:
        connection = find(db, org_id, provider)
    title = CONNECTORS[provider].title
    if connection is None:
        raise ServiceError(f"{title} is not connected.")
    if connection.status != "connected":
        raise ServiceError(f"{title} failed its last test. Test it again under Integrations.")
    return connection


def read(org_id: int, provider: str, days: int, limit: int) -> Rows:
    connection = _open(org_id, provider)
    reader = CONNECTORS[provider].read
    assert reader is not None
    try:
        with _link(connection.settings, vault.unseal(connection.secret)) as link:
            return reader(link, days, limit)[:limit]
    except vault.VaultError as error:
        raise ServiceError(str(error)) from error


def destination(connection: Connection | None) -> dict[str, Any] | None:
    """Where actions would go. Kept with an approval, so a later change is noticed."""
    if connection is None or connection.status != "connected":
        return None
    return {"account": connection.account, "settings": connection.settings}


def send(
    org_id: int, provider: str, approved: dict[str, Any] | None, item: dict[str, Any], key: str
) -> str:
    """Carry out one approved action, on the very account the approval named."""
    connection = _open(org_id, provider)
    title = CONNECTORS[provider].title
    if destination(connection) != approved:
        raise ServiceError(
            f"{title} now uses a different account than the one that was approved. "
            "Ask for approval again."
        )
    sender = CONNECTORS[provider].send
    assert sender is not None
    try:
        with _link(connection.settings, vault.unseal(connection.secret)) as link:
            return sender(link, item, key)
    except vault.VaultError as error:
        raise ServiceError(str(error)) from error


def redirect_uri() -> str:
    return f"{get_settings().public_url.rstrip('/')}/api/v1/integrations/oauth/callback"


def google_ready() -> bool:
    app = get_settings()
    return bool(app.google_client_id and app.google_client_secret)


def google_address(provider: str, state: str, challenge: str) -> str:
    query = {
        "client_id": get_settings().google_client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": " ".join(CONNECTORS[provider].scopes),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        # Asks for a refresh token, so that schedules work while nobody is signed in.
        "access_type": "offline",
        "prompt": "consent",
    }
    return str(httpx2.URL(GOOGLE_AUTH, params=query))


def google_exchange(provider: str, code: str, verifier: str) -> dict[str, str]:
    app = get_settings()
    assert app.google_client_id and app.google_client_secret
    with _link({}, {}) as link:
        answer = link.call(
            "Google",
            "POST",
            GOOGLE_TOKEN,
            data={
                "client_id": app.google_client_id,
                "client_secret": app.google_client_secret.get_secret_value(),
                "code": code,
                "code_verifier": verifier,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri(),
            },
        )
        # People can untick a permission on Google's page.
        granted = set(answer["scope"].split())
        needed = {s for s in CONNECTORS[provider].scopes if s.startswith("https://")}
        if not needed <= granted:
            raise ServiceError("Google didn't grant the permission this needs. Try again.")
        return {"refresh_token": answer["refresh_token"]}
