"""How the API shows the history and the page counts. Not in lexer_studio/schema.py, which is part of the parse version:
a change there ends the reuse of every stored parse."""

from datetime import date, datetime

from pydantic import BaseModel

from lexer_studio.errors import ErrorCode
from lexer_studio.history.runs import Run
from lexer_studio.schema import ErrorOut, ParseMode


class RunView(BaseModel):
    id: str  # the job's; the file's place in its batch while it has no job
    job_id: str | None
    document_id: str
    filename: str
    pages: int | None
    mode: ParseMode | None  # a parse's
    status: str  # queued | running | succeeded | partial | failed | canceled
    stage: str | None  # what a running job is doing, or a queued one waits for
    eta_s: int | None
    error: ErrorOut | None
    created_at: datetime
    finished_at: datetime | None
    # When the document goes, with everything made from it. Null until its first parse has finished, or when `kept`.
    expires_at: datetime | None
    kept: bool  # it has no retention: it stays until someone deletes it
    result_id: str | None  # the parse result, extraction or split
    has_table: bool  # a parse whose result has a table to show as a spreadsheet
    latest: bool  # the document's latest parse result; true for the other features

    @classmethod
    def of(cls, run: Run, feature: str, estimates: dict[str, tuple[str, int | None]]) -> "RunView":
        job, doc = run.job, run.document
        stage, eta_s = estimates.get(job.id, (None, None)) if job else (None, None)
        error = ErrorOut(code=job.error_code, message=job.error_message or "") if job and job.error_code else None
        if error is None and run.status == "failed":
            error = ErrorOut(code=ErrorCode.INTERNAL, message="The job did not produce a usable result.")
        return cls(
            id=run.id, job_id=job.id if run.own_job else None, document_id=doc.id, filename=doc.filename,
            pages=doc.page_count, mode=job.mode if feature == "parse" and job else None, status=run.status, stage=stage,
            eta_s=eta_s, error=error, created_at=run.created_at, finished_at=job.finished_at if run.own_job else None,
            expires_at=run.expires_at, kept=doc.retention_hours is None, result_id=run.result_id,
            has_table=feature == "parse" and bool(job and (job.stats or {}).get("tables")),
            latest=feature != "parse" or run.result_id in (None, doc.latest_parse_result_id),
        )


class RunList(BaseModel):
    runs: list[RunView]
    next_cursor: str | None


class DayView(BaseModel):
    day: date
    pages: int


class CountView(BaseModel):
    pages: int  # this month's
    days: list[DayView]  # from the 1st up to today

    @classmethod
    def of(cls, days: list[tuple[date, int]]) -> "CountView":
        return cls(pages=sum(n for _, n in days), days=[DayView(day=on, pages=n) for on, n in days])


class PageCountsView(BaseModel):
    parsed: CountView
    extracted: CountView
