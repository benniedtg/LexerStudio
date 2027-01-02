"""The parse a deploy runs on the server it has just updated (lexer_studio/releasecheck)."""

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from lexer_studio.db import Document, Job, Organization
from lexer_studio.releasecheck.check import ReleaseCheck, ReleaseCheckFailed
from tests.conftest import add_document, work_one


class WorkedCheck(ReleaseCheck):
    """With a worker that takes the job as soon as it is queued."""

    def _upload(self) -> str:
        job_id = super()._upload()
        work_one()
        return job_id


def test_reads_a_new_file_each_time_in_fast_mode_under_its_own_organization(session, org):
    assert [WorkedCheck().run() for _ in range(2)] == ["Release check passed: the worker read a PDF in Fast mode."] * 2

    docs = session.scalars(select(Document)).all()
    assert len({d.sha256 for d in docs}) == 2  # an identical file would get a copy of the first result
    assert {d.org_id for d in docs} == {session.scalar(select(Organization.id).where(Organization.name == ReleaseCheck.ORG))}
    assert org[0] not in {d.org_id for d in docs}
    assert [(j.mode, j.kind) for j in session.scalars(select(Job))] == [("fast", "parse")] * 2  # nothing else was queued
    assert all(d.retention_hours for d in docs)


def test_fails_when_the_text_is_missing(session, monkeypatch):
    monkeypatch.setattr(ReleaseCheck, "TITLE", "not in the file")
    with pytest.raises(ReleaseCheckFailed, match="without the file's title"):
        WorkedCheck().run()


def test_fails_when_the_parse_fails(session, monkeypatch):
    monkeypatch.setattr("lexer_studio.conversion.parse_document", lambda *_, **__: 1 / 0)
    with pytest.raises(ReleaseCheckFailed, match="ended as failed"):
        WorkedCheck().run()


def test_fails_when_no_worker_takes_the_file(session):
    with pytest.raises(ReleaseCheckFailed, match="still queued"):
        ReleaseCheck(wait_s=0, poll_s=0).run()


def test_a_worker_busy_with_another_document_is_no_failure(session, org):
    doc = add_document(session, org[0])
    lease = func.now() + timedelta(minutes=5)
    session.add(Job(id="job_long", org_id=org[0], document_id=doc.id, kind="parse", status="running", attempts=1, locked_until=lease))
    session.commit()
    assert "busy" in ReleaseCheck(wait_s=0, poll_s=0).run()
