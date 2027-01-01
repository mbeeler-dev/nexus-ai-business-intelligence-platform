"""The outside services NEXUS can talk to. Each connector can test itself, and may read rows or
carry out an approved action. Addresses are fixed here, so nobody can aim the server elsewhere."""

import base64
import hashlib
import hmac
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from urllib.parse import quote, urlsplit

import httpx2

from app.config import get_settings

Rows = list[dict[str, Any]]
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"  # noqa: S105
SHOPIFY_VERSION = "2026-10"


class ServiceError(Exception):
    """The service refused or could not be reached, and nothing changed there."""


class Uncertain(ServiceError):
    """The request left, but no clear answer came back. It must not be sent again blindly."""


@dataclass
class Link:
    """What a call needs: public settings, the opened secret and a client."""

    settings: dict[str, Any]
    secret: dict[str, str]
    client: httpx2.Client

    def call(
        self, service: str, method: str, url: str, *, changes: bool = False, **options: Any
    ) -> Any:
        """One request. `changes` marks the ones that must not be repeated when in doubt."""
        doubt = Uncertain if changes else ServiceError
        try:
            response = self.client.request(method, url, **options)
        except (httpx2.ConnectError, httpx2.ConnectTimeout) as error:
            raise ServiceError(f"{service} could not be reached.") from error
        except httpx2.HTTPError as error:
            raise doubt(f"{service} did not answer.") from error
        if response.status_code in (401, 403):
            raise ServiceError(f"{service} rejected the key, or it lacks a permission.")
        if response.status_code == 429:
            raise ServiceError(f"{service} is limiting requests. Try again later.")
        if response.status_code >= 500:
            raise doubt(f"{service} returned an error ({response.status_code}).")
        if not response.is_success:
            raise ServiceError(f"{service} refused the request ({response.status_code}).")
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            # A webhook may answer with anything.
            return {}


@dataclass(frozen=True)
class Input:
    name: str
    label: str
    secret: bool = False
    pattern: str = r".{1,300}"
    hint: str = ""


@dataclass(frozen=True)
class Connector:
    title: str
    description: str
    # Asks the service who we are. Returns the name it gives itself.
    test: Callable[[Link], str]
    inputs: tuple[Input, ...] = ()
    # Google permissions, for services that people sign in to.
    scopes: tuple[str, ...] = ()
    setup: str = ""
    send: Callable[[Link, dict[str, Any], str], str] | None = None
    read: Callable[[Link, int, int], Rows] | None = None
    fields: dict[str, str] = field(default_factory=dict)


def _google(link: Link) -> dict[str, str]:
    """A short-lived token. Google's refresh token stays in the vault."""
    if "token" not in link.secret:
        app = get_settings()
        if not (app.google_client_id and app.google_client_secret):
            raise ServiceError("Google sign-in is not set up on this server.")
        answer = link.call(
            "Google",
            "POST",
            GOOGLE_TOKEN,
            data={
                "client_id": app.google_client_id,
                "client_secret": app.google_client_secret.get_secret_value(),
                "refresh_token": link.secret["refresh_token"],
                "grant_type": "refresh_token",
            },
        )
        link.secret = {**link.secret, "token": answer["access_token"]}
    return {"Authorization": f"Bearer {link.secret['token']}"}


def _test_gmail(link: Link) -> str:
    # The permission to send doesn't include reading the mailbox, so only the address is read.
    url = "https://openidconnect.googleapis.com/v1/userinfo"
    return str(link.call("Google", "GET", url, headers=_google(link))["email"])


def _send_email(link: Link, item: dict[str, Any], key: str) -> str:
    message = EmailMessage()
    message["To"], message["Subject"] = item["to"], item["subject"]
    message.set_content(item["body"])
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    answer = link.call(
        "Gmail",
        "POST",
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        headers=_google(link),
        json={"raw": raw},
        changes=True,
    )
    return f"Sent. Gmail message {answer.get('id', 'without an id')}."


def _sheet_url(link: Link, rest: str) -> str:
    sheet = quote(link.settings["spreadsheet_id"], safe="")
    return f"https://sheets.googleapis.com/v4/spreadsheets/{sheet}{rest}"


def _test_sheets(link: Link) -> str:
    url = _sheet_url(link, "?fields=properties.title")
    return str(link.call("Google Sheets", "GET", url, headers=_google(link))["properties"]["title"])


