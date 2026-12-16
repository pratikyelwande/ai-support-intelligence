"""Bounded synchronous inference and explicit routing policy."""

import json
import logging
import math
import re
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from time import perf_counter

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml.inference.intent import ROOT, VERSION, Predictor
from ml.reports import REPORTS

from .models import Department, Prediction, Rule, Ticket
from .schemas import PredictionView

logger = logging.getLogger(__name__)
SELECTION = json.loads((ROOT / REPORTS / "selection.v1.json").read_text())
SPEC = SELECTION["models"]["distilbert"]
SENSITIVE = {
    "delete_account",
    "edit_account",
    "recover_password",
    "switch_account",
    "payment_issue",
    "change_shipping_address",
    "set_up_shipping_address",
}
URGENT = re.compile(
    r"\b(urgent|immediately|fraud|unauthori[sz]ed|hacked|asap)\b", re.IGNORECASE
)


class Unavailable(Exception):
    pass


class Analyzer:
    """Retain the only slot until work actually stops, including after a timeout."""

    def __init__(self, predict: Predictor | None, timeout: float = 5):
        self.predict = predict
        self.timeout = timeout
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.slot = BoundedSemaphore(1)

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)

    def analyze(self, text: str) -> tuple[PredictionView, str | None]:
        if self.predict is None or not self.slot.acquire(blocking=False):
            raise Unavailable
        started = perf_counter()
        try:
            job = self.pool.submit(self.predict, text)
        except RuntimeError as exc:
            self.slot.release()
            raise Unavailable from exc
        job.add_done_callback(lambda _: self.slot.release())
        try:
            result = job.result(timeout=self.timeout)
            if (
                result.intent not in SPEC["labels"]
                or not math.isfinite(result.confidence)
                or not 0 <= result.confidence <= 1
            ):
                raise ValueError("Invalid model output")
        except Exception as exc:
            logger.warning("inference_failed", extra={"failure": type(exc).__name__})
            raise Unavailable from exc

        reason = None
        if result.truncated:
            reason = "truncated"
        elif result.confidence < SPEC["threshold"]:
            reason = "low_confidence"
        elif result.intent in SENSITIVE:
            reason = "sensitive"
        return PredictionView(
            model_version=VERSION,
            intent=result.intent,
            confidence=result.confidence,
            latency_ms=round((perf_counter() - started) * 1000, 3),
        ), reason


def support_id(db: Session) -> int:
    value = db.scalar(select(Department.id).where(Department.name == "Support"))
    if value is None:
        raise HTTPException(503, "routing_unavailable")
    return value


def process(db: Session, ticket: Ticket, analyzer: Analyzer) -> Ticket:
    """The ticket has already committed. Never keep a database lock during inference."""
    ticket_id = ticket.id
    description = ticket.description
    try:
        prediction, reason = analyzer.analyze(description)
    except Unavailable:
        prediction, reason = None, "inference_unavailable"

    row = db.get(Ticket, ticket_id, with_for_update=True, populate_existing=True)
    if row.analysis != "pending":
        return row
    if prediction:
        rule = db.get(Rule, prediction.intent)
        if rule is None:
            raise HTTPException(503, "routing_unavailable")
        db.add(Prediction(ticket_id=row.id, **prediction.model_dump()))
        row.analysis = "complete"
        if not rule.enabled:
            reason = "routing_disabled"
        elif reason not in ("low_confidence", "truncated"):
            row.department_id = rule.department_id
    else:
        row.analysis = "failed"

    if reason:
        row.status = "escalated"
        row.reason = reason
    if reason == "sensitive" or URGENT.search(f"{row.subject} {row.description}"):
        row.priority = "high"
        if not reason:
            row.reason = "urgency_keyword"
    db.commit()
    return row
