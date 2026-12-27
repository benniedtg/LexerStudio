"""The split job (M6 plan, phase 4): which parse result it reads, waiting for Split's server, the fenced finish,
retries and failures, and the logs holding no document text or category."""

import logging
import threading

import pytest

from lexer_studio import jobs, worker
from lexer_studio.config import settings
from lexer_studio.db import Document, Job, Split
from lexer_studio.errors import ErrorCode
from lexer_studio.gpu import models
from lexer_studio.schema import PageError, PageInfo, PageScores
from lexer_studio.split.confidence import Confidence
from lexer_studio.split.job import SplitJob
from lexer_studio.split.pictures import PagePictures
from lexer_studio.split.request import SplitRequest
from lexer_studio.split.result import Category
from lexer_studio.split.splits import Splits
from lexer_studio.storage import storage
from tests.conftest import add_document
from tests.test_extract_job import store_result
from tests.test_split_run import CATEGORIES, Stub, file

DOCS = [(2, "A"), (1, "C"), (2, "B")]


class Setup:
    """A document with a stored five-page parse: a receipt of two pages, a page of no kind and a letter of two."""

    def __init__(self, session, org_id: str, stub: Stub):
        self.session, self.org_id, self.stub = session, org_id, stub
        self.doc = add_document(session, org_id)

    def parsed(self, response=None, **kwargs):
        response = response or file(DOCS)
        result = store_result(self.session, self.org_id, self.doc.id, response, **kwargs)
        for page in range(1, response.usage.num_pages + 1):
            storage.write_bytes(f"{result.storage_prefix}/pages/{page}.webp", f"picture of page {page}".encode())
        return result

    def start(self, result=None, categories=CATEGORIES, allow_uncategorized=True) -> Split:
        self.session.expire_all()
        doc = self.session.get(Document, self.doc.id)
        request = SplitRequest(doc.id, tuple(categories), allow_uncategorized)
        return Splits(self.session, self.org_id).start(doc, result, request)[0]

    def claim(self, **kwargs) -> jobs.ClaimedJob | None:
        self.session.expire_all()
        return jobs.claim(self.session, settings.lease_s, settings.max_attempts, **kwargs)

    def run(self, lost: threading.Event | None = None) -> jobs.ClaimedJob:
        claimed = self.claim()
        assert claimed is not None and claimed.kind == "split"
        SplitJob.process(claimed, lost or threading.Event())
        return claimed

    def rows(self, split: Split) -> tuple[Split, Job]:
        self.session.expire_all()
        return self.session.get(Split, split.id), self.session.get(Job, split.job_id)


@pytest.fixture
def setup(session, org, monkeypatch):
    monkeypatch.setattr(settings, "split_url", "http://split.test")
    monkeypatch.setattr(models, "healthy", lambda server: server == "http://split.test")
    monkeypatch.setattr(SplitJob, "POLL_S", 0.0)

    def part(url: str) -> dict:
        return {"type": "image_url", "image_url": {"url": url}}

    # A page's stored image is its number in words, and so is the picture in the message.
    monkeypatch.setattr(PagePictures, "_sheet", lambda self, k: part(self._page_image(k + 1).decode()))
    monkeypatch.setattr(PagePictures, "small", lambda self, k: part("small " + self._page_image(k + 1).decode()))
    return Setup(session, org[0], Stub(monkeypatch, DOCS))


def test_a_split_runs_end_to_end(setup, caplog):
    result = setup.parsed()
    split = setup.start(result)
    caplog.set_level(logging.DEBUG)
    setup.run()

    row, job = setup.rows(split)
    assert (row.status, job.status, row.error) == ("succeeded", "succeeded", None)
    assert [(s["category"], [p["page"] for p in s["pages"]]) for s in row.segments] == [
        ("Receipt", [1, 2]), ("uncategorized", [3]), ("Letter", [4, 5]),
    ]
    assert all(set(p) == {"page", "score", "weakest"} for s in row.segments for p in s["pages"])
    assert row.usage["calls"] == job.stats["usage"]["calls"] > 0
    assert (job.stats["pages"], job.stats["segments"]) == (5, 3)
    assert row.finished_at is not None and job.finished_at is not None
    assert job.stage == "naming"  # the last stage it recorded
    logged = caplog.text
    assert split.id in logged
    assert not any(word in logged for word in ("Receipt", "Letter", "shop", "page-1", "kind-A"))


