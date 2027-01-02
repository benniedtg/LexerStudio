"""The rule-based reader (lexer_studio/fastmode): words, reading order, text grid and what it says about pages it
cannot read. The PDFs are the generated fixtures, or drawn here."""

import io
import re

import pypdfium2 as pdfium
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics, ttfonts
from reportlab.pdfgen.canvas import Canvas

from lexer_studio.errors import ErrorCode, ProcessingError
from lexer_studio.fastmode.blocks import Blocks
from lexer_studio.fastmode.grid import Grid
from lexer_studio.fastmode.parser import FastParser
from lexer_studio.fastmode.piece import Line, Piece
from lexer_studio.fastmode.reader import PageReader
from lexer_studio.parse import ingest
from tests.fixtures.make_fixtures import OUT, ground_truth

GT = ground_truth()
EDGE = 0.01  # of the page


def _read(data: bytes):
    """(pages, blocks, spatial) of a PDF."""
    pages = FastParser.read(ingest.open_pdf(data))
    return pages, *FastParser.arrange(pages)


def _fixture(name: str):
    return _read((OUT / name).read_bytes())


def _draw(paint, size=letter) -> bytes:
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=size)
    paint(canvas)
    canvas.save()
    return out.getvalue()


def _words(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _contents(blocks, *types) -> list[str]:
    return [b.content for b in blocks if not types or b.type in types]


# --- words, order and boxes against the fixtures' truth --------------------------------------------------------------


@pytest.mark.parametrize("name", ["digital.pdf", "overprint.pdf", "rotated.pdf", "sideways.pdf"])
def test_every_text_is_read_once_in_order_and_in_place(name):
    pages, blocks, _ = _fixture(name)
    for page, truth in zip(pages, GT[name]["pages"], strict=True):
        found = [b for b in blocks if b.bbox.page == page.number]
        assert page.rotation == truth["rotation"]
        # The truth keeps a list's bullets; the blocks leave them to Markdown.
        assert _words(" ".join(_contents(found))) == _words(" ".join(b["text"] for b in truth["boxes"]))
        for want in truth["boxes"]:
            block = next(b for b in found if _words(b.content) == _words(want["text"]))
            left, top, right, bottom = want["bbox"]
            box = block.bbox
            assert box.left == pytest.approx(left, abs=0.03)  # a list item's box starts at its text or its bullet
            assert box.top == pytest.approx(top, abs=EDGE)
            assert box.left + box.width == pytest.approx(right, abs=EDGE)
            assert box.top + box.height == pytest.approx(bottom, abs=EDGE)


def test_digital_block_types_and_levels():
    _, blocks, _ = _fixture("digital.pdf")
    assert _contents(blocks, "Title") == ["Northwind Logistics Annual Operations Report 2026"]
    assert [(b.content, b.level) for b in blocks if b.type == "Section Header"] == [
        ("1. Executive Summary", 1), ("2. Regional Performance", 1), ("2.1 Key Initiatives", 2), ("3. Outlook", 1),
        ("3.1 Risks", 2), ("4. Conclusion", 1),
    ]
    assert len(_contents(blocks, "List Item")) == 3
    assert _contents(blocks, "Footer") == ["Page 1 of 2", "Page 2 of 2"]
    assert [b.id for b in blocks if b.bbox.page == 2][:2] == ["p2-b1", "p2-b2"]


def test_a_table_printed_sideways_is_laid_out_upright():
    _, _, spatial = _fixture("rotated_tables.pdf")
    rows = [line for line in spatial[0].split("\n") if line.strip().startswith(("SES1", "EL2", "APS2", "TOTAL"))]
    assert rows[2].split() == ["APS2", "11", "13", "1", "1,252", "44", "–", "1,321"]
    assert len({len(row) for row in rows}) == 1  # the last column lines up on the right


# --- pages it cannot read --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["scanned.pdf", "broken_text.pdf", "rotated_scans.pdf"])
def test_a_document_without_readable_text_is_refused(name, tmp_path):
    with pytest.raises(ProcessingError) as error:
        FastParser(tmp_path, document_id="d", job_id="j").parse((OUT / name).read_bytes(), ingest.PDF)
    assert error.value.code == ErrorCode.NO_TEXT


def test_a_picture_is_refused(tmp_path):
    with pytest.raises(ProcessingError) as error:
        FastParser(tmp_path, document_id="d", job_id="j").parse((OUT / "scanned.png").read_bytes(), "image/png")
    assert error.value.code == ErrorCode.NO_TEXT


def test_a_scanned_page_among_others_is_reported(tmp_path):
    source = pdfium.PdfDocument(OUT / "digital.pdf")
    source.import_pages(pdfium.PdfDocument(OUT / "scanned.pdf"), [0])
    data = io.BytesIO()
    source.save(data)
    result = FastParser(tmp_path, document_id="d", job_id="j").parse(data.getvalue(), ingest.PDF)
    assert result.status == "partial"
    assert [p.error and p.error.code for p in result.pages] == [None, None, "no_text"]
    assert [p.text_source for p in result.pages] == ["native", "native", "none"]
    assert result.pages[2].text is None


def test_blank_and_short_pages_are_not_problems():
    def paint(c):
        c.showPage()
        c.drawString(72, 700, "Part 2")
        c.showPage()

    pages, blocks, spatial = _read(_draw(paint))
    assert [p.problem for p in pages] == [None, None]
    assert spatial == ["", "Part 2"] and len(blocks) == 1


def test_a_right_to_left_page_is_reported():
    page = pdfium.PdfDocument(_draw(lambda c: c.drawString(72, 700, "placeholder")))[0]
    hebrew = Piece("\u05e9\u05dc\u05d5\u05dd " * 8, 0, 0, 100, 10)

    class One:
        pieces = [hebrew]

    assert PageReader(page.pdf)._problem([One], page, 1.0) == PageReader.RIGHT_TO_LEFT


# --- layout ----------------------------------------------------------------------------------------------------------


def test_side_by_side_boxes_are_read_one_after_the_other():
    left = ["Order number: 4417", "Order date: 12 March", "Deliver by: 3 April", "Terms: 30 days"]
    right = ["BUYER", "Quillon Logistics Ltd", "201 Quarry Road", "Balmain NSW 2041"]

    def paint(c):
        for k, text in enumerate(left):
            c.drawString(72, 700 - 18 * k, text)
        for k, text in enumerate(right):
            c.drawString(340, 694 - 14 * k, text)

    _, blocks, spatial = _read(_draw(paint))
    assert _words(" ".join(_contents(blocks))) == _words(" ".join(left + right))
    assert re.search(r"Order number: 4417 {5,}BUYER", spatial[0])  # the grid keeps them beside each other


def _table(c, rows, xs, right=(), pitch=16, top=700):
    for k, row in enumerate(rows):
        for n, (x, text) in enumerate(zip(xs, row)):
            (c.drawRightString if n in right else c.drawString)(x, top - pitch * k, text)


def test_a_wide_text_table_is_not_cut_into_columns():
    rows = [["Provider", "Phone", "Address", "Specialties"]] + [
        [f"Dr Marguerite Abernethy {k}", "(02) 5550 9042", f"{k} Harbour Drive, Kingston ACT", "Rheumatology, Neurology"]
        for k in range(1, 9)
    ]

    def paint(c):
        c.setFont("Helvetica", 10)
        _table(c, rows, (40, 190, 290, 460))

    _, blocks, spatial = _read(_draw(paint))
    lines = spatial[0].split("\n")
    assert [re.split(r" {2,}", line.strip()) for line in lines] == rows
    assert len(blocks) == 1 and blocks[0].content.count("\n") == 8


def test_a_wrapped_cell_stays_in_its_table():
    def paint(c):
        _table(c, [["Description", "Qty", "Amount"], ["Steel shelving unit, boxed in lots", "4", "1,200.00"]],
               (72, 380, 480), right=(1, 2), pitch=13)
        c.drawString(72, 674, "of ten, to the agreed plan")
        _table(c, [["Pallet racking bay", "12", "310.50"]], (72, 380, 480), right=(1, 2), top=661)

    _, blocks, _ = _read(_draw(paint))
    assert len(blocks) == 1
    assert [line.split("  ")[0] for line in blocks[0].content.split("\n")] == [
        "Description", "Steel shelving unit, boxed in lots", "of ten, to the agreed plan", "Pallet racking bay",
    ]


def test_numbers_line_up_on_the_right():
    rows = [["Subtotal", "6,006.76"], ["GST", "570.64"], ["Total", "6,577.40"]]
    _, _, spatial = _read(_draw(lambda c: _table(c, rows, (72, 300), right=(1,))))
    assert len({len(line) for line in spatial[0].split("\n")}) == 1


def test_texts_printed_over_each_other_do_not_widen_the_grid():
    """Two texts on one place in two orders: each would push the other's shared edge right, for ever."""
    lines = [
        Line([Piece("aaaaaaaa", 10, 0, 60, 10, 10), Piece("bbbbbbbb", 12, 0, 40, 10, 10)]),
        Line([Piece("cccccccc", 10, 20, 40, 30, 10), Piece("dddddddd", 12, 20, 60, 30, 10)]),
        Line([Piece("e", 10, 40, 60, 50, 10), Piece("f", 40, 40, 60, 50, 10)]),
    ]
    assert max(map(len, Grid(5).rows(lines))) <= 40


# --- paragraphs ------------------------------------------------------------------------------------------------------

PROSE = [
    "The depot team logs every van check before the first route of the day, and a missed one is",
    "reported to the shift lead, who holds the van until the check is done and has been signed for",
    "by both of them. The results are kept for twelve months and are reviewed once in every quarter",
    "by the operations group.",
]


@pytest.mark.parametrize("pitch", [13, 28], ids=["single", "double"])
def test_a_paragraph_is_one_block_whatever_its_line_spacing(pitch):
    def paint(c):
        for k, text in enumerate(PROSE):
            c.drawString(72, 700 - pitch * k, text)
        c.drawString(72, 700 - pitch * 5.5, "A second paragraph stands further below.")

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks) == [" ".join(PROSE), "A second paragraph stands further below."]


