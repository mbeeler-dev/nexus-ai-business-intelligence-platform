import time
from collections.abc import Sequence
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import func, select

from app.ai.assistant import answer_deterministic, answer_live, as_text
from app.ai.providers import Provider, get_provider
from app.api.deps import DB, Viewer
from app.models import Conversation, Message
from app.schemas import (
    AssistantAnswer,
    AssistantIn,
    AssistantStatus,
    ConversationOut,
    MessageOut,
)
from app.security import throttle

router = APIRouter(prefix="/assistant", tags=["assistant"])
HISTORY = 6


def _provider_for(user: Viewer) -> Provider | None:
    # Demo visitors are anonymous, so they can't spend the owner's model budget.
    return get_provider() if user.password_hash else None


def _owner_key(request: Request, user: Viewer) -> str:
    return f"user:{user.id}" if user.password_hash else f"session:{request.state.session_id}"


def _conversation(db: DB, user: Viewer, owner_key: str, conversation_id: int) -> Conversation:
    found = db.scalar(
        select(Conversation).where(
            Conversation.org_id == user.org_id,
            Conversation.owner_key == owner_key,
            Conversation.id == conversation_id,
        )
    )
    if found is None:
        raise HTTPException(404, "Conversation not found.")
    return found


@router.get("/status")
def status(user: Viewer) -> AssistantStatus:
    """Which mode answers this user. "live" means configured, not that a call has succeeded."""
    provider = _provider_for(user)
    if provider:
        return AssistantStatus(
            mode="live",
            provider=provider.name,
            model=provider.model,
            note="Answers are written by an AI model from tool results.",
        )
    reason = (
        "The demo account doesn't use AI models."
        if get_provider()
        else "No AI model is configured."
    )
    return AssistantStatus(
        mode="deterministic",
        provider=None,
        model=None,
        note=f"{reason} Answers are metric lookups and quoted document passages.",
    )


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(request: Request, user: Viewer, db: DB) -> Sequence[Conversation]:
    return db.scalars(
        select(Conversation)
        .where(
            Conversation.org_id == user.org_id,
            Conversation.owner_key == _owner_key(request, user),
        )
        .order_by(Conversation.updated_at.desc())
        .limit(50)
    ).all()


@router.get("/conversations/{conversation_id}", response_model=list[MessageOut])
def read_conversation(
    conversation_id: int, request: Request, user: Viewer, db: DB
) -> Sequence[Message]:
    found = _conversation(db, user, _owner_key(request, user), conversation_id)
    return db.scalars(
        select(Message)
        .where(Message.org_id == user.org_id, Message.conversation_id == found.id)
        .order_by(Message.id)
    ).all()


@router.delete("/conversations/{conversation_id}", status_code=204, response_class=Response)
def delete_conversation(conversation_id: int, request: Request, user: Viewer, db: DB) -> None:
    db.delete(_conversation(db, user, _owner_key(request, user), conversation_id))
    db.commit()


@router.post("/messages", status_code=201, response_model=MessageOut)
def ask(body: AssistantIn, request: Request, user: Viewer, db: DB) -> Message:
    owner_key = _owner_key(request, user)
    throttle(f"ask:{owner_key}", "That's a lot of questions. Try again in a minute.", limit=30)
    conversation = None
    history: list[tuple[str, str]] = []
    if body.conversation_id is not None:
        conversation = _conversation(db, user, owner_key, body.conversation_id)
        earlier = db.scalars(
            select(Message)
            .where(Message.org_id == user.org_id, Message.conversation_id == conversation.id)
            .order_by(Message.id.desc())
            .limit(HISTORY)
        ).all()
        history = [
            (m.question, as_text(AssistantAnswer.model_validate(m.answer)))
            for m in reversed(earlier)
        ]

    provider = _provider_for(user)
    started = time.perf_counter()
    if provider:
        reply = answer_live(db, user, body.question, history, provider)
    else:
        reply = answer_deterministic(db, user, body.question)
    latency = round((time.perf_counter() - started) * 1000)

    if conversation is None:
        conversation = Conversation(
            org_id=user.org_id, owner_key=owner_key, title=body.question[:120]
        )
        db.add(conversation)
        db.flush()
    conversation.updated_at = func.now()
    usage = reply.usage
    message = Message(
        org_id=user.org_id,
        conversation_id=conversation.id,
        question=body.question,
        answer=reply.answer.model_dump(mode="json"),
        mode="live" if provider else "deterministic",
        model=provider.model if provider else None,
        input_tokens=usage.input_tokens if usage else None,
        output_tokens=usage.output_tokens if usage else None,
        cost_usd=Decimal(str(usage.cost_usd)) if usage and usage.cost_usd is not None else None,
        latency_ms=latency,
    )
    db.add(message)
    db.commit()
    return message
