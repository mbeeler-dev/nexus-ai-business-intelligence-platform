import json
import os
import time
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
import redis
from fastapi import HTTPException
from sqlalchemy import select, update

from app import models as m
from app import security
from app.config import get_settings
from app.db import SessionLocal
from app.integrations import connectors, service, vault
from app.services import approvals
from app.workflows import engine
from tests.conftest import sign_in

API = "/api/v1"


@pytest.fixture(autouse=True)
def clean():
    yield
    with SessionLocal() as db:
        for model in (
            m.Notification, m.WorkflowStep, m.Approval, m.WorkflowRun, m.AgentTask, m.Run,
            m.Connection, m.DataImport,
        ):  # fmt: skip
            db.execute(model.__table__.delete())
        db.execute(update(m.Workflow).values(enabled=False))
        db.execute(m.Lead.__table__.delete().where(m.Lead.contact_email.like("%@import.example")))
        db.execute(
            m.OperatingExpense.__table__.delete().where(m.OperatingExpense.category == "Imported")
        )
        db.commit()


@pytest.fixture
def answers(monkeypatch):
    """What services answer, by address. Any other address fails the test."""
    known, calls = {}, []

    def handle(request):
        calls.append(request)
        reply = known[str(request.url).split("?")[0]]
        return reply if isinstance(reply, httpx2.Response) else httpx2.Response(200, json=reply)

    monkeypatch.setattr(
        service, "http", lambda: httpx2.Client(transport=httpx2.MockTransport(handle))
    )
    known["calls"] = calls
    return known


def listed(client, key):
    found = client.get(f"{API}/integrations").json()["connectors"]
    return next(c for c in found if c["key"] == key)


SLACK_TEST = "https://slack.com/api/auth.test"


def slack(client, token="xoxb-1234567890-abcdefghij"):  # noqa: S107
    return client.post(f"{API}/integrations/slack", json={"values": {"token": token}})


# --- Connections ---------------------------------------------------------------------------


def test_all_eight_services_are_listed(demo):
    body = demo.get(f"{API}/integrations").json()
    assert [c["title"] for c in body["connectors"]] == [
        "Gmail", "Google Sheets", "Google Analytics", "Shopify", "HubSpot", "Slack", "Stripe",
        "Webhook",
    ]  # fmt: skip
    assert all(c["connection"] is None for c in body["connectors"])
    assert body["local_records"] > 1000


def test_connected_only_after_a_real_answer(owner, answers):
    answers[SLACK_TEST] = {"ok": False, "error": "invalid_auth"}
    refused = slack(owner)
    assert refused.status_code == 409
    assert "invalid_auth" in refused.json()["detail"]
    assert listed(owner, "slack")["connection"] is None

    answers[SLACK_TEST] = {"ok": True, "team": "Apex Team"}
    assert slack(owner).status_code == 200
    connection = listed(owner, "slack")["connection"]
    assert (connection["status"], connection["account"]) == ("connected", "Apex Team")

    # A key that stops working is shown as such, and is not used.
    answers[SLACK_TEST] = {"ok": False, "error": "token_revoked"}
    assert owner.post(f"{API}/integrations/slack/test").json()["status"] == "failed"
    with pytest.raises(connectors.ServiceError, match="failed its last test"):
        service.send(1, "slack", None, {"to": "#a", "body": "x"}, "k")
    assert owner.delete(f"{API}/integrations/slack").status_code == 204
    assert listed(owner, "slack")["connection"] is None


def test_keys_are_encrypted_and_never_returned(owner, answers):
    answers[SLACK_TEST] = {"ok": True, "team": "Apex"}
    slack(owner)
    token = "xoxb-1234567890-abcdefghij"  # noqa: S105
    assert token not in owner.get(f"{API}/integrations").text
    with SessionLocal() as db:
        stored = db.scalar(select(m.Connection))
        assert token not in stored.secret
        assert vault.unseal(stored.secret) == {"token": token}
        assert token not in json.dumps([a.detail for a in db.scalars(select(m.AuditLog))])


def test_only_admins_connect_and_companies_are_separate(owner, rival, demo, answers):
    answers[SLACK_TEST] = {"ok": True, "team": "Apex"}
    assert slack(demo).status_code == 403
    analyst = sign_in("analyst@rival.example", "rival-password")
    assert slack(analyst).status_code == 403
    assert answers["calls"] == []
    slack(owner)
    assert listed(rival, "slack")["connection"] is None
    assert rival.delete(f"{API}/integrations/slack").status_code == 404