def _append_sheet(link: Link, item: dict[str, Any], key: str) -> str:
    rows: Rows = item["rows"]
    if not rows:
        raise ServiceError("There are no rows to add.")
    names = list(dict.fromkeys(name for row in rows for name in row))
    values = [[row.get(name, "") for name in names] for row in rows]
    # RAW stores a value that starts with "=" as text, never as a formula.
    url = _sheet_url(link, "/values/A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS")
    link.call(
        "Google Sheets",
        "POST",
        url,
        headers=_google(link),
        json={"values": [names, *values]},
        changes=True,
    )
    return f"Added {len(rows)} rows and a header."


def _read_sheet(link: Link, days: int, limit: int) -> Rows:
    url = _sheet_url(link, f"/values/A1:Z{limit + 1}")
    table = link.call("Google Sheets", "GET", url, headers=_google(link)).get("values", [])
    if not table:
        return []
    names = [str(n).strip()[:60] or f"column {i}" for i, n in enumerate(table[0], 1)]
    return [
        {n: _number(v) for n, v in zip(names, [*row, *[""] * len(names)], strict=False)}
        for row in table[1:]
    ]


def _number(value: Any) -> Any:
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def _analytics(link: Link, rest: str) -> str:
    return (
        "https://analyticsdata.googleapis.com/v1beta/properties/"
        f"{link.settings['property_id']}{rest}"
    )


def _test_analytics(link: Link) -> str:
    link.call("Google Analytics", "GET", _analytics(link, "/metadata"), headers=_google(link))
    return f"Property {link.settings['property_id']}"


def _read_analytics(link: Link, days: int, limit: int) -> Rows:
    answer = link.call(
        "Google Analytics",
        "POST",
        _analytics(link, ":runReport"),
        headers=_google(link),
        json={
            "dateRanges": [{"startDate": f"{days}daysAgo", "endDate": "yesterday"}],
            "dimensions": [{"name": "sessionDefaultChannelGroup"}],
            "metrics": [{"name": "sessions"}, {"name": "keyEvents"}],
            "limit": str(limit),
        },
    )
    return [
        {
            "channel": row["dimensionValues"][0]["value"],
            "sessions": float(row["metricValues"][0]["value"]),
            "conversions": float(row["metricValues"][1]["value"]),
        }
        for row in answer.get("rows", [])
    ]


def _shopify(link: Link, query: str, **variables: Any) -> Any:
    shop = f"https://{link.settings['shop']}"
    if "token" not in link.secret:
        answer = link.call(
            "Shopify",
            "POST",
            f"{shop}/admin/oauth/access_token",
            data={
                "grant_type": "client_credentials",
                "client_id": link.settings["client_id"],
                "client_secret": link.secret["client_secret"],
            },
        )
        link.secret = {**link.secret, "token": answer["access_token"]}
    answer = link.call(
        "Shopify",
        "POST",
        f"{shop}/admin/api/{SHOPIFY_VERSION}/graphql.json",
        headers={"X-Shopify-Access-Token": link.secret["token"]},
        json={"query": query, "variables": variables},
    )
    # GraphQL reports a refused query with status 200.
    if answer.get("errors"):
        raise ServiceError("Shopify refused the request. Check the app's permissions.")
    return answer["data"]


def _read_shopify(link: Link, days: int, limit: int) -> Rows:
    since = (datetime.now(UTC) - timedelta(days=days)).date()
    data = _shopify(
        link,
        "query($first: Int!, $since: String!) { orders(first: $first, query: $since, "
        "sortKey: CREATED_AT, reverse: true) { nodes { name createdAt displayFinancialStatus "
        "currentTotalPriceSet { shopMoney { amount } } } } }",
        first=limit,
        since=f"created_at:>={since}",
    )
    return [
        {
            "order": node["name"],
            "date": node["createdAt"][:10],
            "status": node["displayFinancialStatus"],
            "total": float(node["currentTotalPriceSet"]["shopMoney"]["amount"]),
        }
        for node in data["orders"]["nodes"]
    ]


def _bearer(link: Link) -> dict[str, str]:
    return {"Authorization": f"Bearer {link.secret['token']}"}


def _test_hubspot(link: Link) -> str:
    url = "https://api.hubapi.com/account-info/v3/details"
    return f"Account {link.call('HubSpot', 'GET', url, headers=_bearer(link))['portalId']}"


