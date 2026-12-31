from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import DB, Analyst, Viewer
from app.api.knowledge import document_for, documents_for
from app.config import get_settings
from app.models import AuditLog, Document
from app.schemas import DocumentOut, ResearchSourcesOut, WebSourceIn
from app.security import throttle
from app.services import knowledge, websources
from app.services.parsing import UnreadableFile

router = APIRouter(prefix="/research", tags=["research"])
IS_WEB = func.jsonb_exists(Document.details, "url")


@router.get("/sources")
def list_sources(user: Viewer, db: DB) -> ResearchSourcesOut:
    return ResearchSourcesOut(
        allowed_hosts=get_settings().research_hosts,
        sources=[DocumentOut.model_validate(d) for d in documents_for(db, user, IS_WEB)],
    )


@router.post("/sources", status_code=201)
def add_source(body: WebSourceIn, user: Analyst, db: DB) -> DocumentOut:
    """Save a copy of one public page, so that research quotes text people can check."""
    throttle(f"source:{user.id}", "Too many pages. Try again in a few minutes.", limit=20)
    try:
        # No database work has started, so the slow request holds no transaction.
        url, kind, data = websources.fetch(body.url)
        name = url.rstrip("/").rsplit("/", 1)[-1][:200] or "page"
        old = select(Document).where(
            Document.org_id == user.org_id, Document.details["url"].astext == url
        )
        for document in db.scalars(old):
            db.delete(document)
        db.flush()
        document = knowledge.add_document(
            db,
            user.org_id,
            f"{name}.{kind}",
            data,
            title=name,
            min_role="viewer",
            uploaded_by=user.name,
            url=url,
        )
    except (websources.SourceRefused, UnreadableFile) as error:
        raise HTTPException(422, str(error)) from error
    except knowledge.Duplicate as error:
        raise HTTPException(409, "This content is already stored.") from error
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action="research.add_source",
            detail={"document_id": document.id, "url": url},
        )
    )
    db.commit()
    return document_for(db, user, document.id)
