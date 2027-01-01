"""Tests run against a real PostgreSQL database that is dropped and rebuilt on every run."""

import os
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from alembic.config import Config
from sqlalchemy import create_engine, make_url, select, text

URL = make_url(
    os.environ.get("NEXUS_TEST_DATABASE_URL", "postgresql+psycopg://localhost:5432/nexus_test")
)
assert URL.database and URL.database.endswith("_test"), "refusing to drop a non-test database"
os.environ.update(
    NEXUS_ENV="test",
    NEXUS_DATABASE_URL=URL.render_as_string(hide_password=False),
    NEXUS_JWT_SECRET="test-secret-that-is-at-least-32-bytes-long",
    NEXUS_ADMIN_PASSWORD="owner-password",
    NEXUS_ADMIN_EMAIL="owner@apex.example",
    NEXUS_DEMO_MODE="true",
    NEXUS_LOG_LEVEL="ERROR",
    NEXUS_AI_PROVIDER="none",
    NEXUS_ENCRYPTION_KEY="0" * 64,
    NEXUS_GOOGLE_CLIENT_ID="test-client",
    NEXUS_GOOGLE_CLIENT_SECRET="test-secret",
    NEXUS_WEBHOOK_HOSTS='["hooks.example.com"]',
    NEXUS_REDIS_URL="",
)

from fastapi.testclient import TestClient  # noqa: E402

from alembic import command  # noqa: E402
from app import models as m  # noqa: E402
from app import security  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed.generate import generate  # noqa: E402
from app.seed.load import load, load_documents  # noqa: E402
from app.services.predictions import train_missing  # noqa: E402
from app.workflows.templates import install  # noqa: E402

BACKEND = Path(__file__).parents[1]


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    server = create_engine(URL.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"drop database if exists {URL.database} with (force)"))
        # Parts of the suite that run at the same time can copy one finished test database.
        template = os.environ.get("NEXUS_TEST_TEMPLATE", "template1")
        connection.execute(text(f'create database {URL.database} template "{template}"'))
    if template != "template1":
        yield
        engine.dispose()
        return
    config = Config(BACKEND / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(config, "head")
    with SessionLocal() as db:
        load(db)
        load_documents(db)
        train_missing(db, 1)
        owner = db.scalars(select(m.User.id).where(m.User.email == "owner@apex.example")).one()
        install(db, 1, owner)
        _load_rival(db)
    yield
    engine.dispose()


def _load_rival(db) -> None:
    """A second organization with one $1,000 order, to prove data never crosses over."""
    org = m.Organization(name="Rival Parts", slug="rival")
    db.add(org)
    db.flush()
    customer = m.Customer(
        org_id=org.id, name="R", email="r@example.com", region="West", segment="DIY",
        acquisition_channel="Direct", acquired_on=date(2026, 11, 10),
    )  # fmt: skip
    product = m.Product(
        org_id=org.id, sku="R-1", name="Rival Rotor", category="Rival Goods", brand="Rival",
        price=1000, unit_cost=400,
    )  # fmt: skip
    db.add_all([customer, product])
    db.flush()
    order = m.Order(
        org_id=org.id, customer_id=customer.id, channel="Direct", order_date=date(2026, 11, 10),
        status="completed", subtotal=1000, discount=0, refund_amount=0,
    )  # fmt: skip
    db.add(order)
    db.flush()
    db.add(
        m.OrderItem(
            org_id=org.id, order_id=order.id, product_id=product.id, quantity=1,
            unit_price=1000, unit_cost=400,
        )
    )  # fmt: skip
    for role in ("owner", "analyst"):
        db.add(
            m.User(
                org_id=org.id, email=f"{role}@rival.example", name=f"Rival {role}", role=role,
                password_hash=security.hash_password("rival-password"),
            )
        )  # fmt: skip
    db.commit()


@pytest.fixture(autouse=True)
def fresh_throttle() -> None:
    security._attempts.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def sign_in(email: str, password: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture
def owner() -> TestClient:
    return sign_in("owner@apex.example", "owner-password")


@pytest.fixture
def rival() -> TestClient:
    return sign_in("owner@rival.example", "rival-password")


@pytest.fixture
def demo(client: TestClient) -> TestClient:
    assert client.post("/api/v1/auth/demo").status_code == 200
    return client


@pytest.fixture(scope="session")
def frames() -> dict[str, pd.DataFrame]:
    return generate()
