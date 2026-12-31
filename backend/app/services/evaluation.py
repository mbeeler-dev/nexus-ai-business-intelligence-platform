"""Scores document search on fixed questions about the sample documents. Computed on request
against the live database, so the numbers always describe the search that is running."""

import json
from pathlib import Path
from typing import Any, get_args

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document
from app.schemas import EvaluationCase, EvaluationOut, EvaluationScore, PassageHit, SearchMode
from app.services.knowledge import search

CASES: list[dict[str, Any]] = json.loads(Path(__file__).with_name("evaluation.json").read_text())


class NoSampleDocuments(Exception):
    """The evaluation questions are about the sample documents, which are not all here."""


def _rank(hits: list[PassageHit], document_id: int, answer: str) -> int | None:
    # The right document is not enough: the passage itself has to hold the answer.
    for place, hit in enumerate(hits, 1):
        if hit.document_id == document_id and answer.lower() in hit.text.lower():
            return place
    return None


def evaluate(db: Session, org_id: int, role: str) -> EvaluationOut:
    rows = db.execute(
        select(Document.filename, Document.id, Document.title).where(
            Document.org_id == org_id, Document.is_synthetic
        )
    ).all()
    ids = {filename: id_ for filename, id_, _ in rows}
    titles = {filename: title for filename, _, title in rows}
    if missing := {c["document"] for c in CASES if c["document"]} - set(ids):
        raise NoSampleDocuments(
            f"The evaluation needs the sample documents. Missing: {', '.join(sorted(missing))}."
        )

    scores: list[EvaluationScore] = []
    cases: list[EvaluationCase] = []
    answerable = [c for c in CASES if c["document"]]
    unanswerable = [c for c in CASES if not c["document"]]
    for mode in get_args(SearchMode):
        found = {c["question"]: search(db, org_id, role, c["question"], mode=mode) for c in CASES}
        ranks = [_rank(found[c["question"]], ids[c["document"]], c["answer"]) for c in answerable]
        scores.append(
            EvaluationScore(
                mode=mode,
                first=sum(r == 1 for r in ranks) / len(ranks),
                top_five=sum(r is not None for r in ranks) / len(ranks),
                mean_reciprocal_rank=sum(1 / r for r in ranks if r) / len(ranks),
                declined=sum(not found[c["question"]] for c in unanswerable) / len(unanswerable),
            )
        )
        if mode == "hybrid":
            for case, rank in zip(
                answerable + unanswerable, [*ranks, *[None] * len(unanswerable)], strict=True
            ):
                hits = found[case["question"]]
                cases.append(
                    EvaluationCase(
                        question=case["question"],
                        expected_document=titles.get(case["document"]),
                        rank=rank,
                        returned=hits[0].title if hits else None,
                        passed=rank is not None if case["document"] else not hits,
                    )
                )
    return EvaluationOut(
        answerable=len(answerable), unanswerable=len(unanswerable), scores=scores, cases=cases
    )