def test_a_line_with_its_words_pushed_apart_stays_in_its_paragraph():
    """As a justified line prints them; cells stand further apart, and rows under each other are a table."""
    def paint(c):
        c.setFont("Helvetica", 10)
        c.drawString(72, 700, "Each layer of the encoder has two parts that are the same for all.")
        c.drawString(72, 688, "Encoder:")
        c.drawString(130, 688, "the first part reads the words that stand around it, and")
        c.drawString(72, 676, "the second part works on every one of the words by itself.")
        _table(c, [["First part", "12"], ["Second part", "30"]], [72, 138], top=640)

    _, blocks, _ = _read(_draw(paint))
    assert len(blocks) == 2, _contents(blocks)
    assert "for all. Encoder: the first part reads the words that stand around it, and the second" in blocks[0].content
    assert [line.split() for line in blocks[1].content.split("\n")] == [["First", "part", "12"], ["Second", "part", "30"]]


def test_a_word_cut_at_the_line_end_is_made_whole():
    assert Blocks.joined(["The interpre-", "tation of a state-of-the-", "art method"]) == (
        "The interpretation of a state-of-the-art method"
    )
    assert Blocks.joined(["pages 10-", "12"]) == "pages 10- 12"


def test_headings_at_the_top_of_pages_are_not_running_headers():
    def paint(c):
        for number in range(1, 7):
            c.setFont("Helvetica-Bold", 18)
            c.drawString(72, 735, f"Topic {chr(64 + number)} explained")
            c.setFont("Helvetica", 11)
            for k, text in enumerate(PROSE):
                c.drawString(72, 700 - 13 * k, text)
            c.drawString(72, 30, "Depot handbook")
            c.drawRightString(540, 30, str(number))
            c.showPage()

    _, blocks, _ = _read(_draw(paint))
    assert len(_contents(blocks, "Section Header", "Title")) == 6
    assert _contents(blocks, "Header") == []
    assert _contents(blocks, "Footer") == [t for n in range(1, 7) for t in ("Depot handbook", str(n))]


