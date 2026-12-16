"""Admin-only policy history and transactionally published index snapshots."""

import json
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

import numpy as np
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from rag.model_files import ROOT
from rag.search import EMBEDDING, THRESHOLD, Index, Passage, Pipeline, chunk, clean

from . import schemas as s
from .auth import DB, Admin, Staff
from .models import Chunk, Document, KnowledgeState, Policy, RefreshSession, User

router = APIRouter(prefix="/knowledge", tags=["Knowledge"])
CAP = 128
CHUNK_CAP = 512


class Content(s.Input):
    title: s.Text = Field(max_length=120)
    category: s.Text = Field(max_length=60)
    content: str = Field(min_length=1, max_length=10000, pattern=r"^[^\x00]+$")


class Update(Content):
    version: s.Identifier


def state(db: Session, *, write: bool = False) -> KnowledgeState:
    row = db.get(
        KnowledgeState, 1, with_for_update={"read": not write}, populate_existing=True
    )
    if not row:
        raise HTTPException(503, "migration_required")
    return row


def active_session(db: Session, request: Request, user: User) -> None:
    # Recheck after releasing the request's original transaction for CPU work.
    valid = db.scalar(
        select(RefreshSession.id)
        .join(User)
        .where(
            User.id == user.id,
            User.is_active.is_(True),
            RefreshSession.id == request.state.session_id,
            RefreshSession.revoked_at.is_(None),
            RefreshSession.expiry > datetime.now(UTC),
        )
    )
    if not valid:
        raise HTTPException(401, "invalid_credentials")


def current():
    return (
        select(Document, Policy)
        .join(
            Policy,
            (Document.id == Policy.document_id) & (Document.version == Policy.version),
        )
        .order_by(Document.id)
    )


def fresh(meta: KnowledgeState) -> bool:
    return bool(
        meta.index_id
        and meta.indexed_revision == meta.revision
        and meta.encoder == EMBEDDING
    )


def summary(db: Session, request: Request, meta: KnowledgeState) -> dict:
    runtime = request.app.state.rag
    return {
        "revision": meta.revision,
        "index_id": meta.index_id,
        "indexed_revision": meta.indexed_revision,
        "fresh": fresh(meta),
        "runtime": runtime.state,
        "model": runtime.pipeline.select.name if runtime.pipeline else None,
        "threshold": THRESHOLD,
        "chunks": db.scalar(select(func.count()).select_from(Chunk)),
        "active": db.scalar(
            select(func.count()).select_from(Document).where(Document.active)
        ),
    }


@router.get("/status")
def status(user: Staff, db: DB, request: Request) -> dict:
    return summary(db, request, state(db))


def view(doc: Document, policy: Policy) -> dict:
    return {
        "id": doc.id,
        "version": policy.version,
        "title": policy.title,
        "category": policy.category,
        "active": doc.active,
        "updated_at": doc.updated_at,
    }


@router.get("")
def documents(user: Admin, db: DB) -> list[dict]:
    return [view(doc, policy) for doc, policy in db.execute(current())]


def append(
    db: Session,
    user: User,
    meta: KnowledgeState,
    data: Content,
    doc: Document | None = None,
) -> dict:
    try:
        title = clean(data.title)
        category = clean(data.category)
        chunk(0, 1, title, data.content)
        if len(title) > 120 or not 0 < len(category) <= 60:
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "invalid_policy") from None
    if doc is None:
        if (
            db.scalar(select(func.count()).select_from(Document).where(Document.active))
            >= CAP
        ):
            raise HTTPException(409, "knowledge_limit")
        doc = Document()
        db.add(doc)
        db.flush()
    else:
        doc.version += 1
    record = Policy(
        document_id=doc.id,
        version=doc.version,
        category=category,
        title=title,
        content=data.content.strip(),
        author_id=user.id,
    )
    db.add(record)
    meta.revision += 1
    db.flush()
    return view(doc, record)


@router.post("", status_code=201)
def create(data: Content, user: Admin, db: DB) -> dict:
    result = append(db, user, state(db, write=True), data)
    db.commit()
    return result


