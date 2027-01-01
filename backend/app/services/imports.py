"""Loads CSV files into the company's records. Every row is checked before any is saved."""

import csv
import hashlib
import io
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DataImport, InventoryItem, Lead, OperatingExpense, Product
from app.schemas import ImportPreview, ImportProblem

MAX_ROWS = 5000
MAX_BYTES = 2 * 1024 * 1024
SHOWN = 20


class ImportRefused(Exception):
    """The file can't be imported. The message is safe to show."""


def _amount(value: Any) -> Any:
    return re.sub(r"[$,\s]", "", value) if isinstance(value, str) else value


def _not_future(value: date) -> date:
    if value > date.today():
        raise ValueError("the date is in the future")
    return value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Money = Annotated[
    float, BeforeValidator(_amount), Field(ge=0, lt=10_000_000_000, allow_inf_nan=False)
]
Count = Annotated[int, BeforeValidator(_amount), Field(ge=0, le=1_000_000)]


class LeadRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    contact_email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            to_lower=True,
            max_length=320,
            pattern=r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$",
        ),
    ]
    source: Name
    industry: Name
    # At least one, because the lead model works with its logarithm.
    vehicle_count: Annotated[Count, Field(ge=1)]
    engagement_visits: Count = 0
    created_on: Annotated[date, AfterValidator(_not_future)]
    estimated_value: Money


class ExpenseRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: Annotated[
        date,
        # People write months as 2026-11 as well as 2026-11-01.
        BeforeValidator(lambda v: f"{v.strip()}-01" if re.fullmatch(r"\s*\d{4}-\d\d\s*", v) else v),
    ]
    category: Name
    amount: Money


class InventoryRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: Name
    on_hand: Count
    counted_on: Annotated[date, AfterValidator(_not_future)]


@dataclass
class Plan:
    """What an import would do, worked out against the records as they are now."""

    added: list[Any]
    updated: int
    unchanged: int


def _leads(db: Session, org_id: int, rows: list[LeadRow]) -> Plan:
    known = {
        (email, created)
        for email, created in db.execute(
            select(Lead.contact_email, Lead.created_on).where(
                Lead.org_id == org_id, Lead.contact_email.in_([r.contact_email for r in rows])
            )
        )
    }
    new = [
        Lead(org_id=org_id, status="open", **r.model_dump())
        for r in rows
        if (r.contact_email, r.created_on) not in known
    ]
    return Plan(new, 0, len(rows) - len(new))


def _expenses(db: Session, org_id: int, rows: list[ExpenseRow]) -> Plan:
    stored = {
        (e.month, e.category): e
        for e in db.scalars(select(OperatingExpense).where(OperatingExpense.org_id == org_id))
    }
    plan = Plan([], 0, 0)
    for row in rows:
        old = stored.get((row.month, row.category))
        if old is None:
            plan.added.append(OperatingExpense(org_id=org_id, **row.model_dump()))
        elif round(float(old.amount), 2) == round(row.amount, 2):
            plan.unchanged += 1
        else:
            old.amount = row.amount  # type: ignore[assignment]
            plan.updated += 1
    return plan


def _inventory(db: Session, org_id: int, rows: list[InventoryRow]) -> Plan:
    stored = {
        sku: item
        for sku, item in db.execute(
            select(Product.sku, InventoryItem)
            .join(InventoryItem, InventoryItem.product_id == Product.id)
            .where(Product.org_id == org_id, InventoryItem.org_id == org_id)
        )
    }
    if unknown := [r.sku for r in rows if r.sku not in stored]:
        raise ImportRefused(f"These products don't exist here: {', '.join(unknown[:5])}.")
    plan = Plan([], 0, 0)
    for row in rows:
        item = stored[row.sku]
        if (item.on_hand, item.counted_on) == (row.on_hand, row.counted_on):
            plan.unchanged += 1
        else:
            item.on_hand, item.counted_on = row.on_hand, row.counted_on
            plan.updated += 1
    return plan


@dataclass(frozen=True)
class Kind:
    title: str
    effect: str
    row: type[BaseModel]
    # The columns that make a row unique within a file.
    key: tuple[str, ...]
    plan: Callable[[Session, int, list[Any]], Plan]
    example: str


