"""Request contracts and allowlisted public views."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
)

Text = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=4000, pattern=r"^[^\x00]+$"
    ),
]
Identifier = Annotated[int, Field(gt=0, le=2147483647)]
Status = Literal["open", "in_review", "escalated", "resolved"]
Priority = Literal["normal", "high"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Input):
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)


class Registration(Credentials):
    name: Text = Field(max_length=100)


class AgentRegistration(Registration):
    department_id: Identifier


class Refresh(Input):
    refresh_token: SecretStr = Field(min_length=32, max_length=128)


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900


class View(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Profile(View):
    id: int
    name: str
    email: str
    role: str
    department_id: int | None
    is_active: bool


class Active(Input):
    is_active: bool


class DepartmentName(Input):
    name: Text = Field(max_length=80)


class Routing(Input):
    department_id: Identifier
    enabled: bool


class NewTicket(Input):
    subject: Text = Field(max_length=200)
    description: Text


class TicketPatch(Input):
    priority: Priority | None = None
    department_id: Identifier | None = None


class Assignment(Input):
    agent_id: Identifier


class Correction(Input):
    intent: Text = Field(max_length=80)


class Content(Input):
    message: Text


class Rating(Input):
    rating: int = Field(strict=True, ge=1, le=5)
    comments: Text | None = None


class Summary(View):
    id: int
    subject: str
    status: Status
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class QueueItem(Summary):
    customer_id: int
    department_id: int
    assigned_agent_id: int | None
    priority: Priority
    analysis: str
    reason: str | None


class Reply(View):
    id: int
    message: str
    created_at: datetime
    sender: Literal["customer", "staff"]


class DraftView(View):
    id: int
    body: str
    evidence: dict | None
    status: str
    author_id: int
    reviewer_id: int | None
    reviewed_at: datetime | None
    created_at: datetime


class PredictionView(View):
    model_version: str
    intent: str
    confidence: float
    latency_ms: float


class ReviewView(View):
    intent: str
    reviewer_id: int
    created_at: datetime


class TicketView(Summary):
    description: str
    messages: list[Reply]
    feedback: Rating | None


class StaffView(TicketView, QueueItem):
    prediction: PredictionView | None
    review: ReviewView | None
    drafts: list[DraftView]


class ApiError(BaseModel):
    code: str


class ErrorEnvelope(BaseModel):
    error: ApiError


class PredictionResponse(PredictionView):
    escalation_reason: str | None


class Breakdown(BaseModel):
    intent: str | None
    priority: Priority
    count: int
