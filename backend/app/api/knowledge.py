from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Form, HTTPException, Response, UploadFile
from sqlalchemy import func, select

from app.api.deps import DB, Admin, Analyst, Viewer
from app.models import AuditLog, Chunk, Document
from app.schemas import (
    AccessLevel,
    DocumentDetailOut,
    DocumentOut,
    EvaluationOut,
    PassageOut,
    SearchIn,
    SearchOut,
)
from app.security import roles_up_to, throttle
from app.services import evaluation
from app.services import knowledge as service
from app.services.parsing import MAX_BYTES, UnreadableFile

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
log = structlog.get_logger()


def documents_for(db: DB, user: Viewer, *filters: Any) -> Any:
    """Documents this user may read, with their passage counts."""
    return db.execute(
        select(
            *Document.__table__.columns,
            func.count(Chunk.id).label("passages"),
            func.count(Chunk.id).filter(Chunk.suspicious).label("suspicious_passages"),
        )
        .join(Chunk, (Chunk.org_id == Document.org_id) & (Chunk.document_id == Document.id))
        .where(
            Document.org_id == user.org_id, Document.min_role.in_(roles_up_to(user.role)), *filters
        )
        .group_by(Document.id)
        .order_by(Document.created_at.desc(), Document.id.desc())
    ).all()


def document_for(db: DB, user: Viewer, document_id: int) -> DocumentOut:
    rows = documents_for(db, user, Document.id == document_id)
    if not rows:
        # The same reply for "missing" and "not allowed", so ids reveal nothing.
        raise HTTPException(404, "Document not found.")
    return DocumentOut.model_validate(rows[0])


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(user: Viewer, db: DB) -> Any:
    return documents_for(db, user)


@router.post("/documents", status_code=201)
def upload_document(
    user: Analyst,
    db: DB,
    file: UploadFile,
    title: Annotated[str, Form(max_length=200)] = "",
    min_role: Annotated[AccessLevel, Form()] = "viewer",
) -> DocumentOut:
    throttle(f"upload:{user.id}", "Too many uploads. Try again in a few minutes.", limit=30)
    if min_role not in roles_up_to(user.role):
        raise HTTPException(422, "You can't limit a document to a role above your own.")
    filename = (file.filename or "file").replace("\\", "/").rsplit("/", 1)[-1][-255:]
    try:
        document = service.add_document(
            db,
            user.org_id,
            filename,
            file.file.read(MAX_BYTES + 1),
            title=title.strip() or filename.rsplit(".", 1)[0][:200],
            min_role=min_role,
            uploaded_by=user.name,
        )
    except UnreadableFile as error:
        raise HTTPException(422, str(error)) from error
    except service.Duplicate as error:
        visible = error.existing.min_role in roles_up_to(user.role)
        name = f' as "{error.existing.title}"' if visible else " in a document you can't open"
        raise HTTPException(409, f"This content is already stored{name}.") from error
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action="document.upload",
            detail={"document_id": document.id, "title": document.title, "access": min_role},
        )
    )
    db.commit()
    return document_for(db, user, document.id)


@router.get("/documents/{document_id}")
def read_document(document_id: int, user: Viewer, db: DB) -> DocumentDetailOut:
    document = document_for(db, user, document_id)
    chunks = db.scalars(
        select(Chunk)
        .where(Chunk.org_id == user.org_id, Chunk.document_id == document_id)
        .order_by(Chunk.position)
    )
    return DocumentDetailOut(
        document=document, content=[PassageOut.model_validate(c) for c in chunks]
    )


@router.delete("/documents/{document_id}", status_code=204, response_class=Response)
def delete_document(document_id: int, user: Admin, db: DB) -> None:
    found = document_for(db, user, document_id)
    db.delete(db.get_one(Document, document_id))
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action="document.delete",
            detail={"document_id": document_id, "title": found.title},
        )
    )
    db.commit()


@router.post("/search")
def search(body: SearchIn, user: Viewer, db: DB) -> SearchOut:
    """Hybrid search by meaning and by words. Returns nothing rather than a weak match."""
    return SearchOut(hits=service.search(db, user.org_id, user.role, body.question))


@router.get("/evaluation")
def evaluate(user: Viewer, db: DB) -> EvaluationOut:
    """Runs the fixed evaluation questions through each search mode, now, and scores them."""
    throttle(f"evaluation:{user.id}", "Wait a minute before running this again.", limit=10)
    try:
        return evaluation.evaluate(db, user.org_id, user.role)
    except evaluation.NoSampleDocuments as error:
        raise HTTPException(409, str(error)) from error