def _read_hubspot(link: Link, days: int, limit: int) -> Rows:
    names = ("email", "company", "lifecyclestage", "createdate")
    answer = link.call(
        "HubSpot",
        "GET",
        "https://api.hubapi.com/crm/v3/objects/contacts",
        params={"limit": min(limit, 100), "properties": ",".join(names)},
        headers=_bearer(link),
    )
    return [{n: (r["properties"].get(n) or "") for n in names} for r in answer["results"]]


def _create_contact(link: Link, item: dict[str, Any], key: str) -> str:
    properties = {"email": item["to"]}
    if company := item["rows"][0].get("company"):
        properties["company"] = str(company)
    # HubSpot refuses a second contact with the same address, so a repeat does no harm.
    answer = link.call(
        "HubSpot",
        "POST",
        "https://api.hubapi.com/crm/v3/objects/contacts",
        headers=_bearer(link),
        json={"properties": properties, "associations": []},
        changes=True,
    )
    return f"Created HubSpot contact {answer.get('id', 'without an id')}."


def _slack(link: Link, method: str, changes: bool = False, **body: Any) -> Any:
    url = f"https://slack.com/api/{method}"
    answer = link.call("Slack", "POST", url, headers=_bearer(link), json=body, changes=changes)
    # Slack reports problems with status 200.
    if not answer.get("ok"):
        reason = re.sub(r"[^a-z_]", "", str(answer.get("error", "unknown")))[:60]
        raise ServiceError(f"Slack refused the request ({reason}).")
    return answer


def _test_slack(link: Link) -> str:
    return str(_slack(link, "auth.test")["team"])


def _post_slack(link: Link, item: dict[str, Any], key: str) -> str:
    # Escaped as Slack asks, so that a customer's text can't ping a whole channel.
    text = item["body"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    _slack(link, "chat.postMessage", changes=True, channel=item["to"], text=text)
    return f"Posted to {item['to']}."


def _test_stripe(link: Link) -> str:
    answer = link.call(
        "Stripe", "GET", "https://api.stripe.com/v1/charges?limit=1", headers=_bearer(link)
    )
    live = "_live_" in link.secret["token"]
    assert isinstance(answer.get("data"), list)
    return "Live payments" if live else "Test mode"


def _read_stripe(link: Link, days: int, limit: int) -> Rows:
    since = int((datetime.now(UTC) - timedelta(days=days)).timestamp())
    answer = link.call(
        "Stripe",
        "GET",
        "https://api.stripe.com/v1/charges",
        params={"limit": min(limit, 100), "created[gte]": since},
        headers=_bearer(link),
    )
    return [
        {
            "date": str(datetime.fromtimestamp(c["created"], UTC).date()),
            # shortcut: assumes a currency with cents, handle yen and others when needed.
            "amount": c["amount"] / 100,
            "refunded": c["amount_refunded"] / 100,
            "currency": c["currency"].upper(),
            "status": c["status"],
        }
        for c in answer["data"]
    ]


def sign(secret: str, timestamp: str, body: bytes) -> str:
    """The signature on webhooks in both directions."""
    digest = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return f"sha256={digest.hexdigest()}"


def _post_webhook(link: Link, content: dict[str, Any], key: str) -> None:
    url = link.settings["url"]
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.port not in (None, 443)
        or parts.hostname not in get_settings().webhook_hosts
    ):
        allowed = ", ".join(get_settings().webhook_hosts) or "none yet"
        raise ServiceError(
            "Webhooks can only go to https:// addresses on hosts listed in NEXUS_WEBHOOK_HOSTS. "
            f"Listed: {allowed}."
        )
    body = json.dumps(content, default=str).encode()
    timestamp = str(int(time.time()))
    link.call(
        "The webhook",
        "POST",
        url,
        content=body,
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": key,
            "X-Nexus-Timestamp": timestamp,
            "X-Nexus-Signature": sign(link.secret["signing_secret"], timestamp, body),
        },
        changes=True,
    )


def _test_webhook(link: Link) -> str:
    _post_webhook(link, {"type": "nexus.test"}, f"test-{time.time_ns()}")
    return str(urlsplit(link.settings["url"]).hostname)


def _send_webhook(link: Link, item: dict[str, Any], key: str) -> str:
    content = {"type": "nexus.workflow", "text": item["body"], "rows": item["rows"]}
    _post_webhook(link, content, key)
    return "Delivered. The receiver confirmed it."


