"""One bounded CPU worker for optional local retrieval and generation."""

import logging
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from typing import TypeVar

from .search import Pipeline, load

T = TypeVar("T")
logger = logging.getLogger("uvicorn.error")


class Unavailable(Exception):
    pass


class Runtime:
    def __init__(
        self,
        pipeline: Pipeline | None = None,
        *,
        state: str = "off",
        timeout: float = 14,
    ):
        self.pipeline = pipeline
        self.state = "loaded" if pipeline else state
        self.slot = BoundedSemaphore(1)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.timeout = timeout

    @classmethod
    def configured(cls) -> "Runtime":
        provider = os.getenv("RAG_PROVIDER", "off")
        if provider == "off":
            return cls()
        try:
            return cls(load(provider))
        except (ImportError, OSError, ValueError, RuntimeError, KeyError) as exc:
            logger.error("rag_startup_failed kind=%s", type(exc).__name__)
            return cls(state="unavailable")

    def run(self, work: Callable[[Pipeline], T]) -> T:
        if self.pipeline is None:
            raise Unavailable("rag_unavailable")
        if not self.slot.acquire(blocking=False):
            raise Unavailable("rag_busy")
        try:
            job = self.pool.submit(work, self.pipeline)
        except RuntimeError as exc:
            self.slot.release()
            raise Unavailable("rag_unavailable") from exc
        job.add_done_callback(lambda _: self.slot.release())
        try:
            return job.result(timeout=self.timeout)
        except Exception as exc:
            logger.warning("rag_failed kind=%s", type(exc).__name__)
            raise Unavailable("rag_unavailable") from exc

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