def test_typed_settings_are_checked_before_any_call(owner, answers):
    for shop in ("evil.example", "x.myshopify.com.evil.example", "x.myshopify.com/@evil"):
        values = {"shop": shop, "client_id": "a" * 32, "client_secret": "b" * 32}
        response = owner.post(f"{API}/integrations/shopify", json={"values": values})
        assert response.status_code == 422, shop
    assert slack(owner, "not a token").status_code == 422
    assert owner.post(f"{API}/integrations/fax", json={"values": {}}).status_code == 404
    assert answers["calls"] == []


@pytest.mark.parametrize(
    "url",
    [
        "http://hooks.example.com/a",
        "https://hooks.example.com.evil.example/a",
        "https://user@hooks.example.com/a",
        "https://hooks.example.com:8443/a",
        "https://169.254.169.254/latest",
    ],
)
def test_webhooks_only_go_to_allowed_hosts(owner, answers, url):
    values = {"url": url, "signing_secret": "s" * 32}
    response = owner.post(f"{API}/integrations/webhook", json={"values": values})
    assert response.is_error
    assert answers["calls"] == []


def test_a_webhook_is_signed(owner, answers):
    answers["https://hooks.example.com/a"] = httpx2.Response(200, text="thanks")
    values = {"url": "https://hooks.example.com/a", "signing_secret": "s" * 32}
    response = owner.post(f"{API}/integrations/webhook", json={"values": values})
    assert response.status_code == 200, response.text
    (call,) = answers["calls"]
    expected = connectors.sign("s" * 32, call.headers["X-Nexus-Timestamp"], call.content)
    assert call.headers["X-Nexus-Signature"] == expected


def linked(client_answers, **secret):
    return connectors.Link(
        {"shop": "x.myshopify.com", "client_id": "c", "spreadsheet_id": "s"},
        secret,
        httpx2.Client(transport=httpx2.MockTransport(client_answers)),
    )


def test_uncertain_only_when_a_change_may_have_happened():
    def link(status):
        return linked(lambda r: httpx2.Response(status), token="t")  # noqa: S106

    with pytest.raises(connectors.Uncertain):
        link(502).call("X", "POST", "https://x.example", changes=True)
    for status, changes in ((502, False), (400, True), (401, True), (429, True)):
        with pytest.raises(connectors.ServiceError) as caught:
            link(status).call("X", "POST", "https://x.example", changes=changes)
        assert not isinstance(caught.value, connectors.Uncertain)

    def unreachable(request):
        raise httpx2.ConnectError("no")

    with pytest.raises(connectors.ServiceError) as caught:
        linked(unreachable).call("X", "POST", "https://x.example", changes=True)
    assert not isinstance(caught.value, connectors.Uncertain)


def test_sheet_values_are_never_formulas_and_slack_text_is_escaped():
    sent = []

    def answer(request):
        sent.append(request)
        return httpx2.Response(200, json={"ok": True})

    link = linked(answer, token="t")  # noqa: S106
    connectors.CONNECTORS["google_sheets"].send(link, {"rows": [{"a": "=1+1"}]}, "k")
    assert sent[0].url.params["valueInputOption"] == "RAW"
    connectors.CONNECTORS["slack"].send(link, {"to": "#a", "body": "<!channel> & co"}, "k")
    assert json.loads(sent[1].content)["text"] == "&lt;!channel&gt; &amp; co"


# --- Google sign-in ------------------------------------------------------------------------

TOKEN, WHO = connectors.GOOGLE_TOKEN, "https://openidconnect.googleapis.com/v1/userinfo"
SCOPE = "openid email https://www.googleapis.com/auth/gmail.send"


def begin(client):
    response = client.post(f"{API}/integrations/gmail", json={"values": {}})
    assert response.status_code == 200, response.text
    return parse_qs(urlsplit(response.json()["sign_in"]).query), response


def come_back(client, **query):
    response = client.get(
        f"{API}/integrations/oauth/callback", params=query, follow_redirects=False
    )
    assert response.status_code == 303
    return response.headers["location"]


def test_google_sign_in(owner, answers):
    query, response = begin(owner)
    assert query["code_challenge_method"] == ["S256"]
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert listed(owner, "gmail")["connection"] is None
    answers[TOKEN] = {"access_token": "a", "refresh_token": "r", "scope": SCOPE}
    answers[WHO] = {"email": "sales@apex.example"}
    assert come_back(owner, state=query["state"][0], code="c") == "/integrations?connected=gmail"
    assert listed(owner, "gmail")["connection"]["account"] == "sales@apex.example"
    sent = parse_qs(answers["calls"][0].content.decode())
    assert sent["code_verifier"]
    # The same return can't be used twice, because the browser's ticket is gone.
    assert "failed=expired" in come_back(owner, state=query["state"][0], code="c")


