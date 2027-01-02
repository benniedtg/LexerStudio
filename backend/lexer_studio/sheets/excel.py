"""Excel files (.xlsx)."""

import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from copy import copy
from dataclasses import dataclass
from io import BytesIO
from math import ceil
from typing import Literal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from lexer_studio.sheets.book import Sheet, SheetBook
from lexer_studio.sheets.values import NumberReader


@dataclass(frozen=True)
class ExcelCell:
    row: int  # from 0, as in a parse
    col: int
    value: str | int | float | bool | None
    printed: str = ""  # how the value looks in the sheet, for the column's width
    format: str = "General"
    header: bool = False
    row_span: int = 1
    col_span: int = 1
    align: Literal["left", "right", "center"] | None = None  # None: as the program has it, by the value's type
    indent: int = 0

    @property
    def text(self) -> str:
        return self.printed or ("" if self.value is None else str(self.value))


class ExcelFile:
    """A workbook, made sheet by sheet. A text is always written as text: one that looks like a formula never runs."""

    MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    WIDEST, NARROWEST = 60, 18  # characters: a text longer than its column wraps
    SCREEN = 170  # characters that a screen shows side by side: long texts wrap sooner in a sheet of many columns
    FROZEN = 5  # header rows that stay in view; more would leave no room to scroll
    _LINE = 15  # points, the height of a row of one line
    _BOLD = Font(bold=True)
    _SHADE = PatternFill("solid", fgColor="EEF1F2")
    _EDGES = Border(*[Side(style="thin", color="C9D0D3")] * 4)  # a shade hides the sheet's own lines

    def __init__(self):
        self._book = Workbook()
        self._book.remove(self._book.active)
        self._book.properties.creator = "Lexer Studio"

    @classmethod
    def of_tables(cls, book: SheetBook) -> "ExcelFile":
        numbers = NumberReader(c.text for sheet in book.sheets for c in sheet.cells)
        file = cls()
        for sheet in book.sheets:
            file.add(sheet.name, cls._cells(sheet, numbers))
        return file

    @staticmethod
    def _cells(sheet: Sheet, numbers: NumberReader) -> Iterable[ExcelCell]:
        for c in sheet.cells:
            number = numbers.read(c.text)
            value, format_ = (c.text, "General") if number is None else (number.value, number.format)
            yield ExcelCell(
                c.row, c.col, value, c.text, format_, c.is_column_header, c.row_span, c.col_span, c.align, c.indent
            )

    def add(self, name: str, cells: Iterable[ExcelCell]) -> None:
        sheet = self._book.create_sheet(name)
        placed: dict[tuple[int, int], ExcelCell] = {}
        for c in cells:
            placed.setdefault((c.row, c.col), c)  # two cells in one place: a fault of the parse, which a file can't hold
        widths = self._widths(placed.values())
        for col, width in widths.items():
            sheet.column_dimensions[get_column_letter(col + 1)].width = width + 2
        for c in placed.values():
            self._write(sheet.cell(c.row + 1, c.col + 1), c, widths)
        self._merge(sheet, placed, widths)
        headers = min((c.row for c in placed.values() if not c.header), default=0)
        if 0 < headers <= self.FROZEN:
            sheet.freeze_panes = f"A{headers + 1}"

    def _write(self, at: Cell, c: ExcelCell, widths: dict[int, int]) -> None:
        if isinstance(c.value, str) and c.value:
            at.value = ILLEGAL_CHARACTERS_RE.sub("", c.value)
            at.data_type = "s"
        elif c.value != "":
            at.value = c.value
            at.number_format = c.format
        if c.header:
            at.font, at.fill, at.border = self._BOLD, self._SHADE, self._EDGES
        wrap = "\n" in c.text or self._length(c.text) > self._room(c, widths)
        at.alignment = Alignment(horizontal=c.align, vertical="top", wrap_text=wrap or None, indent=c.indent)

    def _merge(self, sheet: Worksheet, placed: dict[tuple[int, int], ExcelCell], widths: dict[int, int]) -> None:
        short = set()
        for c in placed.values():
            covered = [(r, k) for r in range(c.row, c.row + c.row_span) for k in range(c.col, c.col + c.col_span)]
            if len(covered) > 1:
                sheet.merge_cells(
                    start_row=c.row + 1, start_column=c.col + 1, end_row=c.row + c.row_span, end_column=c.col + c.col_span
                )
                for r, k in covered:  # written out although empty: some viewers draw a row's next cell in the place of a missing one
                    sheet.cell(r + 1, k + 1)._style = copy(sheet.cell(c.row + 1, c.col + 1)._style)
                if self._lines(c, widths) > c.row_span:
                    short.add(c.row)
        # Programs fit a row's height to its texts, but not to those of merged cells.
        for row in short:
            lines = max(self._lines(c, widths) - c.row_span + 1 for c in placed.values() if c.row == row)
            sheet.row_dimensions[row + 1].height = lines * self._LINE

    @classmethod
    def _widths(cls, cells: Iterable[ExcelCell]) -> dict[int, int]:
        """Each column's width in characters. A heading wraps rather than widen a column of short values."""
        widths: dict[int, int] = defaultdict(int)
        for c in cells:
            if c.col_span == 1:
                length = max(map(cls._length, c.text.splitlines()), default=0) + 2 * c.indent
                if c.header:
                    length = max(min(length, cls.NARROWEST), *map(cls._length, c.text.split() or [""]))
                widths[c.col] = max(widths[c.col], min(length, cls.WIDEST))
        widest = cls.WIDEST
        while widest > cls.NARROWEST and sum(min(width, widest) for width in widths.values()) > cls.SCREEN:
            widest -= 1
        return {col: min(width, widest) for col, width in widths.items()}

    @staticmethod
    def _room(c: ExcelCell, widths: dict[int, int]) -> int:
        """The characters that the columns under the cell have room for."""
        return max(sum(widths.get(k, 6) + 2 for k in range(c.col, c.col + c.col_span)) - 2 - 2 * c.indent, 1)

    @classmethod
    def _lines(cls, c: ExcelCell, widths: dict[int, int]) -> int:
        """How many lines the cell's text takes. Small letters are narrower than the digits that a width counts."""
        room = cls._room(c, widths)
        lengths = (cls._length(line) * (1 if line.isupper() else 0.85) for line in c.text.splitlines())
        return sum(max(ceil(length / room), 1) for length in lengths) or 1

    @staticmethod
    def _length(text: str) -> int:
        """In the width of a digit: a Chinese or Japanese character takes two."""
        return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)

    def data(self) -> bytes:
        out = BytesIO()
        self._book.save(out)
        return out.getvalue()