@router.post("/examples", status_code=201)
def examples(user: Admin, db: DB) -> list[dict]:
    meta = state(db, write=True)
    if meta.revision:
        raise HTTPException(409, "knowledge_not_empty")
    rows = [
        append(db, user, meta, Content(**item))
        for item in json.loads((ROOT / "policies.json").read_text())
    ]
    db.commit()
    return rows


@router.post("/reindex")
def reindex(user: Admin, db: DB, request: Request) -> dict:
    revision = state(db).revision
    rows = []
    for doc, policy in db.execute(current().where(Document.active)):
        rows.extend(chunk(doc.id, doc.version, policy.title, policy.content))
        if len(rows) > CHUNK_CAP:
            raise HTTPException(409, "knowledge_limit")
    db.commit()
    vectors = (
        request.app.state.rag.run(lambda pipeline: pipeline.build(rows)) if rows else []
    )
    meta = state(db, write=True)
    active_session(db, request, user)
    if meta.revision != revision:
        raise HTTPException(409, "knowledge_changed")
    db.execute(delete(Chunk))
    db.add_all(
        Chunk(
            document_id=p.document_id,
            version=p.version,
            ordinal=p.ordinal,
            text=p.text,
            vector=v.astype("<f4").tobytes(),
        )
        for p, v in zip(rows, vectors, strict=True)
    )
    meta.index_id = uuid4().hex
    meta.indexed_revision = revision
    meta.encoder = EMBEDDING
    db.flush()
    result = summary(db, request, meta)
    db.commit()
    return result


@router.get("/{document_id}")
def read(
    document_id: s.Identifier, user: Admin, db: DB, version: s.Identifier | None = None
) -> dict:
    doc = db.get(Document, document_id)
    policy = db.get(Policy, (document_id, version or doc.version)) if doc else None
    if not doc or not policy:
        raise HTTPException(404, "policy_not_found")
    return {
        **view(doc, policy),
        "content": policy.content,
        "author_id": policy.author_id,
        "created_at": policy.created_at,
        "chunks": [
            {"source": p.source, "text": p.text}
            for p in chunk(document_id, policy.version, policy.title, policy.content)
        ],
    }


def editable(db: Session, document_id: int, version: int) -> Document:
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "policy_not_found")
    if not doc.active or version != doc.version:
        raise HTTPException(409, "knowledge_changed")
    return doc


@router.patch("/{document_id}")
def update(document_id: s.Identifier, data: Update, user: Admin, db: DB) -> dict:
    meta = state(db, write=True)
    result = append(db, user, meta, data, editable(db, document_id, data.version))
    db.commit()
    return result


@router.delete("/{document_id}", status_code=204)
def deactivate(
    document_id: s.Identifier, version: Annotated[int, Query(gt=0)], user: Admin, db: DB
) -> None:
    meta = state(db, write=True)
    editable(db, document_id, version).active = False
    meta.revision += 1
    db.commit()


def ask(request: Request, db: Session, user: User, question: str) -> dict:
    meta = state(db)
    if not fresh(meta) or not meta.index_id:
        raise HTTPException(409, "reindex_required")
    key = meta.index_id
    runtime = request.app.state.rag
    cached = runtime.pipeline.cached if runtime.pipeline else None
    index = cached[1] if cached and cached[0] == key else None
    rows = []
    if index is None:
        rows = list(
            db.execute(
                select(Chunk, Policy.title)
                .join(Policy)
                .join(Document, Document.id == Chunk.document_id)
                .where(Document.active, Document.version == Chunk.version)
                .order_by(Chunk.document_id, Chunk.ordinal)
            )
        )
        if not rows:
            raise HTTPException(409, "knowledge_empty")
    db.commit()

    def search(pipeline: Pipeline) -> dict:
        snapshot = index
        if snapshot is None:
            passages = [
                Passage(c.document_id, c.version, c.ordinal, title, c.text)
                for c, title in rows
            ]
            snapshot = Index(
                passages,
                np.stack([np.frombuffer(c.vector, dtype="<f4") for c, _ in rows]),
            )
            pipeline.cached = (key, snapshot)
        return pipeline.answer(snapshot, question)

    answer = runtime.run(search)
    active_session(db, request, user)
    current_meta = state(db)
    if not fresh(current_meta) or current_meta.index_id != key:
        raise HTTPException(409, "knowledge_changed")
    return {**answer, "index_id": key}
