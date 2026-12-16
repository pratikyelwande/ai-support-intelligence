"""Staff-only previews and cited drafts in the existing approval workflow."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import schemas as s
from .auth import DB, Staff
from .knowledge import ask
from .models import Document, Draft, Message
from .workflow import in_review, save, ticket_for

router = APIRouter(prefix="/ai", tags=["Policy drafts"])


class Question(s.Input):
    question: s.Text = Field(max_length=600)


class Respond(s.Input):
    ticket_id: s.Identifier


@router.post("/playground")
def preview(request: Request, data: Question, user: Staff, db: DB) -> dict:
    return ask(request, db, user, data.question)


def latest(db: Session, ticket_id: int) -> Message | None:
    return db.scalar(
        select(Message)
        .where(Message.ticket_id == ticket_id)
        .order_by(Message.id.desc())
        .limit(1)
    )


def verify_draft(db: Session, item: Draft) -> None:
    if not item.evidence:
        return
    citation = item.evidence["citation"]
    doc = db.get(
        Document,
        citation["document_id"],
        with_for_update={"read": True},
        populate_existing=True,
    )
    last = latest(db, item.ticket_id)
    if (
        not doc
        or not doc.active
        or doc.version != citation["version"]
        or (last.id if last else None) != item.evidence["last_message_id"]
    ):
        raise HTTPException(409, "draft_outdated")


@router.post("/respond")
def respond(request: Request, data: Respond, user: Staff, db: DB) -> dict:
    ticket = ticket_for(db, user, data.ticket_id)
    in_review(ticket)
    last = latest(db, ticket.id)
    if last and last.draft_id is not None:
        raise HTTPException(409, "already_answered")
    last_id = last.id if last else None
    result = ask(request, db, user, last.message if last else ticket.description)
    # The query releases the first transaction before model work. Check access and
    # conversation again while holding the ticket row through the draft insert.
    db.expire(ticket)
    ticket = ticket_for(db, user, data.ticket_id, write=True)
    in_review(ticket)
    now = latest(db, ticket.id)
    if (now.id if now else None) != last_id:
        raise HTTPException(409, "draft_outdated")
    if not result["citation"]:
        return {**result, "draft_id": None}
    pending = db.scalars(
        select(Draft).where(Draft.ticket_id == ticket.id, Draft.status == "pending")
    )
    if any(item.evidence for item in pending):
        raise HTTPException(409, "draft_pending")
    citation = next(h for h in result["hits"] if h["source"] == result["citation"])
    draft = Draft(
        ticket_id=ticket.id,
        author_id=user.id,
        body=result["draft"],
        evidence={
            "citation": citation,
            "model": result["model"],
            "index_id": result["index_id"],
            "last_message_id": last_id,
            "latency_ms": result["latency_ms"],
        },
    )
    db.add(draft)
    save(db, ticket)
    return {**result, "draft_id": draft.id}
