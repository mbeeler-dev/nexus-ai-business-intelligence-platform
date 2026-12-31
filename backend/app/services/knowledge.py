"""Document storage and hybrid search. Access is decided here, in SQL, never by a model."""

import hashlib
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, select, text
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.orm import Session
from sqlalchemy.types import String

from app.models import EMBEDDING_SIZE, Chunk, Document
from app.schemas import PassageHit, SearchMode
from app.security import roles_up_to
from app.services import embeddings
from app.services.parsing import parse

# Below this similarity a passage is treated as unrelated, even if it shares words.
# Chosen on the evaluation questions: see app/services/evaluation.py.
MIN_SIMILARITY = 0.25
CANDIDATES = 20


class Duplicate(Exception):
    """The same text is already stored."""

    def __init__(self, existing: Document) -> None:
        self.existing = existing


def add_document(
    db: Session,
    org_id: int,
    filename: str,
    data: bytes,
    *,
    title: str,
    min_role: str,
    uploaded_by: str,
    is_synthetic: bool = False,
    url: str | None = None,
) -> Document:
    """Parse, embed and store a file. The caller commits."""
    kind, passages, details = parse(filename, data)
    if url:
        details["url"] = url
        title = details.pop("page_title", None) or title
    joined = "\n".join(p.text for p in passages)
    content_hash = hashlib.sha256(" ".join(joined.lower().split()).encode()).hexdigest()
    same = (Document.org_id == org_id, Document.content_hash == content_hash)
    if existing := db.scalar(select(Document).where(*same)):
        raise Duplicate(existing)
    # The title gives a lone paragraph its context. Only the passage itself is stored and shown.
    vectors = embeddings.embed([f"{title}\n{p.text}" for p in passages])
    values = {
        "org_id": org_id, "title": title, "filename": filename, "kind": kind,
        "size_bytes": len(data), "content_hash": content_hash, "min_role": min_role,
        "details": details, "is_synthetic": is_synthetic,
        "embedding_model": embeddings.MODEL, "uploaded_by": uploaded_by,
    }  # fmt: skip
    # Two people can upload the same file at once; the unique key decides who was first.
    document: Document | None = db.scalar(
        insert(Document).values(values).on_conflict_do_nothing().returning(Document)
    )
    if document is None:
        raise Duplicate(db.scalars(select(Document).where(*same)).one())
    db.add_all(
        Chunk(
            org_id=org_id, document_id=document.id, position=position, location=p.location,
            text=p.text, suspicious=p.suspicious, embedding=vector,
        )
        for position, (p, vector) in enumerate(zip(passages, vectors, strict=True))
    )  # fmt: skip
    db.flush()
    return document


# Ranks by meaning and by words separately, then merges the two lists with reciprocal rank
# fusion. Words are OR-ed: a question rarely repeats every word of its answer.
_SEARCH = text("""
    with allowed as (
        select c.id, c.search, c.embedding <=> :vector as distance
        from chunks c join documents d on d.org_id = c.org_id and d.id = c.document_id
        where c.org_id = :org and d.min_role = any(:roles)
          and (not :web_only or jsonb_exists(d.details, 'url'))
    ), asked as (
        select replace(plainto_tsquery('english', :question)::text, '&', '|')::tsquery as words
    ), by_meaning as (
        select id, row_number() over (order by distance, id) as place
        from allowed order by distance, id limit :candidates
    ), by_words as (
        select id, row_number() over (order by ts_rank_cd(search, words, 1) desc, id) as place
        from allowed, asked where search @@ words
        order by place limit :candidates
    )
    select c.id, c.document_id, c.location, c.text, c.suspicious, d.title, d.kind,
           d.details ->> 'url' as url,
           1 - a.distance as similarity, m.place as meaning_place, w.place as word_place,
           (case when :use_meaning then coalesce(1.0 / (60 + m.place), 0) else 0 end
            + case when :use_words then coalesce(1.0 / (60 + w.place), 0) else 0 end)::float8
               as score
    from allowed a
    join chunks c on c.id = a.id
    join documents d on d.org_id = c.org_id and d.id = c.document_id
    left join by_meaning m on m.id = a.id
    left join by_words w on w.id = a.id
    where (:use_meaning and m.id is not null) or (:use_words and w.id is not null)
    order by score desc, similarity desc, c.id
""").bindparams(
    bindparam("vector", type_=Vector(EMBEDDING_SIZE)), bindparam("roles", type_=ARRAY(String))
)


def search(
    db: Session,
    org_id: int,
    role: str,
    question: str,
    limit: int = 5,
    *,
    mode: SearchMode = "hybrid",
    web_only: bool = False,
) -> list[PassageHit]:
    """The passages this role may read that best match the question, or none if nothing is close."""
    params: dict[str, Any] = {
        "vector": embeddings.embed([question])[0],
        "org": org_id,
        "roles": roles_up_to(role),
        "question": question,
        "candidates": CANDIDATES,
        "web_only": web_only,
        "use_meaning": mode != "keyword",
        "use_words": mode != "semantic",
    }
    rows = db.execute(_SEARCH, params).mappings().all()
    if mode != "keyword":
        rows = [r for r in rows if r["similarity"] >= MIN_SIMILARITY]
    return [PassageHit.model_validate(dict(r)) for r in rows[:limit]]
