"""What a user ran in Parse, Extract or Split, newest first (docs/home-plan.md §2.3)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import and_, literal, literal_column, null, select, tuple_, union_all
from sqlalchemy.orm import Session

from lexer_studio import deletion
from lexer_studio.db import Document, Extraction, Job, ParseResult, Process, ProcessItem, Split

Feature = Literal["parse", "extract", "split"]


class BadCursor(ValueError):
    pass


@dataclass(frozen=True)
class Run:
    """One row of the history. A file waiting for its turn in a batch has no job yet; `job` is then the parse behind
    its extraction, if that has begun, and `status` the file's place in the batch."""

    id: str
    created_at: datetime
    status: str
    job: Job | None
    own_job: bool  # `job` is the run itself, not the parse behind it
    document: Document
    expires_at: datetime | None
    result_id: str | None


class Runs:
    """The runs of one feature. A parse behind an extraction, a split or a notebook file is not one of Parse's."""

    _WAITING = {"queued": "queued", "processing": "running", "failed": "failed"}  # a batch file's status as a job's
    _RESULTS = {"parse": ParseResult, "extract": Extraction, "split": Split}

    def __init__(self, session: Session, org_id: str, feature: Feature):
        self.session, self.org_id, self.feature = session, org_id, feature

    def page(self, limit: int, cursor: str | None) -> tuple[list[Run], str | None]:
        """The runs after `cursor`, and the next cursor. A cursor is a place in time, not a run, so it holds when that
        run is deleted meanwhile."""
        every = union_all(self._jobs(), self._waiting()).subquery()
        query = select(every).order_by(every.c.created_at.desc(), every.c.id.desc()).limit(limit + 1)
        if cursor is not None:
            query = query.where(tuple_(every.c.created_at, every.c.id) < tuple_(*map(literal, self._place(cursor))))
        found = self.session.execute(query).all()
        rows = found[:limit]
        jobs = self._by_id(Job, [r.job_id for r in rows if r.job_id])
        documents = {
            doc.id: (doc, expires) for doc, expires in self.session.execute(
                select(Document, deletion.expires_at()).where(Document.id.in_({r.document_id for r in rows}))
            )
        }
        results = self._results([r.id for r in rows])
        runs = [
            Run(
                id=r.id, created_at=r.created_at, status=self._WAITING[r.waiting] if r.waiting else jobs[r.job_id].status,
                job=jobs.get(r.job_id), own_job=r.waiting is None, document=documents[r.document_id][0],
                expires_at=documents[r.document_id][1], result_id=results.get(r.id),
            )
            for r in rows
        ]
        last = rows[-1] if len(found) > limit else None
        return runs, f"{last.created_at.isoformat()}~{last.id}" if last else None

    def _jobs(self):
        return (
            select(Job.id, Job.created_at, Job.document_id, Job.id.label("job_id"), null().label("waiting"))
            .join(Document, Document.id == Job.document_id)
            .where(Job.org_id == self.org_id, Job.kind == self.feature, Job.feature == self.feature,
                   Document.lifecycle == "active")
        )

    def _waiting(self):
        """Files of this feature's batches without a job of its kind: not their turn yet, still being parsed for an
        extraction, or failed before it. A microsecond apart, so that they keep the batch's order."""
        placed = Process.created_at + ProcessItem.position * literal_column("interval '1 microsecond'")
        own_job = ProcessItem.extract_job_id if self.feature == "extract" else ProcessItem.parse_job_id
        return (
            select(ProcessItem.id, placed.label("created_at"), ProcessItem.document_id, ProcessItem.parse_job_id.label("job_id"),
                   ProcessItem.status.label("waiting"))
            .join(Process, Process.id == ProcessItem.process_id)
            .join(Document, and_(Document.id == ProcessItem.document_id, Document.org_id == Process.org_id))
            .where(Process.org_id == self.org_id, Process.kind == self.feature, own_job.is_(None),
                   ProcessItem.status.in_(self._WAITING), Document.lifecycle == "active")
        )

    def _results(self, job_ids: list[str]) -> dict[str, str]:
        """Each job's result: a parse's final one, else its preliminary one."""
        table = self._RESULTS[self.feature]
        query = select(table.job_id, table.id).where(table.job_id.in_(job_ids))
        if table is ParseResult:
            query = query.order_by(ParseResult.phase.desc())  # "preliminary" first, so that "final" replaces it
        return dict(self.session.execute(query).all())

    def _by_id(self, table, ids: list[str]) -> dict:
        return {row.id: row for row in self.session.scalars(select(table).where(table.id.in_(ids)))}

    @staticmethod
    def _place(cursor: str) -> tuple[datetime, str]:
        at, _, run_id = cursor.partition("~")
        try:
            place = datetime.fromisoformat(at)
        except ValueError:
            raise BadCursor(cursor) from None
        if place.tzinfo is None or not run_id:
            raise BadCursor(cursor)
        return place, run_id
