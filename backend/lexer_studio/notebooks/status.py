"""How far each file of a notebook is: from its jobs, its chunk sets and its pending replacement."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from lexer_studio.db import ChunkSet, Document, Job, ParseResult
from lexer_studio.retrieval import indexing


@dataclass
class FileState:
    status: str  # one of FileStatus.ALL
    job_id: str | None = None
    error_code: str | None = None
    stage: str | None = None
    eta_s: int | None = None
    update_error: dict | None = None  # {document_id, job_id, error_code}: an update failed, the file still serves
    replacement: dict | None = None  # {document_id, status, job_id, error_code}: its pending replacement


class FileStatus:
    ALL = ("queued", "parsing", "indexing", "ready", "updating", "failed")

    def __init__(self, session: Session):
        self.session = session

    def states(
        self, docs: list[Document], pending: dict[str, Document], parse_jobs: dict[str, Job],
        index_jobs: dict[str, Job], estimates: dict[str, tuple[str, int | None]],
    ) -> dict[str, FileState]:
        """Each file's status from its jobs, in a fixed number of queries. The caller passes the files' pending
        replacements (Replacements.pending), the latest parse and index job of every file and replacement
        (api._latest_jobs) and their estimates (eta.estimates)."""
        sets = self._chunk_sets([*docs, *pending.values()])
        out = {}
        for d in docs:
            replacement = None
            if (p := pending.get(d.id)) is not None:
                r = self._state(p, parse_jobs.get(p.id), index_jobs.get(p.id), estimates, sets)
                replacement = {"document_id": p.id, "status": r.status, "job_id": r.job_id, "error_code": r.error_code}
            out[d.id] = self._state(d, parse_jobs.get(d.id), index_jobs.get(d.id), estimates, sets, replacement)
            out[d.id].replacement = replacement
        return out

    def failed(self, docs: Sequence[Document]) -> set[str]:
        """Ids of those documents that have nothing to serve and whose parse or index failed for good."""
        latest: dict[tuple[str, str], Job] = {}
        query = (
            select(Job).where(Job.document_id.in_([d.id for d in docs]), Job.kind.in_(("parse", "index")))
            .order_by(Job.created_at)
        )
        for job in self.session.scalars(query):
            latest[job.document_id, job.kind] = job
        sets = self._chunk_sets(docs)
        return {
            d.id for d in docs
            if self._state(d, latest.get((d.id, "parse")), latest.get((d.id, "index")), {}, sets).status == "failed"
        }

    @classmethod
    def counts(cls, states: Sequence[FileState]) -> dict[str, int]:
        tally = Counter(s.status for s in states)
        return {status: tally[status] for status in cls.ALL}

    def _chunk_sets(self, docs: Sequence[Document]) -> dict[str, set[tuple]]:
        """document id -> (parse result id, identity (indexing.set_identity)) of each chunk set on one of its final
        results, for many documents at once."""
        rows = self.session.execute(
            select(ChunkSet.document_id, ChunkSet.parse_result_id, *indexing.IDENTITY_COLUMNS)
            .join(ParseResult, ParseResult.id == ChunkSet.parse_result_id)
            # Only what search can serve (ServingSets): a set of another embedding model is not a ready file.
            .where(
                ChunkSet.document_id.in_([d.id for d in docs]), ParseResult.phase == "final",
                ChunkSet.embedding_model == indexing.embedding_model(),
            )
        )
        sets: dict[str, set[tuple]] = {}
        for doc_id, result_id, *identity in rows:
            sets.setdefault(doc_id, set()).add((result_id, tuple(identity)))
        return sets

    @classmethod
    def _state(
        cls, doc: Document, parse: Job | None, index: Job | None, estimates: dict, sets: dict,
        replacement: dict | None = None,
    ) -> FileState:
        """`sets` is _chunk_sets of the documents. A file with a set on a final result serves it, whatever came
        after."""
        if parse is None:  # not expected: a file is added with its parse job
            return FileState("queued")
        stage, eta_s = estimates.get(parse.id, (None, None))
        if sets.get(doc.id):
            return cls._serving_state(parse, index, stage, eta_s, replacement)
        if parse.status == "queued":
            return FileState("queued", parse.id, stage=stage, eta_s=eta_s)
        if parse.status == "running":
            return FileState("parsing", parse.id, stage=stage, eta_s=eta_s)
        if parse.status not in ("succeeded", "partial"):  # failed or canceled
            return FileState("failed", parse.id, parse.error_code)
        if index is not None and index.status == "failed":
            return FileState("failed", index.id, index.error_code)
        return FileState("indexing", index.id if index else None)

    @staticmethod
    def _serving_state(parse: Job, index: Job | None, stage, eta_s, replacement: dict | None) -> FileState:
        """A file with a chunk set to serve is `updating` while newer work is in progress (a job queued or running, or
        a replacement that has not failed) and `ready` otherwise: also when that work failed, which `update_error`
        says. A file behind on notebook_config_version with no job under way is not in progress: it is `ready`."""
        active = next((j for j in (parse, index) if j is not None and j.status in ("queued", "running")), None)
        replacing = replacement is not None and replacement["status"] != "failed"
        if active is not None or replacing:
            job_id = active.id if active is not None else replacement["job_id"]
            parsing = active is parse
            return FileState("updating", job_id, stage=stage if parsing else None, eta_s=eta_s if parsing else None)
        last = index if index is not None and index.created_at >= parse.created_at else parse  # the newest of the two
        error = None
        if last.status in ("failed", "canceled"):
            error = {"document_id": last.document_id, "job_id": last.id, "error_code": last.error_code}
        elif replacement is not None:  # failed: the other case returned above
            error = {k: replacement[k] for k in ("document_id", "job_id", "error_code")}
        return FileState("ready", (index or parse).id, update_error=error)