def test_google_sign_in_refuses_strangers(owner, rival, answers):
    query, _ = begin(owner)
    state = query["state"][0]
    # Another person's browser has no ticket. A wrong state does not match it.
    assert "failed=expired" in come_back(rival, state=state, code="c")
    assert "failed=expired" in come_back(owner, state="ü", code="c")
    begin_again, _ = begin(owner)
    assert "failed=declined" in come_back(
        owner, state=begin_again["state"][0], error="access_denied"
    )
    assert answers["calls"] == []


def test_a_permission_left_out_is_not_a_connection(owner, answers):
    query, _ = begin(owner)
    answers[TOKEN] = {"access_token": "a", "refresh_token": "r", "scope": "openid email"}
    assert "failed=test" in come_back(owner, state=query["state"][0], code="c")
    assert listed(owner, "gmail")["connection"] is None


def test_an_agents_email_is_sent_once_after_approval(owner, answers):
    with SessionLocal() as db:
        agent_run = m.Run(
            org_id=1, kind="team", objective="x", status="completed", owner_key="user:1",
            requested_by="T", access_role="owner", mode="live",
        )  # fmt: skip
        db.add(agent_run)
        db.flush()
        payload = {
            "action": "send_email", "title": "Hello", "text": "Hello there",
            "recipient": "buyer@shop.example",
        }  # fmt: skip
        for _ in range(2):
            db.add(
                m.Approval(
                    org_id=1, run_id=agent_run.id, agent="sales", action="send_email",
                    payload=payload, expires_at=datetime.now(UTC) + approvals.LIFETIME,
                )
            )  # fmt: skip
        db.commit()
    waiting = [a["id"] for a in owner.get(f"{API}/approvals").json()]
    url = f"{API}/approvals/{waiting[0]}"
    assert (
        "not sent: Gmail is not connected"
        in owner.post(url, json={"approve": True}).json()["result"]
    )
    query, _ = begin(owner)
    answers[TOKEN] = {"access_token": "a", "refresh_token": "r", "scope": SCOPE}
    answers[WHO] = {"email": "sales@apex.example"}
    come_back(owner, state=query["state"][0], code="c")
    send = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
    answers[send] = {"id": "m1"}
    url = f"{API}/approvals/{waiting[1]}"
    assert "Sent." in owner.post(url, json={"approve": True}).json()["result"]
    assert owner.post(url, json={"approve": True}).status_code == 409
    assert sum(str(c.url) == send for c in answers["calls"]) == 1


# --- CSV -----------------------------------------------------------------------------------

LEADS = (
    "company,contact_email,source,industry,vehicle_count,created_on,estimated_value\n"
    'Acme Garage,Buyer@import.example,Referral,Repair garage,12,2026-11-30,"$8,500"\n'
    "Bolt Co,bolt@import.example,Outbound,Repair garage,3,2026-11-30,900\n"
)


def upload(client, kind, text, save=False):
    data = text if isinstance(text, bytes) else text.encode()
    return client.post(
        f"{API}/imports/{kind}", params={"save": save}, files={"file": ("a.csv", data)}
    )


def leads():
    with SessionLocal() as db:
        rows = select(m.Lead).where(m.Lead.contact_email.like("%@import.example"))
        return db.scalars(rows.order_by(m.Lead.id)).all()


def test_a_preview_saves_nothing_and_an_import_saves_once(owner):
    preview = upload(owner, "leads", LEADS).json()
    assert (preview["added"], preview["problem_count"]) == (2, 0)
    assert leads() == []
    assert upload(owner, "leads", LEADS, save=True).status_code == 200
    first = leads()[0]
    assert (first.contact_email, float(first.estimated_value)) == ("buyer@import.example", 8500)
    assert upload(owner, "leads", LEADS, save=True).status_code == 422
    more = upload(
        owner, "leads", LEADS + "New,new@import.example,Outbound,Fleet,2,2026-11-30,50\n", True
    )
    assert (more.json()["added"], more.json()["unchanged"]) == (1, 2)
    assert len(leads()) == 3


def test_one_bad_row_stops_the_whole_file(owner):
    bad = LEADS + "X,not-an-address,Outbound,Fleet,2,2026-11-30,50\n"
    preview = upload(owner, "leads", bad).json()
    assert preview["problems"][0]["line"] == 4
    assert "contact_email" in preview["problems"][0]["message"]
    assert upload(owner, "leads", bad, save=True).status_code == 422
    assert leads() == []


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("company\nA\n", "no column for"),
        (LEADS.replace("company,", "company,org_id,", 1), "Remove these columns"),
        (b"\xff\xfe\x00", "UTF-8"),
        ("", "no column for"),
        (LEADS.splitlines()[0] + "\n", "no rows"),
        (b"x" * (2 * 1024 * 1024 + 1), "over 2 MB"),
    ],
)
def test_wrong_files_are_explained(owner, text, reason):
    response = upload(owner, "leads", text)
    assert response.status_code == 422
    assert reason in response.json()["detail"]


