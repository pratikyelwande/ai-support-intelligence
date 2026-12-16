"""Customer submissions and staff review. Serialize competing writes on the ticket row."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from . import schemas as s
from .analysis import process, support_id
from .auth import DB, Actor, Admin, Staff
from .models import (
    Department,
    Draft,
    Feedback,
    Message,
    Prediction,
    Review,
    Rule,
    Ticket,
    User,
)
from .responses import verify_draft
from .workflow import detail, in_review, mutable, save, ticket_for, visible

router = APIRouter(prefix="/tickets", tags=["Tickets"])
Key = Annotated[
    str | None, Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9._-]{1,80}$")
]


@router.post("", status_code=201)
def create(
    data: s.NewTicket,
    user: Actor,
    db: DB,
    request: Request,
    response: Response,
    key: Key = None,
) -> s.TicketView:
    if user.role != "customer":
        raise HTTPException(403, "customer_required")
    customer_id = user.id
    ticket = Ticket(
        customer_id=customer_id,
        request_key=key,
        department_id=support_id(db),
        **data.model_dump(),
    )
    db.add(ticket)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if not key:
            raise
        previous = db.scalar(
            select(Ticket).where(
                Ticket.customer_id == customer_id, Ticket.request_key == key
            )
        )
        if (
            not previous
            or previous.archived_at
            or (previous.subject, previous.description)
            != (data.subject, data.description)
        ):
            raise HTTPException(409, "idempotency_conflict") from None
        response.status_code = 200
        return detail(db, previous, user)
    ticket = process(db, ticket, request.app.state.analyzer)
    return detail(db, ticket, user)


@router.get("")
def queue(
    user: Actor,
    db: DB,
    status: s.Status | None = None,
    priority: s.Priority | None = None,
    intent: Annotated[str | None, Query(max_length=80)] = None,
    q: Annotated[str | None, Query(max_length=100, pattern=r"^[^\x00]+$")] = None,
    sort: Literal["newest", "oldest"] = "newest",
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[s.QueueItem | s.Summary]:
    query = visible(user)
    if user.role == "customer" and (priority or intent):
        raise HTTPException(403, "staff_filter")
    if status:
        query = query.where(Ticket.status == status)
    if priority:
        query = query.where(Ticket.priority == priority)
    if intent:
        query = (
            query.outerjoin(Review)
            .outerjoin(Prediction, Prediction.ticket_id == Ticket.id)
            .where(func.coalesce(Review.intent, Prediction.intent) == intent)
        )
    if q:
        query = query.where(Ticket.subject.icontains(q, autoescape=True))
    query = (
        query.order_by(Ticket.id.desc() if sort == "newest" else Ticket.id)
        .offset(offset)
        .limit(limit)
    )
    view = s.Summary if user.role == "customer" else s.QueueItem
    return [view.model_validate(row) for row in db.scalars(query)]


@router.get("/{ticket_id}")
def get_ticket(
    ticket_id: s.Identifier, user: Actor, db: DB
) -> s.StaffView | s.TicketView:
    return detail(db, ticket_for(db, user, ticket_id), user)


@router.patch("/{ticket_id}")
def update(
    ticket_id: s.Identifier, data: s.TicketPatch, user: Staff, db: DB
) -> s.StaffView:
    ticket = ticket_for(db, user, ticket_id, write=True)
    mutable(ticket)
    if not data.priority and data.department_id is None:
        raise HTTPException(422, "empty_update")
    if data.department_id is not None:
        if user.role != "admin":
            raise HTTPException(403, "admin_required")
        if not db.get(Department, data.department_id):
            raise HTTPException(404, "department_not_found")
        if data.department_id != ticket.department_id:
            ticket.department_id = data.department_id
            ticket.assigned_agent_id = None
            ticket.status = "escalated"
            ticket.reason = "manual_transfer"
    if data.priority:
        ticket.priority = data.priority
    save(db, ticket)
    return detail(db, ticket, user)


@router.delete("/{ticket_id}", status_code=204)
def archive(ticket_id: s.Identifier, user: Admin, db: DB) -> Response:
    ticket = ticket_for(db, user, ticket_id, write=True)
    if ticket.status != "resolved":
        raise HTTPException(409, "resolve_before_archiving")
    ticket.archived_at = datetime.now(UTC)
    save(db, ticket)
    return Response(status_code=204)


@router.post("/{ticket_id}/assign")
def assign(
    ticket_id: s.Identifier, data: s.Assignment, user: Staff, db: DB
) -> s.StaffView:
    ticket = ticket_for(db, user, ticket_id, write=True, require_owner=False)
    mutable(ticket)
    if user.role == "agent" and data.agent_id != user.id:
        raise HTTPException(403, "self_assignment_only")
    agent = db.get(User, data.agent_id, with_for_update=True)
    if (
        not agent
        or not agent.is_active
        or agent.role != "agent"
        or agent.department_id != ticket.department_id
    ):
        raise HTTPException(422, "invalid_assignee")
    ticket.assigned_agent_id = agent.id
    ticket.status = "in_review"
    save(db, ticket)
    return detail(db, ticket, user)


@router.post("/{ticket_id}/escalate")
def escalate(ticket_id: s.Identifier, user: Staff, db: DB) -> s.QueueItem:
    ticket = ticket_for(db, user, ticket_id, write=True)
    mutable(ticket)
    if ticket.status == "escalated":
        raise HTTPException(409, "already_escalated")
    ticket.status = "escalated"
    ticket.reason = "staff_escalation"
    ticket.priority = "high"
    ticket.assigned_agent_id = None
    save(db, ticket)
    return s.QueueItem.model_validate(ticket)


@router.post("/{ticket_id}/review", status_code=201)
def review(
    ticket_id: s.Identifier, data: s.Correction, user: Staff, db: DB
) -> s.ReviewView:
    ticket = ticket_for(db, user, ticket_id, write=True)
    in_review(ticket)
    if not db.get(Rule, data.intent):
        raise HTTPException(422, "unknown_intent")
    record = Review(ticket_id=ticket_id, reviewer_id=user.id, intent=data.intent)
    db.add(record)
    save(db, ticket)
    return s.ReviewView.model_validate(record)


@router.post("/{ticket_id}/messages", status_code=201)
def message(ticket_id: s.Identifier, data: s.Content, user: Actor, db: DB) -> s.Reply:
    if user.role != "customer":
        raise HTTPException(403, "draft_approval_required")
    ticket = ticket_for(db, user, ticket_id, write=True)
    mutable(ticket)
    record = Message(ticket_id=ticket_id, author_id=user.id, message=data.message)
    db.add(record)
    save(db, ticket)
    return s.Reply(
        id=record.id,
        message=record.message,
        created_at=record.created_at,
        sender="customer",
    )


@router.post("/{ticket_id}/drafts", status_code=201)
def draft(ticket_id: s.Identifier, data: s.Content, user: Staff, db: DB) -> s.DraftView:
    ticket = ticket_for(db, user, ticket_id, write=True)
    in_review(ticket)
    item = Draft(ticket_id=ticket_id, author_id=user.id, body=data.message)
    db.add(item)
    save(db, ticket)
    return s.DraftView.model_validate(item)


def decide(
    db: DB,
    user: Staff,
    ticket_id: int,
    draft_id: int,
    approved: bool,
    edit: s.Content | None = None,
) -> s.DraftView:
    ticket = ticket_for(db, user, ticket_id, write=True)
    in_review(ticket)
    item = db.scalar(
        select(Draft).where(Draft.ticket_id == ticket_id, Draft.id == draft_id)
    )
    if not item:
        raise HTTPException(404, "draft_not_found")
    if item.status != "pending":
        raise HTTPException(409, "already_reviewed")
    item.status = "approved" if approved else "rejected"
    item.reviewer_id = user.id
    item.reviewed_at = datetime.now(UTC)
    if approved:
        verify_draft(db, item)
        db.add(
            Message(
                ticket_id=ticket_id,
                author_id=user.id,
                draft_id=draft_id,
                message=edit.message if edit else item.body,
            )
        )
    save(db, ticket)
    return s.DraftView.model_validate(item)


@router.post("/{ticket_id}/drafts/{draft_id}/approve")
def approve(
    ticket_id: s.Identifier,
    draft_id: s.Identifier,
    user: Staff,
    db: DB,
    edit: s.Content | None = None,
) -> s.DraftView:
    return decide(db, user, ticket_id, draft_id, True, edit)


@router.post("/{ticket_id}/drafts/{draft_id}/reject")
def reject(
    ticket_id: s.Identifier, draft_id: s.Identifier, user: Staff, db: DB
) -> s.DraftView:
    return decide(db, user, ticket_id, draft_id, False)


@router.post("/{ticket_id}/resolve")
def resolve(ticket_id: s.Identifier, user: Staff, db: DB) -> s.QueueItem:
    ticket = ticket_for(db, user, ticket_id, write=True)
    in_review(ticket)
    last = db.scalar(
        select(Message)
        .where(Message.ticket_id == ticket_id)
        .order_by(Message.id.desc())
        .limit(1)
    )
    pending = db.scalar(
        select(Draft.id)
        .where(Draft.ticket_id == ticket_id, Draft.status == "pending")
        .limit(1)
    )
    reviewed = db.scalar(select(Review.id).where(Review.ticket_id == ticket_id))
    if not last or not last.draft_id or pending or not reviewed:
        raise HTTPException(409, "review_and_reply_required")
    ticket.status = "resolved"
    ticket.resolved_at = datetime.now(UTC)
    save(db, ticket)
    return s.QueueItem.model_validate(ticket)


@router.post("/{ticket_id}/feedback", status_code=201)
def feedback(ticket_id: s.Identifier, data: s.Rating, user: Actor, db: DB) -> s.Rating:
    if user.role != "customer":
        raise HTTPException(403, "customer_required")
    ticket = ticket_for(db, user, ticket_id, write=True)
    if ticket.status != "resolved":
        raise HTTPException(409, "unresolved")
    db.add(Feedback(ticket_id=ticket_id, user_id=user.id, **data.model_dump()))
    db.commit()
    return data
