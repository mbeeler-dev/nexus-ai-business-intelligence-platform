"""Connections to outside services, and CSV imports."""

import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Cookie, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from app.api.deps import DB, Admin, Analyst, Viewer
from app.config import get_settings
from app.integrations import service, vault
from app.integrations.connectors import CONNECTORS, ServiceError
from app.models import AuditLog, Connection, DataImport, Order, User, Workflow
from app.schemas import (
    ConnectIn,
    ConnectionOut,
    ConnectorInput,
    ConnectorOut,
    ConnectOut,
    ImportKindOut,
    ImportOut,
    ImportPreview,
    IntegrationsOut,
)
from app.security import throttle
from app.services import imports
from app.workflows import engine
from app.workflows.graph import Graph

router = APIRouter(tags=["integrations"])
OAUTH_COOKIE = "nexus_oauth"
OAUTH_PATH = "/api/v1/integrations/oauth"


def _audit(db: DB, user: User, action: str, **detail: Any) -> None:
    db.add(AuditLog(org_id=user.org_id, user_id=user.id, action=action, detail=detail))


def _blocked(provider: str) -> str | None:
    if not vault.ready():
        return "The server needs NEXUS_ENCRYPTION_KEY before it can keep service keys."
    if CONNECTORS[provider].scopes and not service.google_ready():
        return "The server needs NEXUS_GOOGLE_CLIENT_ID and NEXUS_GOOGLE_CLIENT_SECRET first."
    if provider == "webhook" and not get_settings().webhook_hosts:
        return "The server needs at least one allowed host in NEXUS_WEBHOOK_HOSTS first."
    return None


@router.get("/integrations")
def list_integrations(user: Viewer, db: DB) -> IntegrationsOut:
    stored = {
        c.provider: c
        for c in db.scalars(select(Connection).where(Connection.org_id == user.org_id))
    }
    orders = select(func.count()).select_from(Order).where(Order.org_id == user.org_id)
    return IntegrationsOut(
        local_records=db.scalar(orders) or 0,
        connectors=[
            ConnectorOut(
                key=key,
                title=c.title,
                description=c.description,
                setup=c.setup,
                inputs=[ConnectorInput.model_validate(i) for i in c.inputs],
                google=bool(c.scopes),
                blocked=_blocked(key),
                connection=ConnectionOut.model_validate(stored[key]) if key in stored else None,
            )
            for key, c in CONNECTORS.items()
        ],
        imports=[
            ImportKindOut(
                kind=key,
                title=k.title,
                effect=k.effect,
                columns=imports.columns(key),
                example=k.example,
            )
            for key, k in imports.KINDS.items()
        ],
        history=[
            ImportOut.model_validate(row)
            for row in db.scalars(
                select(DataImport)
                .where(DataImport.org_id == user.org_id)
                .order_by(DataImport.id.desc())
                .limit(20)
            )
        ],
    )


# --- Google sign-in ------------------------------------------------------------------------
# Declared before the routes with a provider in their path.


@router.get("/integrations/oauth/callback")
def oauth_callback(
    user: Admin,
    db: DB,
    state: str = "",
    code: str = "",
    error: str = "",
    ticket: Annotated[str | None, Cookie(alias=OAUTH_COOKIE)] = None,
) -> Response:
    """Google sends people back here. The cookie proves that this browser asked for it."""

    def back(problem: str | None, provider: str = "") -> Response:
        query = f"failed={problem}" if problem else f"connected={provider}"
        response = RedirectResponse(f"/integrations?{query}", 303)
        response.delete_cookie(OAUTH_COOKIE, path=OAUTH_PATH)
        return response

    try:
        claims = jwt.decode(
            ticket or "",
            get_settings().jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            audience="oauth",
            options={"require": ["exp", "aud", "state"]},
        )
    except jwt.InvalidTokenError:
        return back("expired")
    if (
        not secrets.compare_digest(claims["state"].encode(), state.encode())
        or claims["user"] != user.id
    ):
        return back("expired")
    if error or not code:
        return back("declined")
    provider: str = claims["provider"]
    try:
        secret = service.google_exchange(provider, code, claims["verifier"])
        service.save_tested(db, user.org_id, provider, claims["settings"], secret, user.name)
    except (ServiceError, vault.VaultError):
        service.log.warning("oauth_failed", provider=provider, exc_info=True)
        return back("test")
    _audit(db, user, "integration.connect", provider=provider)
    db.commit()
    return back(None, provider)


