"""The split job: splits the parse result of its `splits` row and finishes the row with the job, in one fenced
transaction, so that the two never disagree.

Logs hold ids, counts, tokens and seconds only: never a category or a document's text."""

import logging
import threading
import time
from typing import ClassVar

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from lexer_studio import jobs
from lexer_studio.config import settings
from lexer_studio.db import ParseResult, SessionLocal, Split
from lexer_studio.errors import ErrorCode
from lexer_studio.gpu import models
from lexer_studio.schema import ParseResponse
from lexer_studio.split import result
from lexer_studio.split.request import SplitRequest
from lexer_studio.split.run import Splitter
from lexer_studio.storage import storage

log = logging.getLogger(__name__)


class SplitJob:
    """One attempt at a claimed split job. `lost` is set when the attempt no longer owns it."""

    POLL_S = 5.0  # between two looks at a server that is starting
    # Seconds each stage takes, for the time shown: the start as measured, the others from runs with ten files at once
    # (docs/m6-eval.md), so rough for one alone. Reading takes PAGE_S for every page on top.
    STAGE_S: ClassVar[dict[str, float]] = {"starting": 180.0, "reading": 15.0, "deciding": 180.0, "naming": 10.0}
    PAGE_S = 1.2

    def __init__(self, session: Session, job: jobs.ClaimedJob, lost: threading.Event):
        self.session, self.job, self.lost = session, job, lost
        self.pages = 0

    @classmethod
    def process(cls, job: jobs.ClaimedJob, lost: threading.Event) -> None:
        with SessionLocal() as session:
            cls(session, job, lost).run()

    def run(self) -> None:
        try:
            self._split()
        except models.ModelServerUnavailable as e:
            self._retry(e)
        except Exception as e:  # fail the job, not the worker loop
            # The type only: a message (an SQL error's parameters, say) can hold a category.
            log.error("job %s: split failed: %s", self.job.id, type(e).__name__)
            self._fail(ErrorCode.INTERNAL, "The split failed.")

    def _split(self) -> None:
        started = time.monotonic()
        row = self.session.scalar(select(Split).where(*self._mine()))
        if row is None:
            self._fail(ErrorCode.INTERNAL, f"Job {self.job.id} has no split.")
            return
        parsed = self._parse_result(row)
        if parsed is None:
            self._fail(ErrorCode.PARSE_FAILED, "The document's parse failed: nothing to split.")
            return
        split_id, prefix = row.id, parsed.storage_prefix
        categories, allow_uncategorized = [result.Category(**c) for c in row.categories], row.allow_uncategorized
        response = ParseResponse.model_validate_json(storage.read_bytes(parsed.result_key))
        self.pages = response.usage.num_pages
        row.status = "running"
        self.session.commit()

        waited = time.monotonic()
        if not self._wait_for_server():
            log.info("job %s attempt %d: canceled; nothing split", self.job.id, self.job.attempt)
            return
        waited = time.monotonic() - waited
        split = Splitter(
            response, lambda page: storage.read_bytes(f"{prefix}/pages/{page}.webp"), categories, allow_uncategorized,
            on_stage=self._progress,
        ).split()
        stats = {
            "pages": self.pages, "segments": len(split.segments), "usage": split.usage,
            "duration_s": round(time.monotonic() - started, 1), "server_wait_s": round(waited, 1),
        }
        self.session.rollback()  # the fenced finish below must see the time of the write
        self.session.execute(update(Split).where(*self._mine()).values(
            status=split.status, segments=self._segments(split, response), usage=split.usage, error=None,
            finished_at=func.now(),
        ))
        if not jobs.finish(self.session, self.job, split.status, stats=stats):
            log.info("job %s attempt %d: no longer owned; split %s recorded nothing", self.job.id, self.job.attempt,
                     split_id)
            return
        log.info("job %s %s: split %s, %d pages, %d segments, %d calls, %d tokens, %.1f s", self.job.id, split.status,
                 split_id, self.pages, len(split.segments), split.usage["calls"],
                 split.usage["prompt_tokens"] + split.usage["completion_tokens"], stats["duration_s"])

    def _mine(self) -> tuple:
        return Split.job_id == self.job.id, Split.org_id == self.job.org_id

    def _parse_result(self, row: Split) -> ParseResult | None:
        """The parse result to split. A row made before the first one takes the newest final result, and with it the
        identity that a later identical request looks for."""
        if row.parse_result_id is not None:
            return self.session.get(ParseResult, row.parse_result_id)
        parsed = self.session.scalar(
            select(ParseResult).where(ParseResult.document_id == row.document_id, ParseResult.phase == "final")
            .order_by(ParseResult.created_at.desc(), ParseResult.id.desc()).limit(1)
        )
        if parsed is not None:
            made_with = {k: getattr(row, k) for k in ("categories", "allow_uncategorized", "model", "splitter_version")}
            row.parse_result_id = parsed.id
            row.identity = SplitRequest.identity(row.document_id, parsed.id, made_with)
        return parsed

    def _wait_for_server(self) -> bool:
        """Split's server sleeps when idle. A health check wakes it, and is refused until the model is loaded. False
        when the attempt was lost meanwhile."""
        if models.healthy(settings.split_url):
            return True
        self._progress("starting")
        until = time.monotonic() + settings.split_wait_s
        while not self.lost.wait(self.POLL_S):
            if models.healthy(settings.split_url):
                return True
            if time.monotonic() >= until:
                raise models.ModelServerUnavailable("Split's server did not start in time")
        return False

    def _progress(self, stage: str) -> None:
        """Records the stage and the time left, at its start: this stage's and those after it."""
        stages = list(self.STAGE_S)
        left = stages[stages.index(stage):]
        seconds = sum(self.STAGE_S[s] for s in left) + (self.PAGE_S * self.pages if "reading" in left else 0)
        jobs.progress(self.session, self.job, stage, seconds)

    @staticmethod
    def _segments(split: result.Split, response: ParseResponse) -> list[dict]:
        """As the row stores them. A page carries its number in the uploaded file only when the parse gave it another,
        by cutting a spread in two."""
        original = {p.page: p.original_page for p in response.pages if p.original_page not in (None, p.page)}
        return [
            {"category": segment.category, "pages": [
                {"page": p.page, "score": p.score, "weakest": p.weakest}
                | ({"original_page": original[p.page]} if p.page in original else {})
                for p in segment.pages
            ]}
            for segment in split.segments
        ]

    def _fail(self, code: ErrorCode, message: str) -> None:
        """Fails the row and the job together: finish() commits both, or rolls both back when not owned."""
        self.session.rollback()
        self.session.execute(update(Split).where(*self._mine()).values(
            status="failed", error={"code": code.value, "message": message}, finished_at=func.now()
        ))
        jobs.finish(self.session, self.job, "failed", error_code=code, error_message=message)

    def _retry(self, error: models.ModelServerUnavailable) -> None:
        """Queues both again, or fails them after the last attempt."""
        code, message = ErrorCode.MODEL_SERVER_UNAVAILABLE, f"The model server is unavailable: {error}"
        delay = jobs.MODEL_RETRY_DELAYS_S[min(self.job.attempt, len(jobs.MODEL_RETRY_DELAYS_S)) - 1]
        again = self.job.attempt < settings.max_attempts  # retry_later decides the same way
        log.warning("job %s attempt %d: %s; %s", self.job.id, self.job.attempt, error,
                    f"retrying in {delay} s" if again else "no attempts left")
        self.session.rollback()
        self.session.execute(update(Split).where(*self._mine()).values(
            status="queued" if again else "failed", error={"code": code.value, "message": message},
            finished_at=None if again else func.now(),
        ))
        jobs.retry_later(self.session, self.job, delay, settings.max_attempts, error_code=code, error_message=message)
