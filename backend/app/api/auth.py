from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, Viewer
from app.config import get_settings
from app.models import AuditLog, Organization, User
from app.schemas import LoginIn, MeOut, OrganizationOut
from app.security import COOKIE, Token, end_session, start_session, throttle, verify_password
from app.seed.load import DEMO_EMAIL

router = APIRouter(prefix="/auth", tags=["auth"])


def _me(db: Session, user: User) -> MeOut:
    organization = OrganizationOut.model_validate(db.get_one(Organization, user.org_id))
    return MeOut.model_validate(
        {"name": user.name, "email": user.email, "role": user.role, "organization": organization}
    )


def _sign_in(db: Session, user: User, response: Response, method: str) -> MeOut:
    db.add(
        AuditLog(
            org_id=user.org_id, user_id=user.id, action="auth.login", detail={"method": method}
        )
    )
    db.commit()
    start_session(response, user)
    return _me(db, user)


@router.post("/login")
def login(body: LoginIn, response: Response, db: DB) -> MeOut:
    throttle(
        f"login:{body.email}", "Too many sign-in attempts. Try again in a few minutes.", limit=10
    )
    user = db.scalar(select(User).where(User.email == body.email))
    valid = verify_password(body.password, user.password_hash if user else None)
    if user is None or not valid or not user.is_active:
        raise HTTPException(401, "Email or password is incorrect.")
    return _sign_in(db, user, response, "password")


@router.post("/demo")
def demo(response: Response, db: DB) -> MeOut:
    """Read-only access to the synthetic company. Needs no credentials, so it can be turned off."""
    if not get_settings().demo_mode:
        raise HTTPException(404, "Demo mode is off on this server.")
    # Every visit adds an audit entry, so a script can't be allowed to start them endlessly.
    throttle("demo", "Many people are trying the demo. Try again in a few minutes.", limit=300)
    user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is None:
        raise HTTPException(404, "The demo company is not loaded. Run the seed command.")
    return _sign_in(db, user, response, "demo")


@router.post("/logout", status_code=204)
def logout(response: Response, db: DB, token: Token = None) -> None:
    end_session(db, token)
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user: Viewer, db: DB) -> MeOut:
    return _me(db, user)