ImportKind = Literal["leads", "expenses", "inventory"]
KINDS: dict[ImportKind, Kind] = {
    "leads": Kind(
        "Wholesale leads",
        "Adds new open leads. A lead with the same email and date is left alone.",
        LeadRow,
        ("contact_email", "created_on"),
        _leads,
        "Example Garage,buyer@garage.example,Referral,Repair garage,12,3,2026-11-30,8500",
    ),
    "expenses": Kind(
        "Operating expenses",
        "Adds monthly amounts. An existing amount for the same month and category is replaced.",
        ExpenseRow,
        ("month", "category"),
        _expenses,
        "2026-11,Software,4200.00",
    ),
    "inventory": Kind(
        "Stock counts",
        "Updates the count of products that exist already.",
        InventoryRow,
        ("sku",),
        _inventory,
        "BRK-1001,140,2026-11-30",
    ),
}


def columns(kind: ImportKind) -> list[str]:
    return list(KINDS[kind].row.model_fields)


def _read(kind: ImportKind, data: bytes) -> tuple[list[Any], list[ImportProblem]]:
    if len(data) > MAX_BYTES:
        raise ImportRefused("The file is over 2 MB.")
    try:
        # Excel starts its UTF-8 files with a mark that utf-8-sig removes.
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ImportRefused("Save the file as CSV with UTF-8 encoding.") from error
    if "\0" in content:
        raise ImportRefused("This is not a CSV file.")
    spec = KINDS[kind]
    try:
        reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
        names = [(n or "").strip().lower().replace(" ", "_") for n in reader.fieldnames or []]
        needed = {n for n, f in spec.row.model_fields.items() if f.is_required()}
        if missing := sorted(needed - set(names)):
            raise ImportRefused(f"The file has no column for: {', '.join(missing)}.")
        if extra := sorted(set(names) - set(spec.row.model_fields)):
            raise ImportRefused(f"Remove these columns first: {', '.join(extra)}.")
        if len(set(names)) != len(names):
            raise ImportRefused("Two columns have the same name.")
        reader.fieldnames = names
        rows: list[Any] = []
        problems: list[ImportProblem] = []
        seen: dict[tuple[Any, ...], int] = {}
        for raw in reader:
            line = reader.line_num
            if len(rows) + len(problems) >= MAX_ROWS:
                raise ImportRefused(f"A file can have up to {MAX_ROWS:,} rows.")
            if None in raw or None in raw.values():
                problems.append(ImportProblem(line=line, message="It has too many or few values."))
                continue
            try:
                row = spec.row.model_validate(raw)
            except ValidationError as error:
                first = error.errors()[0]
                where = str(first["loc"][0])
                problems.append(ImportProblem(line=line, message=f"{where}: {first['msg']}."))
                continue
            key = tuple(getattr(row, name) for name in spec.key)
            if isinstance(row, ExpenseRow) and row.month.day != 1:
                problems.append(ImportProblem(line=line, message="month: Use the first day."))
            elif key in seen:
                message = f"It repeats line {seen[key]}."
                problems.append(ImportProblem(line=line, message=message))
            else:
                seen[key] = line
                rows.append(row)
    except csv.Error as error:
        raise ImportRefused(f"The file is not a valid CSV: {error}.") from error
    if not rows and not problems:
        raise ImportRefused("The file has no rows.")
    return rows, problems


def load(
    db: Session, org_id: int, kind: ImportKind, filename: str, data: bytes, by: str, save: bool
) -> tuple[ImportPreview, DataImport | None, list[Any]]:
    """Check a file, and with `save` also store it. All of it or nothing. The caller commits."""
    digest = hashlib.sha256(data).hexdigest()
    latest = db.scalar(
        select(DataImport)
        .where(DataImport.org_id == org_id, DataImport.kind == kind)
        .order_by(DataImport.id.desc())
        .limit(1)
    )
    # Only the latest: an older file may be loaded again to undo a newer one.
    if latest and latest.content_hash == digest:
        raise ImportRefused(
            f"This file was the last one imported, on {latest.created_at:%Y-%m-%d}."
        )
    rows, problems = _read(kind, data)
    with db.no_autoflush:
        plan = KINDS[kind].plan(db, org_id, rows)
    preview = ImportPreview(
        rows=len(rows) + len(problems),
        added=len(plan.added),
        updated=plan.updated,
        unchanged=plan.unchanged,
        problems=problems[:SHOWN],
        problem_count=len(problems),
        sample=[r.model_dump(mode="json") for r in rows[:5]],
    )
    if not save:
        db.rollback()
        return preview, None, []
    if problems:
        db.rollback()
        raise ImportRefused(f"{len(problems)} rows have problems. Nothing was imported.")
    record = DataImport(
        org_id=org_id,
        kind=kind,
        filename=filename[:255],
        content_hash=digest,
        added=len(plan.added),
        updated=plan.updated,
        unchanged=plan.unchanged,
        imported_by=by,
    )
    db.add_all([*plan.added, record])
    db.flush()
    return preview, record, plan.added