def test_a_header_whose_lines_change_with_the_section_is_one_header():
    """As Acts print it: some of its lines come back, the others are new on the page."""
    def paint(c):
        for number, division in enumerate(["Objects", "Definitions", "Planning", "Audit"], 1):
            for k, text in enumerate(["Chapter 2 Entities", f"Division {number} {division}"]):
                c.drawString(72, 760 - 13 * k, text)
            for k, text in enumerate(PROSE):
                c.drawString(72, 700 - 13 * k, text)
            c.showPage()

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks, "Header")[:2] == ["Chapter 2 Entities", "Division 1 Objects"]
    assert len(_contents(blocks, "Header")) == 8


def test_a_line_larger_than_the_text_is_a_footer_when_its_very_words_come_back():
    def paint(c):
        for number in range(1, 5):
            c.setFont("Helvetica", 16)
            c.drawString(72, 740, f"Chapter {number}")
            c.setFont("Helvetica", 9)
            for k, text in enumerate(PROSE):
                c.drawString(72, 700 - 13 * k, text)
            c.setFont("Helvetica", 12)
            c.drawString(72, 30, "Source: DEPOT INC., 10-Q, 5/20/2014")
            c.showPage()

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks, "Title", "Section Header") == [f"Chapter {n}" for n in range(1, 5)]
    assert _contents(blocks, "Footer") == ["Source: DEPOT INC., 10-Q, 5/20/2014"] * 4


