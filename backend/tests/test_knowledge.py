import pytest

from app.db import SessionLocal
from app.models import AuditLog
from tests.conftest import sign_in

DOCUMENTS = "/api/v1/knowledge/documents"
SEARCH = "/api/v1/knowledge/search"


def upload(client, text: str, name: str = "note.txt", **form):
    return client.post(DOCUMENTS, files={"file": (name, text.encode())}, data=form)


def titles(client, question: str) -> set[str]:
    hits = client.post(SEARCH, json={"question": question}).json()["hits"]
    return {hit["title"] for hit in hits}


@pytest.fixture
def cleanup(owner, rival):
    """Deletes what a test uploads."""
    before = {c: {d["id"] for d in c.get(DOCUMENTS).json()} for c in (owner, rival)}
    yield
    for client, ids in before.items():
        for document in client.get(DOCUMENTS).json():
            if document["id"] not in ids:
                assert client.delete(f"{DOCUMENTS}/{document['id']}").status_code == 204


def test_upload_search_read_and_delete(owner):
    text = "The Zephyr intercooler needs 14 psi of boost before it helps."
    created = upload(owner, text, "tuning notes.txt")
    assert created.status_code == 201, created.text
    document = created.json()
    assert document["title"] == "tuning notes"
    assert document["passages"] == 1
    hit = owner.post(SEARCH, json={"question": "How much boost does the Zephyr need?"}).json()[
        "hits"
    ][0]
    assert (hit["title"], hit["location"], hit["text"]) == ("tuning notes", "Text", text)
    assert hit["meaning_place"] == 1 and hit["word_place"] == 1
    content = owner.get(f"{DOCUMENTS}/{document['id']}").json()["content"]
    assert [p["text"] for p in content] == [text]

    assert owner.delete(f"{DOCUMENTS}/{document['id']}").status_code == 204
    assert owner.get(f"{DOCUMENTS}/{document['id']}").status_code == 404
    assert "tuning notes" not in titles(owner, "How much boost does the Zephyr need?")
    with SessionLocal() as db:
        actions = [a for (a,) in db.query(AuditLog.action).order_by(AuditLog.id.desc()).limit(2)]
    assert actions == ["document.delete", "document.upload"]


def test_duplicates_are_found_by_content_not_name(owner, cleanup):
    assert upload(owner, "Brake fluid boils at 205 degrees.", "a.txt", title="Fluid").is_success
    again = upload(owner, "Brake  fluid boils\nat 205 DEGREES.", "copy.txt")
    assert again.status_code == 409
    assert 'as "Fluid"' in again.json()["detail"]


def test_access_level_hides_a_document_everywhere(owner, demo):
    question = "Are we closing the car audio category?"
    memo = next(d for d in owner.get(DOCUMENTS).json() if "memo" in d["title"])
    assert memo["title"] in titles(owner, question)
    assert memo["title"] not in titles(demo, question)
    assert memo["id"] not in {d["id"] for d in demo.get(DOCUMENTS).json()}
    assert demo.get(f"{DOCUMENTS}/{memo['id']}").status_code == 404
    answer = demo.post("/api/v1/assistant/messages", json={"question": question})
    assert "June 2027" not in answer.text


def test_organizations_never_see_each_others_documents(owner, rival, cleanup):
    secret = upload(rival, "Rival plans to launch the Falcon rotor in May.").json()
    assert titles(rival, "When does the Falcon rotor launch?") == {"note"}
    assert "note" not in titles(owner, "When does the Falcon rotor launch?")
    assert owner.get(f"{DOCUMENTS}/{secret['id']}").status_code == 404
    assert owner.delete(f"{DOCUMENTS}/{secret['id']}").status_code == 404
    # The same file in another organization is not a duplicate, and nothing hints that it exists.
    assert upload(owner, "Rival plans to launch the Falcon rotor in May.").status_code == 201


def test_roles(demo, cleanup):
    analyst = sign_in("analyst@rival.example", "rival-password")
    assert upload(demo, "Demo visitors can't upload.").status_code == 403
    too_high = upload(analyst, "Analysts can't hide files from themselves.", min_role="admin")
    assert too_high.status_code == 422
    mine = upload(analyst, "Analysts can add documents for everyone.")
    assert mine.status_code == 201
    assert analyst.delete(f"{DOCUMENTS}/{mine.json()['id']}").status_code == 403


def test_a_hidden_duplicate_does_not_reveal_its_title(rival, cleanup):
    upload(rival, "Board minutes: sell the warehouse.", title="Secret minutes", min_role="owner")
    analyst = sign_in("analyst@rival.example", "rival-password")
    again = upload(analyst, "Board minutes: sell the warehouse.")
    assert again.status_code == 409
    assert "Secret" not in again.text


def test_oversized_bodies_are_refused_before_sign_in(client):
    big = client.post(DOCUMENTS, content=b"x", headers={"content-length": "99000000"})
    assert big.status_code == 413
    endless = client.post(DOCUMENTS, content=iter([b"x"]))
    assert endless.status_code == 413


def test_search_treats_query_syntax_as_words(owner):
    for question in ("' & | ! <-> :*", "%%", "the of and", "brakes'; drop table chunks; --"):
        assert owner.post(SEARCH, json={"question": question}).status_code == 200


def test_retrieval_quality_does_not_regress(demo):
    result = demo.get("/api/v1/knowledge/evaluation").json()
    hybrid = next(s for s in result["scores"] if s["mode"] == "hybrid")
    assert hybrid["top_five"] >= 0.95
    assert hybrid["mean_reciprocal_rank"] >= 0.85
    assert hybrid["declined"] >= 0.85
    failed = [c for c in result["cases"] if not c["passed"]]
    assert len(result["cases"]) == result["answerable"] + result["unanswerable"]
    assert len(failed) == round(
        (1 - hybrid["top_five"]) * result["answerable"]
        + (1 - hybrid["declined"]) * result["unanswerable"]
    )
