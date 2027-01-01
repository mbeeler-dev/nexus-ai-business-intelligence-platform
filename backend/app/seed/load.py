"""Load the synthetic company. Usage: python -m app.seed.load [--reset]"""

import argparse
from pathlib import Path

import pandas as pd
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app import models as m
from app.ai.evals import evaluate_missing
from app.config import get_settings
from app.db import SessionLocal
from app.security import hash_password
from app.seed.generate import generate
from app.services.knowledge import Duplicate, add_document
from app.services.predictions import train_missing
from app.workflows.templates import install

SLUG = "apex-performance-supply"
DEMO_EMAIL = "demo@apex.example"
# Parents before children.
BUSINESS_TABLES: list[type[m.OrgRow]] = [
    m.Product,
    m.InventoryItem,
    m.Campaign,
    m.AdSpend,
    m.DailyTraffic,
    m.Customer,
    m.Order,
    m.OrderItem,
    m.SupportTicket,
    m.ProductReview,
    m.Lead,
    m.OperatingExpense,
    m.Decision,
]
PARENTS = {
    "product_id": "products",
    "campaign_id": "campaigns",
    "customer_id": "customers",
    "order_id": "orders",
}


def _copy(
    db: Session, table: str, frame: pd.DataFrame, org_id: int, offsets: dict[str, int]
) -> None:
    """Bulk load one table, shifting the generator's ids past the ids already in use."""
    offsets[table] = db.scalar(text(f"select coalesce(max(id), 0) from {table}")) or 0  # noqa: S608
    frame = frame.assign(
        org_id=org_id, id=range(offsets[table] + 1, offsets[table] + len(frame) + 1)
    )
    for column, parent in PARENTS.items():
        if column in frame:
            frame[column] += offsets[parent]
    rows = frame.astype(object).where(frame.notna(), None)
    cursor = db.connection().connection.cursor()
    with cursor.copy(f"copy {table} ({', '.join(rows.columns)}) from stdin") as copy:
        for row in rows.itertuples(index=False, name=None):
            copy.write_row(row)
    db.execute(
        text(
            f"select setval(pg_get_serial_sequence('{table}', 'id'), max(id)) from {table}"  # noqa: S608
        )
    )


def load(db: Session, *, reset: bool = False) -> bool:
    """Create the demo organization. Returns False, changing nothing, if it already exists."""
    settings = get_settings()
    if settings.admin_password is None:
        raise SystemExit("Set NEXUS_ADMIN_PASSWORD before seeding (scripts/setup.sh does this).")
    existing = db.scalar(select(m.Organization).where(m.Organization.slug == SLUG))
    if existing and not reset:
        return False
    if existing:
        # Children first: the same-organization keys do not cascade.
        tables: list[type[m.OrgRow]] = [
            m.Evaluation,
            m.RevokedSession,
            m.Notification,
            m.WorkflowStep,
            m.ModelVersion,
            m.Approval,
            m.WorkflowRun,
            m.Workflow,
            m.Connection,
            m.DataImport,
            m.RunEvent,
            m.AgentTask,
            m.Run,
            m.AgentSetting,
            m.Message,
            m.Conversation,
            m.Chunk,
            m.Document,
            m.AuditLog,
            *reversed(BUSINESS_TABLES),
            m.User,
        ]
        for model in tables:
            db.execute(delete(model).where(model.org_id == existing.id))
        db.delete(existing)
        db.flush()

    organization = m.Organization(name="Apex Performance Supply", slug=SLUG, is_synthetic=True)
    db.add(organization)
    db.flush()
    db.add_all(
        [
            m.User(
                org_id=organization.id,
                email=settings.admin_email.lower(),
                name="Workspace Owner",
                role=m.Role.OWNER,
                password_hash=hash_password(settings.admin_password.get_secret_value()),
            ),
            m.User(
                org_id=organization.id, email=DEMO_EMAIL, name="Demo Visitor", role=m.Role.VIEWER
            ),
        ]
    )
    db.flush()
    frames = generate()
    offsets: dict[str, int] = {}
    for model in BUSINESS_TABLES:
        table = model.__tablename__
        _copy(db, table, frames[table], organization.id, offsets)
    db.commit()
    db.execute(text("analyze"))
    db.commit()
    return True


DOCUMENTS = Path(__file__).parent / "documents"
# Everything else is readable by every role.
RESTRICTED = {"executive-planning-memo.txt": m.Role.ADMIN}


def load_documents(db: Session) -> int:
    """Add the sample documents the demo company does not have yet. Returns how many."""
    org_id = db.scalars(select(m.Organization.id).where(m.Organization.slug == SLUG)).one()
    added = 0
    for path in sorted(DOCUMENTS.iterdir()):
        try:
            with db.begin_nested():
                add_document(
                    db,
                    org_id,
                    path.name,
                    path.read_bytes(),
                    title=path.stem.replace("-", " ").capitalize(),
                    min_role=RESTRICTED.get(path.name, m.Role.VIEWER),
                    uploaded_by="Sample data",
                    is_synthetic=True,
                )
            added += 1
        except Duplicate:
            continue
    db.commit()
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reset", action="store_true", help="delete the demo company and reload it"
    )
    with SessionLocal() as db:
        if load(db, reset=parser.parse_args().reset):
            print(
                f"Loaded {db.scalar(select(func.count()).select_from(m.Order)):,} synthetic orders."
            )
        else:
            print("Demo company already loaded. Use --reset to rebuild it.")
        print(f"Added {load_documents(db)} sample documents.")
        org_id = db.scalars(select(m.Organization.id).where(m.Organization.slug == SLUG)).one()
        owner = db.scalars(
            select(m.User.id).where(m.User.org_id == org_id, m.User.role == m.Role.OWNER)
        ).first()
        if owner is not None:
            print(f"Added {install(db, org_id, owner)} example workflows.")
            db.commit()
        print(f"Trained {train_missing(db, org_id)} predictive models.")
        db.commit()
    if evaluate_missing(org_id):
        print("Tested the fixed rules on the evaluation questions. See AI Observatory.")


if __name__ == "__main__":
    main()
