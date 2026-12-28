"""Tables the structure model does not finish in time. TableFormer writes a table one tag at a time, until it writes an
end tag. On some regions, mostly forms, it never does: it goes on to its longest output, which on a CPU can take longer
than the page has, and the page was lost with all its text (a certificate of origin, 2026-12-28). A table's structure is
worth having; its text is not to be lost for it. So the decoding is watched, and stopped when its time is up:

- A page converted by itself has no later try, so each of its tables may take half of the time the page still has: however
  many of them never end, the page does.
- In a chunk of several pages a table may take all of it: the pages a chunk leaves unfinished are converted again in
  smaller ones (engine.convert). Past it nothing waits for the table, and decoding it only slows the pages after.

Nothing else is a reason to stop. The tags of an endless table look wrong early (rows of different lengths), but Docling
can still place its text by the cells they stand for: stopping there cost good tables.

A table without cells, stopped or not, has its lines of text as rows of one column instead, and the lowest table score.
"""

import logging
import threading
import time

import torch
from docling.datamodel.base_models import Table
from docling.datamodel.document import ConversionResult
from docling_core.types.doc import BoundingBox, CoordOrigin, TableCell

from lexer_studio.parse.figures import text_rows

log = logging.getLogger(__name__)


class _OutOfTime(Exception):
    pass


class TableDecoder:
    """TableFormer's decoder (docling-ibm-models' TableModel04_rs), on the clock of the conversion it works for. Tables
    are decoded on several threads at once, each with its own state here."""

    def __init__(self, model):
        self._decode = model.predict
        tags = model._init_data["word_map"]["word_map_tag"]
        self._no_table = [tags["<start>"], tags["<end>"]]
        self._table = threading.local()
        model.predict = self._predict
        model._tag_transformer._decoder.register_forward_pre_hook(self._before_tag)

    def begin(self, conv_res: ConversionResult) -> None:
        """The tables decoded next on this thread are of this conversion."""
        self._table.deadline = conv_res._conversion_deadline
        self._table.last_try = len(conv_res.pages) == 1

    def _predict(self, *args, **kwargs):
        table, now = self._table, time.monotonic()
        table.stop_at = table.deadline
        if table.stop_at is not None and table.last_try:
            table.stop_at = now + (table.stop_at - now) / 2
        try:
            return self._decode(*args, **kwargs)
        except _OutOfTime:
            log.info("A table was given up on after %.0f s", time.monotonic() - now)
            return self._no_table, torch.empty(0), torch.empty(0)

    def _before_tag(self, _module, _args) -> None:
        if self._table.stop_at is not None and time.monotonic() > self._table.stop_at:
            raise _OutOfTime


class TextLines:
    """A table's lines of text as rows of one column, where its structure was not read."""

    @staticmethod
    def fill(table: Table, page_height: float) -> None:
        lines = [(c.rect.to_bounding_box().to_top_left_origin(page_height), c.text.strip()) for c in table.cluster.cells]
        rows = text_rows([(b.l, b.t, b.r, b.b, text) for b, text in lines if text])
        table.table_cells = [
            TableCell(
                bbox=BoundingBox(l=min(b[0] for b in row), t=min(b[1] for b in row), r=max(b[2] for b in row),
                                 b=max(b[3] for b in row), coord_origin=CoordOrigin.TOPLEFT),
                text=" ".join(b[4] for b in sorted(row)), start_row_offset_idx=k, end_row_offset_idx=k + 1,
                start_col_offset_idx=0, end_col_offset_idx=1,
            )
            for k, row in enumerate(rows)
        ]
        table.num_rows, table.num_cols = len(rows), min(1, len(rows))

    @staticmethod
    def stand_for(element) -> bool:
        """Whether a layout element is a table whose structure was not read."""
        return isinstance(element, Table) and not element.otsl_seq
