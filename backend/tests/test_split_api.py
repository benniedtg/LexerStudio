"""The split routes (M6 plan, phase 4): what is refused, queuing and reuse, the response, staleness, the list,
deletion and org isolation. The job itself runs in tests/test_split_job.py."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from lexer_studio import deletion, jobs
from lexer_studio.auth import SCOPE_DELETE, Caller, create_org
from lexer_studio.config import settings
from lexer_studio.db import Job, Split
from lexer_studio.split.request import SplitRequest
from lexer_studio.split.run import Splitter
from tests.conftest import auth
from tests.test_split_job import DOCS, setup  # noqa: F401 (a fixture)

CATEGORIES = [
    {"name": "Receipt", "description": "A shop receipt"}, {"name": "Letter", "description": "A signed letter"},
]


@pytest.fixture
def api(client, org, setup):  # noqa: F811
    """Calls to the routes, for the organization of `setup`."""
    return Api(client, org[1], setup)


class Api:
    def __init__(self, client, key, setup):  # noqa: F811
        self.client, self.key, self.setup = client, key, setup

    def split(self, key=None, **body):
        body = {"document_id": self.setup.doc.id, "categories": CATEGORIES} | body
        return self.client.post("/v1/split", headers=auth(key or self.key), json=body)

    def get(self, path: str, key=None):
        return self.client.get(f"/v1/{path}", headers=auth(key or self.key))

    def finished(self, **body) -> dict:
        started = self.split(**body).json()
        self.setup.run()
        return self.get(f"splits/{started['split']['split_id']}").json()


def test_a_split_is_queued_run_and_read(api):
    result = api.setup.parsed()
    response = api.split()
    assert response.status_code == 202
    started = response.json()
    assert (started["reused"], started["split"]["status"], started["job"]["kind"]) == (False, "queued", "split")
    split_id = started["split"]["split_id"]
    assert split_id.startswith("spl_") and started["split"]["parse_result_id"] == result.id
    waiting = api.get(f"splits/{split_id}").json()
    assert waiting["segments"] is None and waiting["usage"] is None and waiting["finished_at"] is None

    api.setup.run()
    out = api.get(f"splits/{split_id}").json()
    assert list(out) == [
        "split_id", "document_id", "parse_result_id", "status", "error", "stale", "categories", "allow_uncategorized",
        "model", "splitter_version", "created_at", "finished_at", "segments", "usage", "job",
    ]
    assert (out["status"], out["error"], out["stale"], out["job"]["status"]) == ("succeeded", None, False, "succeeded")
    assert (out["categories"], out["allow_uncategorized"]) == (CATEGORIES, True)
    assert out["model"] == f"{settings.split_model}@{settings.split_revision}"
    assert out["splitter_version"] == Splitter.VERSION
    assert [(s["category"], [p["page"] for p in s["pages"]]) for s in out["segments"]] == [
        ("Receipt", [1, 2]), ("uncategorized", [3]), ("Letter", [4, 5]),
    ]
    pages = [p["page"] for s in out["segments"] for p in s["pages"]]
    assert pages == list(range(1, sum(size for size, _ in DOCS) + 1))  # every page once, in order
    for segment in out["segments"]:
        assert set(segment) == {"category", "confidence", "score", "pages"}
        assert segment["score"] == min(p["score"] for p in segment["pages"])
        for page in segment["pages"]:
            assert set(page) == {"page", "confidence", "score", "weakest"}  # no original_page: the numbers are the same
            assert page["confidence"] == ("high" if page["score"] >= 0.9 else "low")


def test_a_segment_is_low_when_one_of_its_pages_is(api, session):
    api.setup.parsed()
    split_id = api.finished()["split_id"]
    row = session.get(Split, split_id, populate_existing=True)
    row.status, row.segments = "partial", [
        {"category": "Receipt", "pages": [{"page": 1, "score": 0.9, "weakest": "category"},
                                          {"page": 2, "score": 0.89, "weakest": "boundary"}]},
        {"category": "Letter", "pages": [{"page": 3, "score": 0.97, "weakest": "boundary"},
                                         {"page": 4, "original_page": 3, "score": None, "weakest": None}]},
        {"category": "uncategorized", "pages": [{"page": 5, "score": None, "weakest": None}]},
    ]
    session.commit()
    first, second, third = api.get(f"splits/{split_id}").json()["segments"]
    assert (first["confidence"], first["score"], [p["confidence"] for p in first["pages"]]) == ("low", 0.89, ["high", "low"])
    assert (second["confidence"], second["score"]) == ("low", 0.97)
    assert second["pages"][1] == {"page": 4, "original_page": 3, "confidence": "low", "score": None, "weakest": None}
    assert (third["confidence"], third["score"]) == ("low", None)


def test_a_running_split_says_its_stage_and_the_time_left(api, session):
    api.setup.parsed()
    split_id = api.split().json()["split"]["split_id"]
    jobs.progress(session, api.setup.claim(), "deciding", 100)
    job = api.get(f"splits/{split_id}").json()["job"]
    assert job["stage"] == "deciding" and 90 <= job["eta_s"] <= 100
    assert api.get(f"jobs/{job['id']}").json()["stage"] == "deciding"


@pytest.mark.parametrize("change", [
    {"document_id": None}, {"document_id": 5}, {"categories": None}, {"categories": "Receipt"}, {"categories": ["Receipt"]},
    {"categories": [{"name": "Receipt"}]}, {"categories": [{"name": 1, "description": "x"}]},
    {"categories": [CATEGORIES[0] | {"color": "red"}]}, {"allow_uncategorized": "yes"}, {"allow_uncategorized": None},
    {"force": True},
])
def test_a_body_of_another_shape_is_422(api, session, change):
    api.setup.parsed()
    response = api.split(**change)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_request")
    assert session.scalar(select(func.count()).select_from(Split)) == 0


@pytest.mark.parametrize("body", [b"", b"{", b"[]", b"[" * 100_000])
def test_a_body_that_is_no_json_object_is_422(api, body):
    response = api.client.post("/v1/split", headers=auth(api.key), content=body)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_request")


def test_every_problem_with_the_categories_is_listed_by_its_place(api, session):
    api.setup.parsed()
    response = api.split(categories=[
        {"name": "Receipt", "description": "  "}, {"name": "n" * 61, "description": "d" * 501},
        {"name": " RECEIPT ", "description": "x"}, {"name": "Uncategorized", "description": "x"},
        {"name": "a\u0000b", "description": "x"}, {"name": "", "description": "x"},
    ])
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "invalid_categories"
    assert [i["path"] for i in error["issues"]] == [
        "/categories/0/description", "/categories/1/name", "/categories/1/description", "/categories/2/name",
        "/categories/3/name", "/categories/4/name", "/categories/5/name",
    ]
    assert session.scalar(select(func.count()).select_from(Split)) == 0


@pytest.mark.parametrize(("categories", "valid"), [
    ([], False), ([{"name": f"c{k}", "description": "x"} for k in range(21)], False),
    ([{"name": f"c{k}", "description": "x"} for k in range(20)], True),
    ([{"name": f"{k:060}", "description": "d" * 500} for k in range(14)], True),  # 7,840 characters
    ([{"name": f"{k:060}", "description": "d" * 500} for k in range(15)], False),
])
def test_the_number_of_categories_and_their_total_length_are_limited(categories, valid):
    from lexer_studio.split.errors import SplitError

    body = json.dumps({"document_id": "doc_1", "categories": categories}).encode()
    if valid:
        assert len(SplitRequest.read(body).categories) == len(categories)
    else:
        with pytest.raises(SplitError) as e:
            SplitRequest.read(body)
        assert (e.value.status, [i["path"] for i in e.value.extra["issues"]]) == (400, ["/categories"])


def test_an_identical_request_returns_the_same_split(api, session):
    api.setup.parsed()
    first = api.split().json()
    spaced = [{"name": " Receipt", "description": "A  shop\nreceipt "}, CATEGORIES[1]]
    for body in ({}, {"allow_uncategorized": True}, {"categories": spaced}):
        again = api.split(**body)
        assert (again.status_code, again.json()["reused"]) == (200, True)
        assert again.json()["split"]["split_id"] == first["split"]["split_id"]
    api.setup.run()
    done = api.split()
    assert (done.status_code, done.json()["split"]["status"]) == (200, "succeeded")
    for body in ({"allow_uncategorized": False}, {"categories": CATEGORIES[::-1]}, {"categories": CATEGORIES[:1]}):
        assert api.split(**body).status_code == 202
    assert session.scalar(select(func.count()).select_from(Split)) == 4


@pytest.mark.parametrize("status", ["failed", "partial"])
def test_a_failed_or_partial_split_is_run_again(api, session, status):
    api.setup.parsed()
    split_id = api.finished()["split_id"]
    session.get(Split, split_id, populate_existing=True).status = status
    session.commit()
    assert api.split().status_code == 202


def test_identical_requests_at_the_same_time_make_one_split(api, session):
    api.setup.parsed()
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda _: api.split(), range(4)))
    assert sorted(r.status_code for r in responses) == [200, 200, 200, 202]
    assert session.scalar(select(func.count()).select_from(Job).where(Job.kind == "split")) == 1


def test_a_request_before_the_first_parse_result_waits_and_is_reused(api):
    split_id = api.split().json()["split"]["split_id"]
    assert api.split().json()["split"]["split_id"] == split_id
    result = api.setup.parsed()
    assert api.split().json()["split"]["split_id"] == split_id  # still queued: it will take this result
    api.setup.run()
    out = api.get(f"splits/{split_id}").json()
    assert (out["status"], out["parse_result_id"]) == ("succeeded", result.id)
    assert api.split().json()["split"]["split_id"] == split_id


def test_without_a_server_for_split_nothing_is_queued(api, session, monkeypatch):
    api.setup.parsed()
    monkeypatch.setattr(settings, "split_url", "")
    response = api.split()
    assert (response.status_code, response.json()["error"]["code"]) == (503, "model_server_unavailable")
    assert session.scalar(select(func.count()).select_from(Split)) == 0


def test_a_split_is_stale_once_the_document_has_a_newer_parse(api):
    api.setup.parsed(age_s=60)
    split_id = api.finished()["split_id"]
    assert api.get(f"splits/{split_id}").json()["stale"] is False
    api.setup.parsed(phase="preliminary")
    assert api.get(f"splits/{split_id}").json()["stale"] is False
    api.setup.parsed()
    assert api.get(f"splits/{split_id}").json()["stale"] is True
    fresh = api.split()
    assert fresh.status_code == 202 and fresh.json()["split"]["stale"] is False


def test_the_list_is_newest_first_in_pages_and_without_segments(api):
    api.setup.parsed()
    ids = [api.split(categories=CATEGORIES[:1] + [{"name": f"c{k}", "description": "x"}]).json()["split"]["split_id"]
           for k in range(3)]
    path = f"documents/{api.setup.doc.id}/splits"
    first = api.get(f"{path}?limit=2").json()
    assert [s["split_id"] for s in first["splits"]] == [ids[2], ids[1]] and first["next_cursor"] == ids[1]
    assert not {"segments", "usage", "job"} & set(first["splits"][0])
    second = api.get(f"{path}?limit=2&cursor={first['next_cursor']}").json()
    assert ([s["split_id"] for s in second["splits"]], second["next_cursor"]) == ([ids[0]], None)
    assert api.get(f"{path}?cursor=spl_none").status_code == 404


def test_another_org_sees_no_split_and_no_document(api, session):
    api.setup.parsed()
    split_id = api.finished()["split_id"]
    other = create_org(session, "Org B")[1]
    for response in (api.split(key=other), api.get(f"splits/{split_id}", other),
                     api.get(f"documents/{api.setup.doc.id}/splits", other), api.get("splits/spl_none")):
        assert (response.status_code, response.json()["error"]["code"]) == (404, "not_found")


def test_deleting_the_document_hides_its_split_and_then_removes_it(api, session):
    api.setup.parsed()
    split_id = api.finished()["split_id"]
    api.split(allow_uncategorized=False)  # one that is still queued
    caller = Caller(api.setup.org_id, "key", frozenset({SCOPE_DELETE}))
    deletion.request(session, caller, api.setup.doc.id)
    assert api.get(f"splits/{split_id}").status_code == 404
    assert api.setup.claim() is None  # the queued one is canceled
    while deletion.process_one():
        pass
    assert session.scalar(select(func.count()).select_from(Split)) == 0


def test_the_document_list_says_when_a_split_ran_last(api, session):
    api.setup.parsed(age_s=60)

    def last() -> str:
        return api.get("documents").json()["documents"][0]["last_process"]

    assert last() == "parse"
    api.split()
    assert last() == "split"
    jobs.enqueue(session, api.setup.org_id, api.setup.doc.id, kind="extract")
    session.commit()
    assert last() == "extract"


def test_the_categories_of_a_split_never_reach_the_log(api, caplog):
    api.setup.parsed()
    with caplog.at_level("DEBUG"):
        api.split()
        api.split(categories=[{"name": "Receipt", "description": ""}])
    assert "split spl_" in caplog.text and "Receipt" not in caplog.text and "shop" not in caplog.text


def test_me_says_whether_split_has_a_server(api, monkeypatch):
    assert api.get("me").json()["split"] is True
    monkeypatch.setattr(settings, "split_url", "")
    assert api.get("me").json()["split"] is False