def test_the_same_segments_as_the_engine_alone(setup):
    from lexer_studio.split.run import Splitter

    split = setup.start(setup.parsed())
    setup.run()
    alone = Splitter(file(DOCS), lambda page: f"picture of page {page}".encode(), CATEGORIES).split()
    assert setup.rows(split)[0].segments == [
        {"category": s.category, "pages": [{"page": p.page, "score": p.score, "weakest": p.weakest} for p in s.pages]}
        for s in alone.segments
    ]


def test_every_page_may_have_to_match(setup):
    split = setup.start(setup.parsed(), allow_uncategorized=False)
    setup.run()
    row = setup.rows(split)[0]
    assert len(row.segments) == 3 and "uncategorized" not in {s["category"] for s in row.segments}


def test_a_split_made_during_the_first_parse_waits_for_it_and_takes_its_identity(setup, session):
    split = setup.start()
    assert split.parse_result_id is None
    setup.parsed(phase="preliminary")
    assert setup.claim() is None  # no attempt is spent on waiting
    assert setup.rows(split)[1].attempts == 0
    result = setup.parsed()
    setup.run()
    row = setup.rows(split)[0]
    assert (row.status, row.parse_result_id) == ("succeeded", result.id)
    doc = session.get(Document, setup.doc.id)
    again, reused = Splits(session, setup.org_id).start(doc, result, SplitRequest(doc.id, tuple(CATEGORIES)))
    assert reused and again.id == split.id


def test_a_split_stays_with_the_result_it_was_made_for(setup):
    first = setup.parsed(age_s=60)
    split = setup.start(first)
    setup.parsed(file([(1, "A")]))
    setup.run()
    row = setup.rows(split)[0]
    assert row.parse_result_id == first.id and sum(len(s["pages"]) for s in row.segments) == 5


def test_a_failed_parse_fails_the_split(setup, session):
    parse = jobs.enqueue(session, setup.org_id, setup.doc.id)
    parse.status = "failed"
    session.commit()
    split = setup.start()
    setup.run()
    row, job = setup.rows(split)
    assert (row.status, row.error["code"], job.error_code) == ("failed", "parse_failed", "parse_failed")


def test_it_waits_for_the_server_to_start_within_one_attempt(setup, monkeypatch):
    answers = iter([False, False, True])
    stages = []
    monkeypatch.setattr(models, "healthy", lambda server: next(answers))
    real = jobs.progress
    monkeypatch.setattr(jobs, "progress", lambda s, job, stage, left: (stages.append((stage, left)), real(s, job, stage, left)))
    split = setup.start(setup.parsed())
    setup.run()
    row, job = setup.rows(split)
    assert (row.status, job.attempts) == ("succeeded", 1)
    assert [stage for stage, _ in stages] == ["starting", "reading", "deciding", "naming"]
    assert [left for _, left in stages] == sorted((left for _, left in stages), reverse=True)
    assert "server_wait_s" in job.stats


def test_a_server_that_does_not_start_requeues_then_fails_on_the_last_attempt(setup, session, monkeypatch):
    monkeypatch.setattr(models, "healthy", lambda server: False)
    monkeypatch.setattr(settings, "split_wait_s", 0.0)
    split = setup.start(setup.parsed())
    for attempt in range(1, settings.max_attempts + 1):
        setup.run()
        row, job = setup.rows(split)
        last = attempt == settings.max_attempts
        assert (row.status, job.status, job.attempts) == (("failed",) * 2 if last else ("queued",) * 2) + (attempt,)
        assert row.error["code"] == job.error_code == ErrorCode.MODEL_SERVER_UNAVAILABLE
        assert (row.finished_at is None) != last
        job.locked_until = None  # don't wait for the retry
        session.commit()
    assert setup.claim() is None


