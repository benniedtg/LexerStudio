"""Words split over two printed lines, filled-in blanks, stray marks, and tables with missing cells (docs/agentic-plan.md,
phases 3 and 4)."""

import io
from types import SimpleNamespace

import pytest
from PIL import Image

from lexer_studio.parse.vlm import _table_data
from lexer_studio.vlmparse import scan, words
from lexer_studio.vlmparse.agree import unbroken
from lexer_studio.vlmparse.blocks import Reader
from lexer_studio.vlmparse.regions import Region
from lexer_studio.vlmparse.tables import MAX_GRID, html_grid, plain_marks
from lexer_studio.vlmparse.words import Word


def region(text: str, kind: str = "text") -> Region:
    return Region(page=1, box=(0.1, 0.1, 0.5, 0.05), kind=kind, text=text, table=None, order=0, score=None, level=None)


@pytest.mark.parametrize(
    ("printed", "model", "text"),
    [
        (["the mo-", "tion is granted"], "the motion is granted", "the motion is granted"),
        (["the Mo-", "tion, as", "fi-", "nal."], "the Motion, as final.", "the Motion, as final."),
        (["a well-", "known rule"], "a well-known rule", "a well-known rule"),
        (["the WEMs-", "FEMs pair"], "the WEMsFEMs pair", "the WEMs-FEMs pair"),  # two words, whatever the model wrote
        (["re-", "sign, resign"], "re-sign, resign", "re-sign, resign"),
        (["INTRO-", "DUCTION"], "INTRODUCTION", "INTRODUCTION"),
        (["pages 10-", "12"], "pages 10-12", "pages 10-12"),
        (["one line"], "one line", "one line"),
    ],
)
def test_a_hyphen_that_only_ends_a_line_goes_where_the_model_has_none(printed, model, text):
    assert unbroken(printed, model) == text


def test_a_paragraph_with_split_words_is_the_pdfs_text_at_high(monkeypatch):
    monkeypatch.setattr(words, "lines_in", lambda native, box: ["The Court grants the mo-", "tion for a prelim-", "inary order."])
    monkeypatch.setattr(words, "chars_box", lambda native, box: None)
    block = Reader(1, "m", "r", object(), None).block(region("The Court grants the motion for a preliminary order."))
    assert (block.content, block.confidence) == ("The Court grants the motion for a preliminary order.", "high")


@pytest.mark.parametrize(
    ("model", "page"),
    [
        ("Dated:  $\\underline{\\text{February 18, 2026}}$", "Dated: February 18, 2026"),
        ("of  $\\underline{\\text{California}}$ , hereinafter", "of California, hereinafter"),
        ("shall be  $\\underline{1769}$ dollars", "shall be 1769 dollars"),
        ("the  $\\underline{7}$ day of  $\\underline{May 2029}$ .", "the 7 day of May 2029."),
        ("the vector $\\underline{x}$ and $\\underline{\\mathbf{v}}$", "the vector $\\underline{x}$ and $\\underline{\\mathbf{v}}$"),
    ],
)
def test_a_filled_in_blank_is_its_words(model, page):
    assert plain_marks(model) == page


def test_leftover_marks_are_no_text_but_a_check_mark_is():
    def spotted(text: str, top: float) -> Word:
        box = (0.4, top, 0.5, top + 0.01)
        return Word(text, box, 0, round(top * 100), box)

    reader = Reader(1, "m", "r", None, [spotted("- -", 0.9), spotted("☒", 0.5), spotted("B 2", 0.2)])
    assert [b.content for b in reader.loose_blocks([], [])] == ["B 2", "☒"]


def grid(markup: str) -> list[list[str | None]]:
    data = html_grid(markup)
    rows = [[None] * data.num_cols for _ in range(data.num_rows)]
    for c in data.table_cells:
        rows[c.start_row_offset_idx][c.start_col_offset_idx] = c.text
    return rows


def test_a_table_with_a_short_row_keeps_its_grid():
    markup = "<table><tr><th>Item</th><th>Qty</th><th>Price</th></tr><tr><td>Nails</td><td>4</td></tr><tr><td>Glue</td><td>1</td><td>2.50</td></tr></table>"
    assert _table_data(markup) is None  # Standard's reader stays strict
    assert grid(markup) == [["Item", "Qty", "Price"], ["Nails", "4", ""], ["Glue", "1", "2.50"]]
    assert [c.text for c in html_grid(markup).table_cells if c.column_header] == ["Item", "Qty", "Price"]


def test_merged_cells_that_overlap_or_leave_the_table_are_cut():
    markup = '<table><tr><td>a</td><td rowspan="2">b</td></tr><tr><td colspan="2">c</td></tr><tr><td rowspan="5">d</td><td>e</td></tr></table>'
    assert grid(markup) == [["a", "b"], ["c", None], ["d", "e"]]


@pytest.mark.parametrize("markup", ["", "no table", "<table></table>", f'<table><tr><td colspan="{MAX_GRID + 1}">a</td></tr><tr><td>b</td></tr></table>',
                                    "<table><tr><td>a</td></tr></table><table><tr><td>b</td></tr></table>"])
def test_what_is_not_one_table_has_no_grid(markup):
    assert html_grid(markup) is None


def test_a_word_the_ocr_puts_past_its_own_line_is_placed_on_the_line(monkeypatch):
    """A signature read as letters: their boxes ran off the page, so they came back as text beside the signature."""
    def corners(left, top, right, bottom):
        return [(left, top), (right, top), (right, bottom), (left, bottom)]

    line = [("lb", 0.9, corners(81, 39, 88, 47)), ("sald", 0.6, corners(88, 38, 132, 47)), ("Ann", 0.9, corners(60, 40, 70, 48))]
    result = SimpleNamespace(word_results=[line], boxes=[corners(57, 39, 81, 48)])
    monkeypatch.setattr(scan, "_reader", lambda: lambda pixels, **_: result)
    png = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(png, "PNG")
    boxes = {w.text: w.box for w in scan.scan_words(png.getvalue())}
    assert boxes == {"lb": (0.57, 0.39, 0.81, 0.48), "sald": (0.57, 0.39, 0.81, 0.48), "Ann": (0.6, 0.4, 0.7, 0.48)}
