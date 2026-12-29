"""The history of each feature, the page counts and the clock of files nobody started (docs/home-plan.md)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text, update

from lexer_studio import deletion, jobs, processes
from lexer_studio.db import Document, Job, Organization, PageCount, engine, init_db
from lexer_studio.history.page_counts import PageCounts
from tests.conftest import add_document, auth
from tests.test_expiry import _no_backups  # noqa: F401 (a fixture)
from tests.test_extract_run import GOOD, reply_for
from tests.test_processes import claim, documents, publish, retry, start, status


def history(client, key, feature, query=""):
    return client.get(f"/v1/history/{feature}{query}", headers=auth(key))


def runs(client, key, feature):
    return history(client, key, feature).json()["runs"]


def counts(client, key, tz="UTC"):
    body = client.get(f"/v1/page-counts?tz={tz}", headers=auth(key)).json()
    return body["parsed"]["pages"], body["extracted"]["pages"]


def extracted(client, key, model_server, doc_id, submission_key="batch"):
    """An extract batch of one document, run to its end."""
    from tests.conftest import work_one

    model_server.reply = lambda body: reply_for(body, GOOD)
    process = start(client, key, [doc_id], kind="extract", submission_key=submission_key).json()
    publish(claim(["parse"]))
    processes.reconcile()
    work_one()
    processes.reconcile()
    return process


def test_a_parse_is_in_parse_history_with_its_expiry_and_result(client, session, orgs):
    key, other = orgs
    doc_id, = documents(client, key, "digital.pdf")
    assert runs(client, key, "parse") == []  # uploaded, not started
    start(client, key, [doc_id])
    job = claim(["parse"])
    row, = runs(client, key, "parse")
    assert (row["job_id"], row["status"], row["expires_at"], row["kept"]) == (job.id, "running", None, False)

    result = publish(job)
    row, = runs(client, key, "parse")
    finished = session.get(Job, job.id).finished_at
    assert datetime.fromisoformat(row["expires_at"]) == finished + timedelta(hours=48)  # before the janitor's sweep
    assert (row["status"], row["result_id"], row["latest"], row["mode"]) == ("succeeded", result.id, True, "standard")
    assert (row["document_id"], row["filename"], row["pages"]) == (doc_id, "digital.pdf", 1)
    assert runs(client, key, "extract") == runs(client, key, "split") == runs(client, other, "parse") == []
    assert history(client, key, "notebook").status_code == 422


def test_an_extract_batch_is_in_extract_history_only(client, session, orgs, model_server):
    key, _ = orgs
    model_server.reply = lambda body: reply_for(body, GOOD)
    first, second = documents(client, key, "digital.pdf", "scanned.png")
    start(client, key, [first, second], kind="extract")
    waiting = {r["document_id"]: r for r in runs(client, key, "extract")}
    assert [waiting[d]["status"] for d in (first, second)] == ["running", "queued"]
    assert [r["job_id"] for r in waiting.values()] == [None, None]
    assert waiting[first]["stage"] == "queued"  # the parse behind it waits for a worker

    publish(claim(["parse"]))
    processes.reconcile()
    row = {r["document_id"]: r for r in runs(client, key, "extract")}[first]
    job = session.get(Job, row["job_id"])
    assert (job.kind, job.feature, row["result_id"][:3]) == ("extract", "extract", "ex_")
    assert len(runs(client, key, "extract")) == 2  # one row a file, in every state
    assert runs(client, key, "parse") == []


def test_a_failed_parse_shows_on_the_extract_row_and_a_retry_is_a_run_of_its_own(client, session, orgs, model_server):
    key, _ = orgs
    process = start(client, key, documents(client, key, "digital.pdf"), kind="extract").json()
    job = claim(["parse"])
    jobs.finish(session, job, "failed", error_code="corrupt_file", error_message="Unreadable.")
    processes.reconcile()
    row, = runs(client, key, "extract")
    assert (row["status"], row["job_id"], row["error"]["code"]) == ("failed", None, "corrupt_file")

    retry(client, key, process, status(client, key, process)["items"][0])
    processes.reconcile()
    row, = runs(client, key, "extract")  # the parse behind it starts again: still the same file's one place
    assert row["status"] == "running"
    assert session.scalar(select(Job.feature).where(Job.kind == "parse", Job.id != job.id)) == "extract"

    process = start(client, key, documents(client, key, "scanned.png"), submission_key="parse").json()
    jobs.finish(session, claim(["parse"]), "failed", error_code="internal", error_message="")  # the retry above
    jobs.finish(session, claim(["parse"]), "failed", error_code="corrupt_file", error_message="Unreadable.")
    processes.reconcile()
    retry(client, key, process, status(client, key, process)["items"][0])
    processes.reconcile()
    assert [r["status"] for r in runs(client, key, "parse")] == ["queued", "failed"]


def test_the_parse_behind_a_split_or_a_notebook_file_is_not_parse_history(session, org, client):
    org_id, key = org
    split = add_document(session, org_id)
    jobs.enqueue(session, org_id, split.id, kind="split")
    session.flush()
    assert jobs.enqueue_parse(session, split).feature == "split"
    session.commit()
    row, = runs(client, key, "split")
    assert row["job_id"] and row["latest"]
    assert runs(client, key, "parse") == []

    plain = add_document(session, org_id)
    assert jobs.enqueue_parse(session, plain).feature == "parse"
    session.commit()
    row, = runs(client, key, "parse")
    assert (row["document_id"], row["kept"]) == (plain.id, True)  # no retention


def test_parsing_again_is_parse_even_while_an_extraction_waits(client, session, orgs):
    key, _ = orgs
    doc_id, = documents(client, key, "digital.pdf")
    start(client, key, [doc_id])
    first = publish(claim(["parse"]))
    doc = session.get(Document, doc_id)
    jobs.enqueue(session, doc.org_id, doc_id, kind="extract")
    session.flush()
    assert jobs.enqueue_parse(session, doc).feature == "parse"
    session.commit()
    second = publish(claim(["parse"]))
    assert [(r["result_id"], r["latest"]) for r in runs(client, key, "parse")] == [(second.id, True), (first.id, False)]


def test_history_pages_hold_when_a_run_goes(client, session, orgs):
    key, _ = orgs
    ids = documents(client, key, *["digital.pdf"] * 5)
    start(client, key, ids)  # one runs, four wait
    assert [r["document_id"] for r in runs(client, key, "parse")][:4] == ids[:0:-1]  # the last of the batch on top
    seen, cursor = [], ""
    for size in (2, 2, 1):
        page = history(client, key, "parse", f"?limit=2{cursor}").json()
        assert len(page["runs"]) == size
        seen += [r["document_id"] for r in page["runs"]]
        if page["next_cursor"]:
            cursor = f"&cursor={page['next_cursor'].replace('+', '%2B')}"
            session.execute(update(Document).where(Document.id == seen[-1]).values(lifecycle="deleting"))
            session.commit()
    assert page["next_cursor"] is None and sorted(seen) == sorted(ids)
    for bad in ("nonsense", "2026-12-28~job_1", "2026-12-28T00:00:00%2B00:00~"):
        assert history(client, key, "parse", f"?cursor={bad}").json()["error"]["code"] == "invalid_request"


def test_pages_count_for_the_feature_that_was_started_and_outlive_the_document(client, session, orgs, model_server):
    key, other = orgs
    parsed_id, extracted_id = documents(client, key, "digital.pdf", "scanned.png")
    start(client, key, [parsed_id], submission_key="parse")
    publish(claim(["parse"]))
    assert counts(client, key) == (1, 0)
    extracted(client, key, model_server, extracted_id)
    assert counts(client, key) == (1, 1)  # the parse behind the extraction adds nothing
    assert counts(client, other) == (0, 0)

    for doc_id in (parsed_id, extracted_id):
        client.delete(f"/v1/documents/{doc_id}", headers=auth(key))
    while deletion.process_one():
        pass
    session.expire_all()
    assert session.scalar(select(func.count()).select_from(Document)) == 0
    assert counts(client, key) == (1, 1)


def test_a_job_counts_once_and_its_failed_pages_do_not(session, org):
    from lexer_studio.db import ParseResult, new_id

    org_id, _ = org
    doc = add_document(session, org_id)
    jobs.enqueue_parse(session, doc)
    session.commit()
    job = claim(["parse"])

    def result():
        return ParseResult(id=new_id("pr"), org_id=org_id, document_id=doc.id, job_id=job.id, attempt=1,
                           status="partial", storage_prefix="x")

    assert jobs.publish(session, job, result(), page_count=10, stats={"failed_pages": [3, 4]})
    assert not jobs.publish(session, job, result(), page_count=10, stats={})  # an attempt that lost the job
    assert session.scalars(select(PageCount.pages)).all() == [8]


def test_the_month_and_its_days_follow_the_visitors_time_zone(client, session, org, monkeypatch):
    from lexer_studio.history import page_counts

    org_id, key = org

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 2, 3, 0, tzinfo=UTC).astimezone(tz)  # 14:00 in Sydney

    monkeypatch.setattr(page_counts, "datetime", Clock)
    for at, pages in [((2026, 12, 31, 12), 100), ((2026, 12, 31, 14), 10), ((2027, 1, 1, 14), 1)]:
        PageCounts(session, org_id).add("parse", pages)
        session.flush()
        row = session.scalar(select(PageCount).where(PageCount.pages == pages))
        row.created_at = datetime(*at, tzinfo=UTC)
    session.commit()

    def parsed(tz):
        body = client.get(f"/v1/page-counts?tz={tz}", headers=auth(key)).json()["parsed"]
        return body["pages"], [(d["day"], d["pages"]) for d in body["days"]]

    assert parsed("Australia/Sydney") == (11, [("2027-01-01", 10), ("2027-01-02", 1)])  # 14:00 UTC is past midnight
    assert parsed("UTC") == (1, [("2027-01-01", 1), ("2027-01-02", 0)])
    for bad in ("Mars/Olympus", "Australia", "../etc/passwd", "", "%00"):
        response = client.get(f"/v1/page-counts?tz={bad}", headers=auth(key))
        assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_request"), bad


def test_a_file_never_started_goes_after_its_retention(client, session, orgs):
    key, _ = orgs
    old, recent, waiting, first = documents(client, key, *["digital.pdf"] * 4)
    start(client, key, [first, waiting])  # `waiting` has no job until `first` is done
    legacy = add_document(session, session.scalar(select(Organization.id).where(Organization.name == "Org A")))
    session.execute(update(Document).where(Document.id != recent).values(created_at=func.now() - timedelta(hours=49)))
    session.commit()

    assert deletion.expire_due(session) == 1
    session.expire_all()
    assert {d: session.get(Document, d).lifecycle for d in (old, recent, waiting, first, legacy.id)} == {
        old: "deleting", recent: "active", waiting: "active", first: "active", legacy.id: "active",
    }


def test_a_file_started_at_the_last_moment_stays(client, session, orgs, monkeypatch):
    key, _ = orgs
    doc_id, = documents(client, key, "digital.pdf")
    session.execute(update(Document).values(created_at=func.now() - timedelta(hours=49)))
    session.commit()
    execute = session.execute

    def start_before_the_lock(statement, *args, **kwargs):
        if "FOR UPDATE" in str(statement):
            monkeypatch.setattr(session, "execute", execute)
            assert start(client, key, [doc_id]).status_code == 202
        return execute(statement, *args, **kwargs)

    monkeypatch.setattr(session, "execute", start_before_the_lock)
    assert deletion.expire_due(session) == 0
    session.expire_all()
    assert session.get(Document, doc_id).lifecycle == "active"


def test_init_db_fills_the_feature_of_jobs_made_before_the_column(client, session, orgs, model_server):
    key, _ = orgs
    parsed_id, extracted_id = documents(client, key, "digital.pdf", "scanned.png")
    start(client, key, [parsed_id], submission_key="parse")
    publish(claim(["parse"]))
    process = start(client, key, [extracted_id], kind="extract").json()
    jobs.finish(session, claim(["parse"]), "failed", error_code="corrupt_file", error_message="")
    processes.reconcile()
    retry(client, key, process, status(client, key, process)["items"][0])  # the failed job is in retried_job_ids only
    processes.reconcile()
    org_id = session.scalar(select(Organization.id).where(Organization.name == "Org A"))
    split = add_document(session, org_id)
    jobs.enqueue(session, org_id, split.id, kind="split")
    session.commit()
    jobs.enqueue_parse(session, split)
    session.commit()
    again = session.get(Document, parsed_id)
    jobs.enqueue(session, org_id, parsed_id, kind="extract")
    jobs.enqueue(session, org_id, parsed_id, kind="index")
    session.commit()
    jobs.enqueue_parse(session, again)
    session.commit()

    features = dict(session.execute(select(Job.id, Job.feature)).all())
    assert sorted(f or "-" for f in features.values()) == ["-", "extract", "extract", "extract", "parse", "parse", "split", "split"]
    session.close()
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE jobs DROP COLUMN feature"))
    init_db()
    assert dict(session.execute(select(Job.id, Job.feature)).all()) == features


@pytest.mark.parametrize("path", ["history/parse", "page-counts"])
def test_both_need_a_key(client, path):
    assert client.get(f"/v1/{path}").status_code == 401