def test_a_server_lost_midway_is_tried_again_and_the_error_goes(setup, session):
    setup.stub.answer = models.ModelServerUnavailable("gone")
    split = setup.start(setup.parsed())
    setup.run()
    row, job = setup.rows(split)
    assert (row.status, row.segments) == ("queued", None)
    job.locked_until = None
    session.commit()
    setup.stub.answer = '{"first_pages": [1, 3, 4]}'
    setup.run()
    row, job = setup.rows(split)
    assert (row.status, row.error, job.attempts) == ("succeeded", None, 2) and len(row.segments) == 3


def test_any_other_error_fails_with_internal_and_logs_only_its_type(setup, caplog):
    setup.stub.answer = ValueError("Receipt: a secret line")
    split = setup.start(setup.parsed())
    setup.run()
    row, job = setup.rows(split)
    assert (row.status, job.status, row.error["code"]) == ("failed", "failed", "internal")
    assert "ValueError" in caplog.text and "secret" not in caplog.text + row.error["message"] + job.error_message


def test_a_lost_attempt_records_nothing(setup, session, monkeypatch):
    split = setup.start(setup.parsed())
    real = setup.stub.reason

    def lose(*args, **kwargs):
        session.expire_all()
        session.get(Job, split.job_id).attempts += 1  # another worker has claimed it since
        session.commit()
        return real(*args, **kwargs)

    monkeypatch.setattr(models, "reason", lose)
    setup.run()
    row, job = setup.rows(split)
    assert (row.status, row.segments, job.status) == ("running", None, "running")


def test_a_canceled_attempt_stops_waiting_for_the_server(setup, monkeypatch):
    monkeypatch.setattr(models, "healthy", lambda server: False)
    split = setup.start(setup.parsed())
    lost = threading.Event()
    lost.set()
    setup.run(lost)
    assert setup.rows(split)[0].segments is None and not setup.stub.calls


def test_unread_pages_make_it_partial_and_cut_spreads_keep_their_page_number(setup):
    response = file(DOCS)
    scores = PageScores(native_text=None, layout=None, ocr=None)
    response.pages = [
        PageInfo(page=k, original_page=(k + 1) // 2, width=600, height=800, rotation=0, text_source="native",
                 error=PageError(code="page_failed", message="") if k == 4 else None, scores=scores)
        for k in range(1, 6)
    ]
    split = setup.start(setup.parsed(response))
    setup.run()
    row, job = setup.rows(split)
    assert (row.status, job.status) == ("partial", "partial")
    pages = {p["page"]: p for s in row.segments for p in s["pages"]}
    assert (pages[4]["score"], pages[4]["weakest"]) == (None, None)
    assert "original_page" not in pages[1] and [pages[k]["original_page"] for k in (2, 3, 4, 5)] == [1, 2, 2, 3]


def test_the_worker_runs_split_jobs_without_a_converter(setup):
    split = setup.start(setup.parsed())
    assert setup.claim(kinds=["index", "extract"]) is None
    worker.process(setup.claim(kinds=["index", "extract", "split"]), None)
    assert setup.rows(split)[0].status == "succeeded"


def test_a_split_does_not_wait_for_the_other_features_model_server(setup, monkeypatch):
    monkeypatch.setattr(settings, "models_managed", True)
    split = setup.start(setup.parsed())
    setup.run()
    assert setup.rows(split)[0].status == "succeeded"


def test_the_identity_covers_everything_that_changes_the_result(monkeypatch):
    request = SplitRequest("doc_1", tuple(CATEGORIES))
    base = request.identity("doc_1", "pr_1", request.columns())
    others = [
        SplitRequest("doc_1", tuple(reversed(CATEGORIES))), SplitRequest("doc_1", tuple(CATEGORIES), False),
        SplitRequest("doc_1", (Category("Receipt", "Another"), CATEGORIES[1])),
    ]
    seen = {base, request.identity("doc_1", "pr_2", request.columns()), request.identity("doc_1", None, request.columns())}
    seen |= {r.identity("doc_1", "pr_1", r.columns()) for r in others}
    monkeypatch.setattr(settings, "split_revision", "another")
    seen.add(request.identity("doc_1", "pr_1", request.columns()))
    assert len(seen) == 7
    assert Confidence.label(0.9) == "high" and Confidence.label(0.89) == Confidence.label(None) == "low"
