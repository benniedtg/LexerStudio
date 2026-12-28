"""Tables the structure model cannot read keep their text, and never cost their page (table_decoder.py)."""

import time
from types import SimpleNamespace

import pytest
import torch
from docling_core.types.doc import BoundingBox, CoordOrigin

from lexer_studio.config import settings
from lexer_studio.parse import engine
from lexer_studio.parse.adapter import build_response
from lexer_studio.parse.budget import Deadline
from lexer_studio.parse.table_decoder import TableDecoder, TextLines
from tests.fixtures.make_fixtures import OUT
from tests.test_rows import text

class Endless:
    """TableFormer's decoding loop: `steps` cells, `step_s` seconds each."""

    def __init__(self, steps: int, step_s: float):
        self.steps, self.step_s = steps, step_s
        self._init_data = {"word_map": {"word_map_tag": {"<start>": 0, "<end>": 1, "fcel": 2}}}
        self._tag_transformer = SimpleNamespace(_decoder=torch.nn.Identity())

    def predict(self):
        written = [0]
        for _ in range(self.steps):
            self._tag_transformer._decoder(torch.empty(0))
            time.sleep(self.step_s)
            written.append(2)
        return [*written, 1], "classes", "boxes"


@pytest.mark.parametrize("pages,seconds,read", [
    (1, None, True),  # no limit
    (1, 1.2, True),
    (1, 0.6, False),  # a page alone: half of its time is for what follows
    (2, 0.6, True),  # the chunk's other pages are converted again if they come too late
    (2, 0.2, False),  # past its time nothing waits for the table
])
def test_a_table_has_the_time_its_conversion_has(pages, seconds, read):
    model = Endless(steps=20, step_s=0.02)  # 0.4 s and a little
    deadline = None if seconds is None else time.monotonic() + seconds
    TableDecoder(model).begin(SimpleNamespace(_conversion_deadline=deadline, pages=[None] * pages))
    assert len(model.predict()[0]) == (22 if read else 2)


def test_every_endless_table_of_a_page_leaves_time_for_the_rest_of_it():
    model = Endless(steps=1000, step_s=0.01)
    deadline = time.monotonic() + 1
    TableDecoder(model).begin(SimpleNamespace(_conversion_deadline=deadline, pages=[None]))
    assert [len(model.predict()[0]) for _ in range(5)] == [2] * 5
    assert time.monotonic() < deadline


def test_a_table_without_cells_gets_its_lines_in_reading_order():
    lines = [text(300, 0, 360, "Tax ID"), text(40, 1, 200, "2. Blanket period"), text(40, 0, 200, "1. Exporter"),
             text(40, 2, 60, "  ")]
    t = SimpleNamespace(table_cells=[], num_rows=0, num_cols=0, cluster=SimpleNamespace(cells=lines))
    TextLines.fill(t, 800)
    assert [(c.start_row_offset_idx, c.text) for c in t.table_cells] == [(0, "1. Exporter Tax ID"), (1, "2. Blanket period")]
    assert (t.num_rows, t.num_cols) == (2, 1)
    assert t.table_cells[0].bbox == BoundingBox(l=40, t=100, r=360, b=112, coord_origin=CoordOrigin.TOPLEFT)


def test_a_page_whose_table_never_ends_is_kept_with_the_tables_text(monkeypatch):
    """Real Docling output: every table's decoder writes cells for ever, slower than the page's guard allows."""
    monkeypatch.setattr(settings, "guard_min_s", 20)
    monkeypatch.setattr(settings, "guard_s_per_page", 0)
    pipeline = engine.converter(False)._get_pipeline(engine.PDF)
    model = pipeline.table_model.tf_predictor._model
    cell = model._init_data["word_map"]["word_map_tag"]["fcel"]

    def never_ends(module, args, output):
        time.sleep(0.05)
        endless = torch.zeros_like(output)
        endless[:, cell] = 1
        return endless

    hook = model._tag_transformer._fc.register_forward_hook(never_ends)
    try:
        started = time.monotonic()
        runs = engine.convert(OUT / "tables.pdf", [True], Deadline(1, started))
    finally:
        hook.remove()
    response = build_response(runs[:1], [(612, 792)], [0], document_id="d", job_id="j", duration=1)
    assert response.status == "succeeded" and not runs[0].timed_out
    found = [b for b in response.result.chunks[0].blocks if b.type == "Table"]
    assert found and all(b.content.strip() and b.confidence == "low" for b in found)
    assert {(b.granular_confidence.parse_confidence, b.granular_confidence.weakest_source) for b in found} == {(0.0, "table")}
