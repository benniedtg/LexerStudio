"""How a sheet looks: the side a cell's text stands on, how far in a row's label begins, how far a merged cell reaches."""

import re
from collections import defaultdict
from typing import Literal

from lexer_studio.schema import Block, TableCell


class SheetCell(TableCell):
    align: Literal["left", "right", "center"] = "left"
    indent: int = 0  # steps


class Looks:
    """Gives a sheet's cells the looks that the table has on the page, as far as the parse tells."""

    _NOTHING = re.compile(r"[\W_]*|n\.?/?a\.?|n\.?d\.?", re.IGNORECASE)  # a dash, or "N/A": no sign of what the column holds
    # Begins with a digit, a unit or a currency before it at most: "USD 40", and not the code "rs1052501".
    _STARTS = re.compile(r"[\W_]*(?:[^\W\d_]{1,3}[\s$€£¥.]+)?[\W_]*\d")
    _STEP = 0.005  # of the page's width: labels whose left edges differ by less begin at one place
    _LEVELS = 5

    @classmethod
    def align(cls, cells: list[SheetCell]) -> None:
        """A column of figures stands on the right with its heading, every other on the left; a heading over several columns
        stands in their middle."""
        columns: dict[int, list[bool]] = defaultdict(list)
        valued = {c.row for c in cells if c.col and c.text.strip()}  # a row with a label alone is a title inside the table
        for c in cells:
            if c.col_span == 1 and not c.is_column_header and c.row in valued and not cls._NOTHING.fullmatch(c.text.strip()):
                columns[c.col].append(cls._figure(c.text))
        # Values beside the figures may be words ("trace", "<LOQ"); the first column holds the labels.
        figures = {col for col, found in columns.items() if sum(found) * (3 if col else 2) > len(found)}
        for c in cells:
            if c.col_span == 1:
                c.align = "right" if c.col in figures and c.row in valued else "left"
            elif c.is_column_header and c.col:
                c.align = "center"
            elif cls._figure(c.text) and not re.search(r"[^\W\d_]", c.text):
                c.align = "right"
            if c.align != "left":
                c.indent = 0

    @staticmethod
    def spans(cells: list[SheetCell]) -> None:
        """Ends each merged cell before the next cell that it would lie over: a grid has one cell in a place."""
        taken = {(c.row, c.col) for c in cells}
        for c in cells:
            if c.row_span == c.col_span == 1:
                continue
            end = c.col + c.col_span
            c.col_span = next((col for col in range(c.col + 1, end) if (c.row, col) in taken), end) - c.col
            columns, end = range(c.col, c.col + c.col_span), c.row + c.row_span
            c.row_span = next((r for r in range(c.row + 1, end) if any((r, col) in taken for col in columns)), end) - c.row
            taken |= {(r, col) for r in range(c.row, c.row + c.row_span) for col in columns}

    @classmethod
    def _figure(cls, text: str) -> bool:
        """At least half of its letters and digits are digits: "(3.78)", "0.22 (0.12 to 0.32)", "62,8%"."""
        marks = [ch for ch in text if ch.isalnum()]
        return cls._STARTS.match(text) is not None and sum(ch.isdigit() for ch in marks) * 2 >= len(marks)

    @classmethod
    def indents(cls, block: Block) -> dict[int, int]:
        """The steps that the labels in the table's first column are set in, by their row.

        Labels under a label share their left edge, while in a centred column nearly each begins at a place of its own: those
        are no steps, and neither is a column whose first label isn't the one furthest out.
        """
        labels = sorted(
            (c.row, c.bbox.left) for c in block.cells if c.col == 0 and not c.is_column_header and c.bbox and c.text.strip()
        )
        edges: list[float] = []  # where each step begins
        last = None
        for left in sorted(left for _, left in labels):
            if last is None or left - last > cls._STEP:
                edges.append(left)
            last = left
        if not 1 < len(edges) <= min(cls._LEVELS, len(labels) // 2):
            return {}
        steps = {row: sum(left >= edge for edge in edges) - 1 for row, left in labels}
        return steps if steps[labels[0][0]] == 0 else {}