def test_a_table_header_repeated_on_every_page_stays_in_the_text():
    def paint(c):
        for number in range(1, 5):
            c.drawString(72, 765, f"Tax invoice TX85618, page {number}")
            _table(c, [["Description", "Amount"], [f"Item {number}", "10.00"], ["Freight", "5.00"]], (72, 400), top=735)
            c.showPage()

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks, "Header") == [f"Tax invoice TX85618, page {n}" for n in range(1, 5)]
    assert sum(b.content.startswith("Description") for b in blocks) == 4


def test_a_line_that_stands_once_at_the_top_of_a_page_stays_in_the_text():
    """Set off from the text at the same height on every page, but never the same words: titles and body lines."""
    firsts = ["4. Duties of Company.", "SCHEDULE A", "List Pricing for Technology shall be as follows:", "11. Notices."]

    def paint(c):
        for number, first in enumerate(firsts, 1):
            c.setFont("Helvetica" if first.startswith("List") else "Helvetica-Bold", 11)
            c.drawString(72, 720, first)
            c.setFont("Helvetica", 11)
            for k, text in enumerate(PROSE):
                c.drawString(72, 690 - 13 * k, text)
            c.drawString(72, 30, f"Page {number}")
            c.showPage()

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks, "Header") == []
    assert [c for c in _contents(blocks) if c in firsts] == firsts
    assert "SCHEDULE A" in _contents(blocks, "Section Header", "Title")
    assert _contents(blocks, "Footer") == [f"Page {n}" for n in range(1, 5)]


def _printed(*paragraphs: list[str], bold: str = "-") -> list:
    """The blocks of a page with these paragraphs; the lines that match `bold` are."""
    def paint(c):
        y = 740
        for lines in paragraphs:
            for text in lines:
                c.setFont("Helvetica-Bold" if re.match(bold, text) else "Helvetica", 11)
                c.drawString(72, y, text)
                y -= 13
            y -= 13

    return _read(_draw(paint))[1]


@pytest.mark.parametrize("bold", [r"\d", "-"])
def test_numbered_titles_that_look_the_same_are_headings(bold):
    blocks = _printed(
        ["4. Duties of Company."], PROSE, ["5. Annual Quota."], ["(a) The first year."], ["6. Territory."], PROSE,
        ["7. Notices. A section whose title runs into its text is not one of them."], ["8. Term."], PROSE, bold=bold,
    )
    assert [(b.content, b.level) for b in blocks if b.type == "Section Header"] == [
        ("4. Duties of Company.", 1), ("5. Annual Quota.", 1), ("6. Territory.", 1), ("8. Term.", 1),
    ]


@pytest.mark.parametrize("bold", [".", "-"])
@pytest.mark.parametrize("paragraphs", [
    [["1. Apples."], ["2. Pears."], ["3. Plums."]],
    [["1. Apples."], ["2. Pears that were picked in the week before the", "market, and are kept cold."], ["3. Plums."]],
    [["5. Bring the signed form."], PROSE],  # the only one
])
def test_numbered_lines_without_that_evidence_stay_list_items(paragraphs, bold):
    found = _contents(_printed(*paragraphs, bold=bold), "List Item")
    assert found == [" ".join(lines) for lines in paragraphs if lines is not PROSE]


