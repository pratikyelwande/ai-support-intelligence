"""Staff tools, administrative provisioning and scoped aggregate reporting."""

import json
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func, select, update

from ml.inference.intent import ROOT, VERSION
from ml.reports import REPORTS

from . import schemas as s
from .analysis import SELECTION, SPEC, Analyzer, process
from .auth import DB, Admin, Staff, create_user
from .models import Department, Prediction, RefreshSession, Review, Rule, Ticket, User
from .workflow import ticket_for, visible

router = APIRouter(tags=["Staff"])
REPORT = json.loads((ROOT / REPORTS / "holdout.v1.json").read_text())


@router.post("/ai/predict")
def predict(data: s.Content, request: Request, user: Staff) -> s.PredictionResponse:
    analyzer: Analyzer = request.app.state.analyzer
    prediction, reason = analyzer.analyze(data.message)
    return s.PredictionResponse(**prediction.model_dump(), escalation_reason=reason)


@router.post("/tickets/{ticket_id}/retry")
def retry(
    ticket_id: s.Identifier, user: Admin, db: DB, request: Request
) -> s.QueueItem:
    ticket = ticket_for(db, user, ticket_id, write=True)
    updated = ticket.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    stale = updated < datetime.now(UTC) - timedelta(minutes=2)
    if ticket.assigned_agent_id or not (
        ticket.analysis == "failed"
        and ticket.status == "escalated"
        and ticket.reason == "inference_unavailable"
        or ticket.analysis == "pending"
        and stale
    ):
        raise HTTPException(409, "retry_unavailable")
    ticket.analysis = "pending"
    ticket.status = "open"
    ticket.reason = None
    ticket.updated_at = datetime.now(UTC)
    db.commit()
    return s.QueueItem.model_validate(process(db, ticket, request.app.state.analyzer))


@router.get("/admin/users", response_model=list[s.Profile])
def users(
    user: Admin,
    db: DB,
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[User]:
    return list(db.scalars(select(User).order_by(User.id).offset(offset).limit(limit)))


@router.post("/admin/agents", status_code=201, response_model=s.Profile)
def add_agent(data: s.AgentRegistration, user: Admin, db: DB) -> User:
    if not db.get(Department, data.department_id):
        raise HTTPException(404, "department_not_found")
    return create_user(db, data, "agent", data.department_id)


@router.patch("/admin/users/{user_id}", response_model=s.Profile)
def activate(user_id: s.Identifier, data: s.Active, user: Admin, db: DB) -> User:
    target = db.get(User, user_id, with_for_update=True)
    if not target:
        raise HTTPException(404, "user_not_found")
    if target.role == "admin":
        raise HTTPException(403, "admin_protected")
    if not data.is_active:
        if target.role == "agent" and db.scalar(
            select(Ticket.id)
            .where(Ticket.assigned_agent_id == user_id, Ticket.status != "resolved")
            .limit(1)
        ):
            raise HTTPException(409, "reassign_open_tickets")
        db.execute(
            update(RefreshSession)
            .where(
                RefreshSession.user_id == user_id, RefreshSession.revoked_at.is_(None)
            )
            .values(revoked_at=datetime.now(UTC))
        )
    target.is_active = data.is_active
    db.commit()
    return target


@router.get("/admin/departments")
def departments(user: Staff, db: DB) -> list[dict]:
    return [
        {"id": d.id, "name": d.name}
        for d in db.scalars(select(Department).order_by(Department.id))
    ]


@router.post("/admin/departments", status_code=201)
def new_department(data: s.DepartmentName, user: Admin, db: DB) -> dict:
    item = Department(name=data.name)
    db.add(item)
    db.commit()
    return {"id": item.id, "name": item.name}


@router.get("/admin/routing")
def rules(user: Staff, db: DB) -> list[dict]:
    return [
        {"intent": r.intent, "department_id": r.department_id, "enabled": r.enabled}
        for r in db.scalars(select(Rule).order_by(Rule.intent))
    ]


@router.put("/admin/routing/{intent}")
def route(intent: str, data: s.Routing, user: Admin, db: DB) -> s.Routing:
    rule = db.get(Rule, intent)
    if not rule or not db.get(Department, data.department_id):
        raise HTTPException(404, "rule_or_department_not_found")
    rule.department_id = data.department_id
    rule.enabled = data.enabled
    db.commit()
    return data


@router.get("/analytics/overview")
def overview(user: Staff, db: DB) -> dict:
    scoped = visible(user).subquery()
    counts = dict(
        db.execute(
            select(scoped.c.status, func.count()).group_by(scoped.c.status)
        ).all()
    )
    return {"total": sum(counts.values()), "by_status": counts}


@router.get("/analytics/tickets")
def ticket_totals(user: Staff, db: DB) -> list[s.Breakdown]:
    """Use the same ticket scope as the queue, including unclassified failures."""
    scoped = visible(user).subquery()
    intent = func.coalesce(Review.intent, Prediction.intent)
    statement = (
        select(intent, scoped.c.priority, func.count())
        .select_from(scoped)
        .outerjoin(Review, Review.ticket_id == scoped.c.id)
        .outerjoin(Prediction, Prediction.ticket_id == scoped.c.id)
        .group_by(intent, scoped.c.priority)
        .order_by(intent, scoped.c.priority)
    )
    return [
        s.Breakdown(intent=label, priority=priority, count=count)
        for label, priority, count in db.execute(statement)
    ]


@router.get("/models")
def models(user: Admin) -> dict:
    return {
        "version": VERSION,
        "threshold": SPEC["threshold"],
        "selected": SELECTION["selected"],
        "candidates": list(REPORT["models"]),
    }


@router.get("/models/{model_id}/metrics")
def metrics(model_id: str, user: Admin) -> dict:
    if model_id not in REPORT["models"]:
        raise HTTPException(404, "unknown_model")
    return {
        "dataset": "bitext-v1",
        "holdout": REPORT["models"][model_id],
        "validation": SELECTION["models"][model_id],
    }


@router.get("/evaluation/results")
def results(user: Admin) -> dict:
    return REPORT
