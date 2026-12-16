"""Shared access predicates, transition guards and explicit role-specific views."""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from . import schemas as s
from .models import Draft, Feedback, Message, Prediction, Review, Ticket, User


def visible(user: User) -> Select[tuple[Ticket]]:
    query = select(Ticket).where(Ticket.archived_at.is_(None))
    if user.role == "customer":
        return query.where(Ticket.customer_id == user.id)
    if user.role == "agent":
        return query.where(
            Ticket.analysis != "pending",
            Ticket.department_id == user.department_id,
            or_(
                Ticket.assigned_agent_id.is_(None), Ticket.assigned_agent_id == user.id
            ),
        )
    if user.role != "admin":
        raise HTTPException(403, "forbidden")
    return query


def ticket_for(
    db: Session,
    user: User,
    ticket_id: int,
    *,
    write: bool = False,
    require_owner: bool = True,
) -> Ticket:
    query = visible(user).where(Ticket.id == ticket_id)
    if write:
        query = query.with_for_update()
    ticket = db.scalar(query)
    if not ticket:
        raise HTTPException(404, "ticket_not_found")
    if (
        write
        and require_owner
        and user.role == "agent"
        and ticket.assigned_agent_id != user.id
    ):
        raise HTTPException(403, "assignment_required")
    return ticket


def mutable(ticket: Ticket) -> None:
    if ticket.status == "resolved" or ticket.analysis == "pending":
        raise HTTPException(409, "ticket_locked")


def in_review(ticket: Ticket) -> None:
    mutable(ticket)
    if ticket.status != "in_review" or ticket.assigned_agent_id is None:
        raise HTTPException(409, "review_requires_assignment")


def save(db: Session, ticket: Ticket) -> None:
    ticket.updated_at = datetime.now(UTC)
    db.commit()


def detail(db: Session, ticket: Ticket, user: User) -> s.TicketView:
    messages = db.scalars(
        select(Message).where(Message.ticket_id == ticket.id).order_by(Message.id)
    )
    feedback = db.scalar(select(Feedback).where(Feedback.ticket_id == ticket.id))
    public = s.TicketView(
        **s.Summary.model_validate(ticket).model_dump(),
        description=ticket.description,
        messages=[
            s.Reply(
                id=m.id,
                created_at=m.created_at,
                message=m.message,
                sender="customer" if m.draft_id is None else "staff",
            )
            for m in messages
        ],
        feedback=s.Rating.model_validate(feedback, from_attributes=True)
        if feedback
        else None,
    )
    if user.role == "customer":
        return public
    return s.StaffView(
        **s.QueueItem.model_validate(ticket).model_dump(),
        description=ticket.description,
        messages=public.messages,
        feedback=public.feedback,
        prediction=db.scalar(
            select(Prediction).where(Prediction.ticket_id == ticket.id)
        ),
        review=db.scalar(select(Review).where(Review.ticket_id == ticket.id)),
        drafts=list(
            db.scalars(
                select(Draft).where(Draft.ticket_id == ticket.id).order_by(Draft.id)
            )
        ),
    )