def test_a_bookmark_makes_a_numbered_line_a_heading():
    def paint(c):
        c.setFont("Helvetica", 11)
        c.drawString(72, 720, "5. Annual Quota.")
        c.bookmarkPage("quota")
        c.addOutlineEntry("5. Annual Quota", "quota", 0)
        c.drawString(72, 694, "6. Bring the signed form.")
        for k, text in enumerate(PROSE):
            c.drawString(72, 668 - 13 * k, text)

    _, blocks, _ = _read(_draw(paint))
    assert [b.content for b in blocks if b.type in ("Title", "Section Header")] == ["5. Annual Quota."]
    assert _contents(blocks, "List Item") == ["6. Bring the signed form."]


@pytest.mark.parametrize("font", ["Helvetica", "Helvetica-Bold"])
def test_a_clause_in_capitals_is_one_paragraph(font):
    clause = (
        "16.4 SOME STATES AND/OR COUNTRIES DO NOT ALLOW THE EXCLUSION OF IMPLIED WARRANTIES, SO THE ABOVE MAY NOT "
        "APPLY TO YOU. THIS WARRANTY GIVES YOU SPECIFIC LEGAL RIGHTS."
    )

    def paint(c):
        c.setFont("Helvetica-Bold", 11)
        c.drawString(250, 740, "SCHEDULE A")
        c.setFont(font, 11)
        for k, text in enumerate(simpleSplit(clause, font, 11, 450)):
            c.drawString(90 if k else 72, 700 - 13 * k, text)
        c.setFont("Helvetica", 11)
        for k, text in enumerate(PROSE):
            c.drawString(72, 620 - 13 * k, text)

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks, "Title", "Section Header") == ["SCHEDULE A"]
    assert clause in _contents(blocks, "Text")


def test_numbered_headings_without_bold():
    def paint(c):
        for k, text in enumerate(["2.1 MODEL ARCHITECTURE", "S7.2 is the section that the reviewers asked about most"]):
            c.drawString(72, 700 - 40 * k, text)
        for k, text in enumerate(PROSE):
            c.drawString(72, 600 - 13 * k, text)

    _, blocks, _ = _read(_draw(paint))
    assert [(b.content, b.level) for b in blocks if b.type == "Section Header"] == [("2.1 MODEL ARCHITECTURE", 2)]


def test_a_bold_opening_does_not_make_a_heading():
    def paint(c):
        c.setFont("Helvetica-Bold", 11)
        c.drawString(72, 700, "Notice.")
        c.setFont("Helvetica", 11)
        c.drawString(72 + c.stringWidth("Notice. ", "Helvetica-Bold", 11), 700, "Vans leave at six")
        for k, text in enumerate(PROSE):
            c.drawString(72, 660 - 13 * k, text)

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks, "Section Header", "Title") == []


# --- what a PDF holds besides plain characters -----------------------------------------------------------------------


def test_filled_in_form_fields_are_read():
    def paint(c):
        c.drawString(72, 700, "Name of applicant:")
        c.acroForm.textfield(name="name", value="Quillon Logistics", x=220, y=690, width=200, height=22)

    _, _, spatial = _read(_draw(paint))
    assert re.fullmatch(r"Name of applicant: {2,}Quillon Logistics", spatial[0])


def test_a_slanted_watermark_does_not_mix_with_the_text():
    def paint(c):
        for k, text in enumerate(PROSE):
            c.drawString(72, 700 - 13 * k, text)
        c.translate(200, 600)
        c.rotate(45)
        c.setFont("Helvetica", 60)
        c.drawString(0, 0, "DRAFT")

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks) == [" ".join(PROSE), "DRAFT"]


# --- the whole parser ------------------------------------------------------------------------------------------------


def test_the_result_has_what_a_parse_leaves(tmp_path):
    data = (OUT / "rotated.pdf").read_bytes()
    response = FastParser(tmp_path, document_id="doc_1", job_id="job_1").parse(data, ingest.PDF)
    assert (response.document_id, response.job_id, response.status) == ("doc_1", "job_1", "succeeded")
    assert response.usage.num_pages == len(response.pages)
    assert all(p.text for p in response.pages) and "Northwind" in response.pages[0].text
    assert (response.processing.mode, [p.stage for p in response.processing.passes]) == ("fast", ["text"])
    assert len(list((tmp_path / "pages").glob("*.webp"))) == response.usage.num_pages
    normalized = pdfium.PdfDocument(tmp_path / "normalized.pdf")
    assert [p.get_rotation() for p in normalized] == [p.rotation for p in response.pages]
    assert response.result.chunks[0].content.startswith("# Northwind Logistics Annual Operations Report 2026")


