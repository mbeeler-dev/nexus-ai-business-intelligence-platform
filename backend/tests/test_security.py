import os
from datetime import UTC, date, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app import models as m
from app import security
from app.config import get_settings
from app.db import SessionLocal, org_session
from app.main import app
from app.security import COOKIE
from tests.conftest import sign_in

LOGIN = "/api/v1/auth/login"
PUBLIC = {
    "/api/v1/health",
    "/api/v1/auth/login",
    "/api/v1/auth/demo",
    "/api/v1/auth/logout",
    # Checks a signature instead. See test_workflows.py.
    "/api/v1/hooks/{workflow_id}",
}


def test_every_other_endpoint_needs_a_session(client):
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            if path not in PUBLIC:
                assert client.request(method, path, json={}).status_code == 401, path
                checked += 1
    assert checked >= 9


def test_wrong_password_and_unknown_user_look_the_same(client):
    wrong = client.post(LOGIN, json={"email": "owner@apex.example", "password": "nope"})
    unknown = client.post(LOGIN, json={"email": "nobody@apex.example", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_demo_account_has_no_password(client):
    for password in ("", "demo", "no-such-user"):
        body = {"email": "demo@apex.example", "password": password}
        assert client.post(LOGIN, json=body).status_code == 401


def test_demo_can_be_turned_off(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_mode", False)
    assert client.post("/api/v1/auth/demo").status_code == 404


def test_repeated_failures_are_throttled(client):
    body = {"email": "owner@apex.example", "password": "nope"}
    codes = [client.post(LOGIN, json=body).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_session_cookie_is_hidden_from_scripts(client):
    header = client.post("/api/v1/auth/demo").headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header


@pytest.mark.parametrize(
    ("secret", "algorithm", "age"),
    [("x" * 40, "HS256", 1), (None, "HS256", -1), ("", "none", 1)],
    ids=["wrong key", "expired", "unsigned"],
)
def test_bad_tokens_are_rejected(client, secret, algorithm, age):
    key = get_settings().jwt_secret.get_secret_value() if secret is None else secret
    claims = {"sub": "1", "exp": datetime.now(UTC) + timedelta(hours=age)}
    client.cookies.set(COOKIE, jwt.encode(claims, key or None, algorithm=algorithm))
    assert client.get("/api/v1/auth/me").status_code == 401


def test_deactivating_a_user_ends_the_session():
    client = sign_in("analyst@rival.example", "rival-password")
    query = "update users set is_active = :on where email = 'analyst@rival.example'"
    with SessionLocal() as db:
        db.execute(text(query), {"on": False})
        db.commit()
    try:
        assert client.get("/api/v1/auth/me").status_code == 401
    finally:
        with SessionLocal() as db:
            db.execute(text(query), {"on": True})
            db.commit()


def test_roles():
    decision = {"title": "Test role", "rationale": "Checking roles", "decided_on": "2026-01-05"}
    analyst = sign_in("analyst@rival.example", "rival-password")
    assert analyst.post("/api/v1/decisions", json=decision).status_code == 201
    assert analyst.get("/api/v1/organization/audit").status_code == 403


def test_demo_visitor_is_read_only(demo):
    decision = {"title": "Nope", "rationale": "Should fail", "decided_on": "2026-01-05"}
    assert demo.post("/api/v1/decisions", json=decision).status_code == 403
    assert demo.get("/api/v1/organization/audit").status_code == 403


def test_organizations_never_see_each_other(rival, owner):
    period = {"start": "2026-11-01", "end": "2026-11-30"}
    metrics = rival.get("/api/v1/dashboard/summary", params=period).json()["metrics"]
    assert metrics[0]["value"] == 1000
    split = rival.get("/api/v1/dashboard/breakdown", params=period).json()
    assert [c["category"] for c in split["categories"]] == ["Rival Goods"]
    assert [c["channel"] for c in split["channels"]] == ["Direct"]
    counts = rival.get("/api/v1/organization/data").json()["tables"]
    assert {t["table"]: t["rows"] for t in counts}["orders"] == 1

    decision = {"title": "Rival secret", "rationale": "Private", "decided_on": "2026-01-05"}
    created = rival.post("/api/v1/decisions", json=decision).json()
    assert created["title"] in {d["title"] for d in rival.get("/api/v1/decisions").json()}
    assert "Rival secret" not in owner.get("/api/v1/decisions").text
    ours = owner.get("/api/v1/organization/audit").json()
    theirs = rival.get("/api/v1/organization/audit").json()
    assert any(e["detail"].get("decision_id") == created["id"] for e in theirs)
    assert not {e["id"] for e in ours} & {e["id"] for e in theirs}


def test_database_rejects_cross_organization_links():
    with SessionLocal() as db:
        rival = db.scalar(select(m.Organization.id).where(m.Organization.slug == "rival"))
        theirs = db.scalar(select(m.Customer.id).where(m.Customer.org_id != rival).limit(1))
        db.add(
            m.Order(
                org_id=rival, customer_id=theirs, channel="Direct", order_date=date(2026, 1, 1),
                status="completed", subtotal=1, discount=0, refund_amount=0,
            )
        )  # fmt: skip
        with pytest.raises(IntegrityError):
            db.commit()


def test_input_limits(owner):
    assert owner.post("/api/v1/ask", json={"question": "x" * 301}).status_code == 422
    future = {"title": "Later", "rationale": "Not yet", "decided_on": "2999-01-01"}
    assert owner.post("/api/v1/decisions", json=future).status_code == 422


# --- The database's own limits ------------------------------------------------------------


def test_every_table_with_an_organization_is_protected():
    with SessionLocal() as db:
        unprotected = db.scalars(
            text("""
            select c.relname from pg_class c
            join pg_attribute a on a.attrelid = c.oid and a.attname = 'org_id'
            where c.relkind = 'r' and not (
                c.relrowsecurity and exists (select 1 from pg_policies where tablename = c.relname)
            )
            """)
        ).all()
    assert unprotected == []


def test_a_query_that_forgets_the_organization_sees_only_its_own():
    with SessionLocal() as db:
        rival = db.scalar(select(m.Organization.id).where(m.Organization.slug == "rival"))
        assert len(set(db.scalars(select(m.Customer.org_id).distinct()))) == 2
    with org_session(rival) as db:
        assert db.scalars(select(m.Customer.org_id)).all() == [rival]
        assert db.scalars(select(m.Organization.slug)).all() == ["rival"]
        changed = db.execute(
            text("update products set price = 1 where org_id <> :id"), {"id": rival}
        )
        assert changed.rowcount == 0
        # Still confined after the transaction that set it up has ended.
        db.commit()
        assert db.scalars(select(m.Customer.org_id)).all() == [rival]
        foreign = m.AuditLog(org_id=1, action="x")
        db.add(foreign)
        with pytest.raises(ProgrammingError, match="row-level security"):
            db.commit()


def test_a_session_without_an_organization_sees_nothing():
    with SessionLocal() as db:
        db.execute(text("select set_config('role', 'nexus_app', true)"))
        assert db.scalar(text("select count(*) from customers")) == 0


def test_requests_run_confined(rival, monkeypatch):
    """Even with the filter on org_id gone, another organization's decisions stay hidden."""
    seen = []
    real = Session.scalars

    def spy(self, *args, **kwargs):
        seen.append(
            self.scalar(text("select current_user || ':' || current_setting('nexus.org_id')"))
        )
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Session, "scalars", spy)
    assert rival.get("/api/v1/decisions").status_code == 200
    assert seen and all(s.startswith("nexus_app:") and not s.endswith(":1") for s in seen)


def test_the_audit_log_can_only_grow():
    with org_session(1) as db:
        for change in ("update audit_logs set action = 'x'", "delete from audit_logs"):
            with pytest.raises(ProgrammingError, match="permission denied"):
                db.execute(text(change))
            db.rollback()


def test_signing_out_ends_the_session_everywhere():
    client = sign_in("owner@rival.example", "rival-password")
    other = sign_in("owner@rival.example", "rival-password")
    stolen = client.cookies[COOKIE]
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.set(COOKIE, stolen)
    assert client.get("/api/v1/auth/me").status_code == 401
    # The same person's other sessions go on.
    assert other.get("/api/v1/auth/me").status_code == 200


def test_one_session_cannot_flood_the_server(demo, monkeypatch):
    monkeypatch.setattr(security, "SESSION_REQUESTS", 3)
    codes = [demo.get("/api/v1/auth/me").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_answers_are_not_cached_and_are_compressed(demo):
    response = demo.get("/api/v1/dashboard/summary")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-encoding"] == "gzip"


def test_the_embedding_library_sends_no_telemetry():
    # Importing the app is enough, whichever module comes first.
    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