_GOOGLE_SETUP = "You sign in with Google and choose what to allow. NEXUS never sees your password."
CONNECTORS: dict[str, Connector] = {
    "gmail": Connector(
        "Gmail",
        "Sends approved emails from your address. Can't read your mail.",
        _test_gmail,
        scopes=("openid", "email", "https://www.googleapis.com/auth/gmail.send"),
        setup=_GOOGLE_SETUP,
        send=_send_email,
    ),
    "google_sheets": Connector(
        "Google Sheets",
        "Reads rows from one spreadsheet, and adds approved rows to it.",
        _test_sheets,
        inputs=(
            Input(
                "spreadsheet_id",
                "Spreadsheet ID",
                pattern=r"[A-Za-z0-9_-]{20,100}",
                hint="The long part of its address, between /d/ and /edit.",
            ),
        ),
        scopes=("https://www.googleapis.com/auth/spreadsheets",),
        setup=_GOOGLE_SETUP,
        send=_append_sheet,
        read=_read_sheet,
    ),
    "google_analytics": Connector(
        "Google Analytics",
        "Reads sessions and conversions by channel. Can't change anything.",
        _test_analytics,
        inputs=(Input("property_id", "Property ID", pattern=r"\d{5,15}", hint="Digits only."),),
        scopes=("https://www.googleapis.com/auth/analytics.readonly",),
        setup=_GOOGLE_SETUP,
        read=_read_analytics,
        fields={"channel": "text", "sessions": "number", "conversions": "number"},
    ),
    "shopify": Connector(
        "Shopify",
        "Reads recent orders. Can't change anything.",
        lambda link: str(_shopify(link, "{ shop { name } }")["shop"]["name"]),
        inputs=(
            Input(
                "shop",
                "Store address",
                pattern=r"[a-z0-9][a-z0-9-]{0,60}\.myshopify\.com",
                hint="Such as your-store.myshopify.com.",
            ),
            Input("client_id", "Client ID", pattern=r"[A-Za-z0-9_-]{10,100}"),
            Input("client_secret", "Client secret", secret=True),
        ),
        setup="In Shopify's Dev Dashboard, create an app with the read_orders scope and install "
        "it on your store.",
        read=_read_shopify,
        fields={"order": "text", "date": "text", "status": "text", "total": "number"},
    ),
    "hubspot": Connector(
        "HubSpot",
        "Reads contacts, and creates approved ones.",
        _test_hubspot,
        inputs=(Input("token", "Private app token", secret=True),),
        setup="In HubSpot, create a private app that may read and write contacts.",
        send=_create_contact,
        read=_read_hubspot,
        fields={"email": "text", "company": "text", "lifecyclestage": "text", "createdate": "text"},
    ),
    "slack": Connector(
        "Slack",
        "Posts approved messages to a channel. Can't read messages.",
        _test_slack,
        inputs=(Input("token", "Bot token", secret=True, pattern=r"xoxb-.{10,300}"),),
        setup="Create a Slack app with the chat:write scope, install it and invite it to the "
        "channel.",
        send=_post_slack,
    ),
    "stripe": Connector(
        "Stripe",
        "Reads recent charges. Can't move money.",
        _test_stripe,
        inputs=(
            # Only restricted keys: a full key could move money, and this never needs to.
            Input(
                "token",
                "Restricted key",
                secret=True,
                pattern=r"rk_(live|test)_.{10,300}",
                hint="Starts with rk_. Full secret keys are refused.",
            ),
        ),
        setup="In Stripe, create a restricted key that may only read charges.",
        read=_read_stripe,
        fields={
            "date": "text",
            "amount": "number",
            "refunded": "number",
            "currency": "text",
            "status": "text",
        },
    ),
    "webhook": Connector(
        "Webhook",
        "Sends approved rows to an address of yours, signed so you can check where they came from.",
        _test_webhook,
        inputs=(
            Input("url", "Address", pattern=r"https://.{4,500}"),
            Input("signing_secret", "Signing secret", secret=True, pattern=r".{16,300}"),
        ),
        setup="The server's operator lists the allowed hosts in NEXUS_WEBHOOK_HOSTS.",
        send=_send_webhook,
    ),
}
# Which service carries out which action.
CARRIERS = {
    "send_email": "gmail",
    "post_slack": "slack",
    "append_sheet": "google_sheets",
    "create_contact": "hubspot",
    "send_webhook": "webhook",
}