def test_expenses_and_stock_are_updated(owner):
    head = "month,category,amount\n"
    assert upload(owner, "expenses", f"{head}2026-10,Imported,100\n", True).json()["added"] == 1
    changed = upload(owner, "expenses", f"{head}2026-10-01,Imported,120.50\n", True).json()
    assert (changed["added"], changed["updated"]) == (0, 1)
    # The older file may be loaded again to undo the newer one.
    assert upload(owner, "expenses", f"{head}2026-10,Imported,100\n", True).status_code == 200
    assert upload(owner, "expenses", f"{head}2026-10-05,Imported,1\n").json()["problem_count"] == 1

    with SessionLocal() as db:
        sku, item_id, before = db.execute(
            select(m.Product.sku, m.InventoryItem.id, m.InventoryItem.on_hand)
            .join(m.InventoryItem, m.InventoryItem.product_id == m.Product.id)
            .where(m.Product.org_id == 1)
        ).first()
    text = f"sku,on_hand,counted_on\n{sku},{before + 5},2026-11-30\n"
    assert upload(owner, "inventory", text, True).json()["updated"] == 1
    with SessionLocal() as db:
        item = db.get_one(m.InventoryItem, item_id)
        assert (item.on_hand, item.counted_on) == (before + 5, date(2026, 11, 30))
        item.on_hand = before
        db.commit()
    unknown = upload(owner, "inventory", "sku,on_hand,counted_on\nR-1,1,2026-11-30\n")
    assert "don't exist" in unknown.json()["detail"]


def test_visitors_cannot_import(demo):
    assert upload(demo, "leads", LEADS).status_code == 403


def test_imported_leads_start_the_outreach_workflow(owner, monkeypatch):
    monkeypatch.setattr(engine, "submit", engine.execute)
    outreach = next(
        w for w in owner.get(f"{API}/workflows").json() if w["template"] == "lead_outreach"
    )
    owner.post(f"{API}/workflows/{outreach['id']}/switch", json={"enabled": True})
    assert upload(owner, "leads", LEADS, save=True).status_code == 200
    (run,) = owner.get(f"{API}/workflow-runs", params={"workflow_id": outreach["id"]}).json()
    assert run["trigger"] == "import"
    steps = owner.get(f"{API}/workflow-runs/{run['id']}").json()["steps"]
    read = next(s for s in steps if s["node"] == "read")
    # Only the new leads, not every open one.
    assert {r["company"] for r in read["output"]["rows"]} == {"Acme Garage", "Bolt Co"}


# --- Limits shared through Redis -----------------------------------------------------------


def test_limits_are_shared_through_redis(monkeypatch):
    url = os.environ.get("NEXUS_TEST_REDIS_URL")
    if not url:
        pytest.skip("NEXUS_TEST_REDIS_URL is not set")
    client = redis.Redis.from_url(url)
    client.delete("nexus:limit:shared-test")
    monkeypatch.setattr(security, "_redis", lambda: client)
    for _ in range(2):
        security.throttle("shared-test", "Too many", limit=2)
        # Another process has no memory of its own to go by.
        security._attempts.clear()
    with pytest.raises(HTTPException) as caught:
        security.throttle("shared-test", "Too many", limit=2)
    assert caught.value.status_code == 429
    assert 0 < client.ttl("nexus:limit:shared-test") <= 300


def test_limits_still_work_when_redis_is_gone(monkeypatch):
    monkeypatch.setattr(get_settings(), "redis_url", "redis://localhost:1/0")
    gone = security._redis.__wrapped__()
    monkeypatch.setattr(security, "_redis", lambda: gone)
    started = time.monotonic()
    security.throttle("fallback-test", "Too many", limit=1)
    with pytest.raises(HTTPException):
        security.throttle("fallback-test", "Too many", limit=1)
    # Requests don't stand still while it is away.
    assert time.monotonic() - started < 2


def test_without_an_encryption_key_nothing_is_kept(owner, answers, monkeypatch):
    monkeypatch.setattr(get_settings(), "encryption_key", None)
    assert "NEXUS_ENCRYPTION_KEY" in listed(owner, "slack")["blocked"]
    assert slack(owner).status_code == 409
    assert answers["calls"] == []