def test_a_spread_gives_its_pages(tmp_path):
    result = FastParser(tmp_path, document_id="d", job_id="j").parse((OUT / "spread.pdf").read_bytes(), ingest.PDF)
    pages = result.pages
    assert len(pages) > len({p.original_page for p in pages})
    assert all(b.bbox.original_page == pages[b.bbox.page - 1].original_page for b in result.result.chunks[0].blocks)


@pytest.mark.parametrize("name, code", [("encrypted.pdf", ErrorCode.ENCRYPTED), ("notpdf.pdf", ErrorCode.CORRUPT)])
def test_files_that_do_not_open(name, code, tmp_path):
    with pytest.raises(ProcessingError) as error:
        FastParser(tmp_path, document_id="d", job_id="j").parse((OUT / name).read_bytes(), ingest.PDF)
    assert error.value.code == code


@pytest.mark.parametrize("mark", ["\uf0b7", "\uf0a7", "\uf0d8", "\uf0fc", "\uf076"])
def test_words_own_bullets_start_list_items(monkeypatch, mark):
    """Word prints a bullet from a symbol font, so the PDF says a private character where another program's says "•".
    Its second-level bullet is the letter "o"."""
    to_unicode = ttfonts.makeToUnicodeCMap
    monkeypatch.setattr(ttfonts, "makeToUnicodeCMap", lambda name, subset: to_unicode(
        name, [ord(mark) if code == ord("•") else code for code in subset]))
    pdfmetrics.registerFont(ttfonts.TTFont("Vera", "Vera.ttf"))

    def paint(canvas):
        canvas.setFont("Vera", 11)
        for k, (left, bullet, text) in enumerate([
            (72, "", "In my current role I have done the following:"),
            (90, "•", "Led a team of six that moved the order system to a new"),
            (90, "", "platform"),
            (90, "•", "Python, SQL and Excel"),
            (126, "o", "Wrote the queries and the checks"),
            (126, "o", "Presented the results each Monday"),
        ]):
            canvas.drawString(left, 700 - 14 * k, bullet)
            canvas.drawString(left + 18 if left > 72 else left, 700 - 14 * k, text)

    _, blocks, _ = _read(_draw(paint))
    assert [(b.type, b.content) for b in blocks] == [
        ("Text", "In my current role I have done the following:"),
        ("List Item", "Led a team of six that moved the order system to a new platform"),
        ("List Item", "Python, SQL and Excel"),
        ("List Item", "Wrote the queries and the checks"),
        ("List Item", "Presented the results each Monday"),
    ]


def test_a_bold_bullet_is_a_list_item_and_not_a_heading():
    lines = [
        ("Helvetica", 72, "I have worked with the people below for the whole of the last three years in two offices, and"),
        ("Helvetica", 72, "each of them has agreed to be asked about my work there."),
        ("Helvetica-Bold", 72, "Skills"),
        ("Helvetica-Bold", 90, "• Forecasting"),
        ("Helvetica-Bold", 90, "• Power BI, with reports for"),
        ("Helvetica-Bold", 98, "forty branches"),
        ("Helvetica-Bold", 72, "Education"),
        ("Helvetica", 72, "Bachelor of Commerce, 2020"),
    ]

    def paint(canvas):
        for k, (font, left, text) in enumerate(lines):
            canvas.setFont(font, 11)
            canvas.drawString(left, 700 - 14 * k, text)

    _, blocks, _ = _read(_draw(paint))
    assert _contents(blocks, "Title", "Section Header") == ["Skills", "Education"]
    assert _contents(blocks, "List Item") == ["Forecasting", "Power BI, with reports for forty branches"]


def test_a_letter_o_in_the_text_is_no_bullet():
    def paint(canvas):
        canvas.drawString(72, 700, "O relatório descreve o trabalho feito durante todo")
        canvas.drawString(72, 686, "o ano de 2026 em três cidades.")
        canvas.drawString(72, 600, "o")

    _, blocks, _ = _read(_draw(paint))
    assert [(b.type, b.content) for b in blocks] == [
        ("Text", "O relatório descreve o trabalho feito durante todo o ano de 2026 em três cidades."), ("Text", "o"),
    ]
