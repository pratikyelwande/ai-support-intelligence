"""Relational model. Messages and machine predictions are append-only."""

from datetime import datetime
from typing import Annotated, ClassVar

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {datetime: DateTime(timezone=True)}


Id = Annotated[int, mapped_column(primary_key=True)]
Created = Annotated[datetime, mapped_column(server_default=func.now())]
Updated = Annotated[
    datetime, mapped_column(server_default=func.now(), onupdate=func.now())
]


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[Id]
    name: Mapped[str] = mapped_column(String(80), unique=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('customer','agent','admin')"),
        CheckConstraint("(role = 'agent') = (department_id IS NOT NULL)"),
    )
    id: Mapped[Id]
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(default="customer")
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id"), index=True
    )
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[Created]
    updated_at: Mapped[Updated]


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"
    id: Mapped[Id]
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expiry: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class Rule(Base):
    __tablename__ = "routing_rules"
    intent: Mapped[str] = mapped_column(String(80), primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    enabled: Mapped[bool] = mapped_column(default=True)


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint("status IN ('open','in_review','escalated','resolved')"),
        CheckConstraint("(status = 'resolved') = (resolved_at IS NOT NULL)"),
        CheckConstraint("archived_at IS NULL OR status = 'resolved'"),
        CheckConstraint("priority IN ('normal','high')"),
        CheckConstraint("analysis IN ('pending','complete','failed')"),
        UniqueConstraint("customer_id", "request_key"),
        Index("ix_customer_time", "customer_id", "created_at"),
        Index("ix_queue", "department_id", "status", "created_at"),
    )
    id: Mapped[Id]
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    request_key: Mapped[str | None] = mapped_column(String(80))
    assigned_agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    subject: Mapped[str] = mapped_column(String(200))
    description: Mapped[str]
    status: Mapped[str] = mapped_column(default="open")
    analysis: Mapped[str] = mapped_column(default="pending")
    priority: Mapped[str] = mapped_column(default="normal")
    reason: Mapped[str | None]
    created_at: Mapped[Created]
    updated_at: Mapped[Updated]
    resolved_at: Mapped[datetime | None]
    archived_at: Mapped[datetime | None]


class Prediction(Base):
    __tablename__ = "ai_predictions"
    id: Mapped[Id]
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), unique=True)
    model_version: Mapped[str]
    intent: Mapped[str] = mapped_column(ForeignKey("routing_rules.intent"), index=True)
    confidence: Mapped[float]
    latency_ms: Mapped[float]
    created_at: Mapped[Created]
    __table_args__ = (
        CheckConstraint("confidence BETWEEN 0 AND 1 AND latency_ms >= 0"),
    )


class Review(Base):
    __tablename__ = "ticket_reviews"
    id: Mapped[Id]
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), unique=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    intent: Mapped[str] = mapped_column(ForeignKey("routing_rules.intent"))
    created_at: Mapped[Created]


class Draft(Base):
    __tablename__ = "reply_drafts"
    __table_args__ = (
        CheckConstraint("status IN ('pending','approved','rejected')"),
        CheckConstraint("(status = 'pending') = (reviewer_id IS NULL)"),
    )
    id: Mapped[Id]
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str]
    evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(default="pending")
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
    created_at: Mapped[Created]


class Message(Base):
    __tablename__ = "ticket_messages"
    id: Mapped[Id]
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    draft_id: Mapped[int | None] = mapped_column(
        ForeignKey("reply_drafts.id"), unique=True
    )
    message: Mapped[str]
    created_at: Mapped[Created]


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5"),)
    id: Mapped[Id]
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    rating: Mapped[int]
    comments: Mapped[str | None]
    created_at: Mapped[Created]


class KnowledgeState(Base):
    """Serialize corpus mutations. Only publish a rebuild for the revision it read."""

    __tablename__ = "knowledge_state"
    __table_args__ = (CheckConstraint("id = 1"),)
    id: Mapped[Id]
    revision: Mapped[int]
    indexed_revision: Mapped[int | None]
    index_id: Mapped[str | None]
    encoder: Mapped[str | None]


class Document(Base):
    __tablename__ = "knowledge_documents"
    id: Mapped[Id]
    version: Mapped[int] = mapped_column(default=1)
    active: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[Updated]


class Policy(Base):
    __tablename__ = "knowledge_versions"
    document_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_documents.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(60))
    content: Mapped[str]
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[Created]


class Chunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "version"],
            ["knowledge_versions.document_id", "knowledge_versions.version"],
        ),
    )
    document_id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str]
    vector: Mapped[bytes]
