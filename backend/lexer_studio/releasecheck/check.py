import time
from pathlib import Path

from sqlalchemy import func, select

from lexer_studio import api
from lexer_studio.auth import create_org
from lexer_studio.db import Document, Job, Organization, SessionLocal, new_id
from lexer_studio.schema import EnhanceConfig, ParseConfig, RetrievalConfig


class ReleaseCheckFailed(Exception):
    pass


class ReleaseCheck:
    """Uploads a made-up PDF as the API would, in Fast mode (no model, no GPU), and waits for the worker to read it. The
    file belongs to an organization of its own, so it is in nobody's history, and expires like any upload."""

    ORG = "Release check"
    PDF = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "generated" / "digital.pdf"
    TITLE = "Northwind Logistics Annual Operations Report 2026"

    def __init__(self, wait_s: float = 120, poll_s: float = 1):
        self.wait_s, self.poll_s = wait_s, poll_s

    def run(self) -> str:
        """What happened, in one line. Raises ReleaseCheckFailed when the release could not read the file."""
        job_id = self._upload()
        deadline = time.monotonic() + self.wait_s
        while (status := self._status(job_id)) in ("queued", "running"):
            if time.monotonic() > deadline:
                if status == "queued" and self._worker_is_busy():
                    return "Release check skipped: the worker is busy with another document."
                raise ReleaseCheckFailed(f"the file was still {status} after {self.wait_s:.0f} s")
            time.sleep(self.poll_s)
        if status != "succeeded":
            raise ReleaseCheckFailed(f"the parse ended as {status}")
        if self.TITLE not in self._text(job_id):
            raise ReleaseCheckFailed("the parse succeeded without the file's title")
        return "Release check passed: the worker read a PDF in Fast mode."

    def _upload(self) -> str:
        # A comment after the PDF's end makes the file a new one: the result of an identical file would be reused.
        data = self.PDF.read_bytes() + f"\n% {new_id('check')}\n".encode()
        with SessionLocal() as session:
            org = session.scalar(select(Organization).where(Organization.name == self.ORG)) or create_org(session, self.ORG)[0]
            return api._store_document(
                session, org.id, data, "release-check.pdf", "application/pdf", True, RetrievalConfig(),
                EnhanceConfig(summarize_figures=False), ParseConfig(mode="fast"), None,
            ).job.id

    def _status(self, job_id: str) -> str:
        with SessionLocal() as session:
            return session.scalar(select(Job.status).where(Job.id == job_id))

    def _worker_is_busy(self) -> bool:
        with SessionLocal() as session:
            return session.scalar(
                select(Job.id).where(Job.kind == "parse", Job.status == "running", Job.locked_until > func.now()).limit(1)
            ) is not None

    def _text(self, job_id: str) -> str:
        with SessionLocal() as session:
            doc = session.get(Document, session.get(Job, job_id).document_id)
            return "\n".join(c.content for c in api._read_result(api._latest_result(session, doc.org_id, doc)).result.chunks)
