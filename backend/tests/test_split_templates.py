"""Studio's category templates (web/lib/split-templates.json) against the API's rules."""

import json
from pathlib import Path

import pytest

from lexer_studio.split.request import SplitRequest

TEMPLATES = json.loads((Path(__file__).resolve().parents[2] / "web" / "lib" / "split-templates.json").read_text())


def test_ids_are_unique():
    ids = [t["id"] for t in TEMPLATES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("t", TEMPLATES, ids=[t["id"] for t in TEMPLATES])
def test_the_api_takes_a_template_as_it_is(t):
    request = SplitRequest.read(json.dumps({"document_id": "doc_1", "categories": t["categories"]}).encode())
    assert [{"name": c.name, "description": c.description} for c in request.categories] == t["categories"]
