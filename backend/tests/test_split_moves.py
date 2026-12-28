"""Pages moved by hand (split/move.py): where they go, what is kept, and what every later read of the split shows."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, null, select

from lexer_studio.db import Split
from lexer_studio.split.move import Move
from tests.conftest import auth
from tests.test_split_api import CATEGORIES, api  # noqa: F401 (a fixture)
from tests.test_split_job import setup  # noqa: F401 (a fixture)


def layout(segments: list[dict]) -> list[tuple[str, list[int]]]:
    return [(s["category"], [p["page"] for p in s["pages"]]) for s in segments]


def stored(*segments: tuple[str, list[int]]) -> list[dict]:
    return [{"category": c, "pages": [{"page": p, "score": 0.5, "weakest": "category"} for p in pages]} for c, pages in segments]


SEGMENTS = stored(("Receipt", [1, 2]), ("uncategorized", [3]), ("Letter", [4, 5]))


@pytest.mark.parametrize("move,after", [
    (Move(5, with_page=1), [("Receipt", [1, 2, 5]), ("uncategorized", [3]), ("Letter", [4])]),
    (Move(1, with_page=4), [("Letter", [1, 4, 5]), ("Receipt", [2]), ("uncategorized", [3])]),
    (Move(3, with_page=4), [("Receipt", [1, 2]), ("Letter", [3, 4, 5])]),  # its document is gone with its last page
    (Move(3, category="Receipt"), [("Receipt", [1, 2]), ("Receipt", [3]), ("Letter", [4, 5])]),
    (Move(5, category="Letter"), [("Receipt", [1, 2]), ("uncategorized", [3]), ("Letter", [4]), ("Letter", [5])]),
])
def test_a_page_joins_a_document_or_becomes_one(move, after):
    segments = move.apply(SEGMENTS, ["Receipt", "Letter", "uncategorized"])
    assert layout(segments) == after
    pages = {p["page"]: p for s in segments for p in s["pages"]}
    assert pages.pop(move.page) == {"page": move.page, "score": 1.0, "weakest": None, "moved": True}
    assert all(p["score"] == 0.5 and "moved" not in p for p in pages.values())
    assert layout(SEGMENTS) == [("Receipt", [1, 2]), ("uncategorized", [3]), ("Letter", [4, 5])]  # left as it was


@pytest.mark.parametrize("move", [Move(2, with_page=1), Move(2, with_page=2), Move(3, category="uncategorized")])
def test_a_page_already_there_is_not_moved(move):
    assert move.apply(SEGMENTS, ["Receipt", "Letter", "uncategorized"]) == SEGMENTS


def test_a_moved_page_keeps_its_number_in_the_uploaded_file():
    segments = stored(("Receipt", [1]), ("Letter", [2]))
    segments[1]["pages"][0] |= {"original_page": 1, "score": None, "weakest": None}
    assert Move(2, with_page=1).apply(segments, [])[0]["pages"][1] == {
        "page": 2, "original_page": 1, "score": 1.0, "weakest": None, "moved": True,
    }


class Moves:
    def __init__(self, api):  # noqa: F811
        self.api = api

    def move(self, split_id: str, key=None, **body):
        return self.api.client.post(f"/v1/splits/{split_id}/moves", headers=auth(key or self.api.key), json=body)

    def undo(self, split_id: str, key=None):
        return self.api.client.delete(f"/v1/splits/{split_id}/moves", headers=auth(key or self.api.key))


def test_moves_are_kept_and_can_all_be_undone(api, session):  # noqa: F811
    api.setup.parsed()
    before = api.finished()
    split_id, moves = before["split_id"], Moves(api)
    assert layout(before["segments"]) == [("Receipt", [1, 2]), ("uncategorized", [3]), ("Letter", [4, 5])]

    assert moves.move(split_id, page=5, with_page=1).status_code == 200
    after = moves.move(split_id, page=3, category="Letter").json()
    assert layout(after["segments"]) == [("Receipt", [1, 2, 5]), ("Letter", [3]), ("Letter", [4])]
    assert after["segments"][0]["pages"][2] == {"page": 5, "confidence": "high", "score": 1.0, "weakest": None, "moved": True}
    assert (after["segments"][1]["confidence"], after["segments"][1]["score"]) == ("high", 1.0)
    assert "moved" not in after["segments"][0]["pages"][0]
    assert api.get(f"splits/{split_id}").json() == after
    again = api.split().json()
    assert (again["reused"], again["split"]["split_id"]) == (True, split_id)  # asking again returns it, moves and all

    assert moves.undo(split_id).json() == before == api.get(f"splits/{split_id}").json()
    assert session.scalar(select(func.count()).where(Split.id == split_id, Split.moved_segments.is_(null()))) == 1


@pytest.mark.parametrize("body", [
    {}, {"page": 1}, {"page": "1", "category": "Letter"}, {"page": True, "category": "Letter"}, {"page": 1, "with_page": "4"},
    {"page": 1, "with_page": 4, "category": "Letter"}, {"page": 1, "category": 4}, {"page": 1, "category": "Invoice"},
    {"page": 6, "category": "Letter"}, {"page": 0, "category": "Letter"}, {"page": 1, "with_page": 6},
    {"page": 1, "category": "Letter", "force": True},
])
def test_a_move_that_makes_no_sense_is_refused(api, body):  # noqa: F811
    api.setup.parsed()
    before = api.finished()
    response = Moves(api).move(before["split_id"], **body)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_request")
    assert api.get(f"splits/{before['split_id']}").json() == before


def test_uncategorized_takes_a_page_only_where_the_split_allows_it(api):  # noqa: F811
    api.setup.parsed()
    allowed, not_allowed = api.finished()["split_id"], api.finished(allow_uncategorized=False)["split_id"]
    assert Moves(api).move(allowed, page=1, category="uncategorized").status_code == 200
    assert Moves(api).move(not_allowed, page=1, category="uncategorized").status_code == 422


def test_an_unfinished_or_another_organizations_split_cannot_be_changed(api, orgs):  # noqa: F811
    api.setup.parsed()
    split_id, moves = api.split().json()["split"]["split_id"], Moves(api)
    for response in (moves.move(split_id, page=1, category="Letter"), moves.undo(split_id)):
        assert (response.status_code, response.json()["error"]["code"]) == (409, "not_finished")
    api.setup.run()
    for response in (moves.move(split_id, orgs[0], page=1, category="Letter"), moves.undo(split_id, orgs[0])):
        assert response.status_code == 404


def test_moves_made_at_once_are_all_kept(api):  # noqa: F811
    api.setup.parsed()
    split_id = api.finished()["split_id"]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda page: Moves(api).move(split_id, page=page, category=CATEGORIES[0]["name"]), (2, 3, 4, 5)))
    assert layout(api.get(f"splits/{split_id}").json()["segments"]) == [("Receipt", [p]) for p in range(1, 6)]