def _google_ticket(user: User, provider: str, settings: dict[str, str]) -> tuple[str, str]:
    """The address of Google's sign-in page, and what this browser must bring back from it."""
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    ticket = jwt.encode(
        {
            "aud": "oauth",
            "exp": datetime.now(UTC) + timedelta(minutes=10),
            "state": state,
            "verifier": verifier,
            "provider": provider,
            "settings": settings,
            "user": user.id,
        },
        get_settings().jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    return service.google_address(provider, state, challenge), ticket


@router.post("/integrations/{provider}")
def connect(provider: str, body: ConnectIn, response: Response, user: Admin, db: DB) -> ConnectOut:
    """Test what was entered against the real service, and only save it if that works."""
    if provider not in CONNECTORS:
        raise HTTPException(404, "Integration not found.")
    throttle(f"connect:{user.org_id}", "Too many tries. Wait a few minutes.", limit=20)
    if reason := _blocked(provider):
        raise HTTPException(409, reason)
    try:
        settings, secret = service.check_inputs(provider, body.values)
        if CONNECTORS[provider].scopes:
            address, ticket = _google_ticket(user, provider, settings)
            response.set_cookie(
                OAUTH_COOKIE,
                ticket,
                max_age=600,
                path=OAUTH_PATH,
                httponly=True,
                samesite="lax",
                secure=get_settings().env == "production",
            )
            return ConnectOut(sign_in=address)
        service.save_tested(db, user.org_id, provider, settings, secret, user.name)
    except service.BadInput as error:
        raise HTTPException(422, str(error)) from error
    except ServiceError as error:
        raise HTTPException(409, f"The test failed, so nothing was saved. {error}") from error
    _audit(db, user, "integration.connect", provider=provider)
    db.commit()
    return ConnectOut()


def _connection(db: DB, user: User, provider: str) -> Connection:
    found = service.find(db, user.org_id, provider)
    if found is None:
        raise HTTPException(404, "This service is not connected.")
    return found


@router.post("/integrations/{provider}/test")
def test_connection(provider: str, user: Admin, db: DB) -> ConnectionOut:
    throttle(f"connect:{user.org_id}", "Too many tries. Wait a few minutes.", limit=20)
    connection = _connection(db, user, provider)
    service.retest(db, connection)
    _audit(db, user, "integration.test", provider=provider, status=connection.status)
    db.commit()
    return ConnectionOut.model_validate(connection)


@router.delete("/integrations/{provider}", status_code=204)
def disconnect(provider: str, user: Admin, db: DB) -> None:
    """Forget the saved key. The service may still list NEXUS until it is removed there."""
    db.delete(_connection(db, user, provider))
    _audit(db, user, "integration.disconnect", provider=provider)
    db.commit()


# --- CSV -----------------------------------------------------------------------------------


@router.post("/imports/{kind}")
def import_file(
    kind: imports.ImportKind,
    file: UploadFile,
    request: Request,
    user: Analyst,
    db: DB,
    save: bool = False,
) -> ImportPreview:
    """Check a CSV file, and import it when `save` is set. All rows go in, or none."""
    throttle(f"import:{user.id}", "Too many files. Try again in a few minutes.", limit=30)
    filename = (file.filename or "file.csv").replace("\\", "/").rsplit("/", 1)[-1]
    data = file.file.read(imports.MAX_BYTES + 1)
    # One import at a time for each company, so two can't add the same rows.
    db.execute(select(func.pg_advisory_xact_lock(5, user.org_id)))
    try:
        preview, record, added = imports.load(
            db, user.org_id, kind, filename, data, user.name, save
        )
    except imports.ImportRefused as error:
        raise HTTPException(422, str(error)) from error
    if record is None:
        return preview
    _audit(db, user, "data.import", import_id=record.id, kind=kind, rows=preview.rows)
    db.commit()
    if kind == "leads" and added:
        _start_import_workflows(db, user.org_id, record.id, [lead.id for lead in added])
    return preview


def _start_import_workflows(db: DB, org_id: int, import_id: int, lead_ids: list[int]) -> None:
    """The import is saved already. A workflow that can't start now doesn't undo it."""
    started = []
    for workflow in db.scalars(
        select(Workflow).where(Workflow.org_id == org_id, Workflow.enabled)
    ).all():
        trigger = Graph.model_validate(workflow.graph).trigger()
        if trigger is None or trigger.on != "import":
            continue
        try:
            run, _ = engine.start_automatic(
                db, workflow, "import", f"import:{import_id}", {"lead_ids": lead_ids}
            )
            started.append(run.id)
        except engine.CannotStart as reason:
            service.log.warning(
                "import_workflow_skipped", workflow_id=workflow.id, reason=str(reason)
            )
    db.commit()
    for run_id in started:
        engine.submit(run_id)
