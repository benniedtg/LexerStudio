"""Words read from a page's characters by position. Word's default font, Aptos, has a space 0.2 em wide: narrower than
the gap that otherwise ends a word, so whole paragraphs ran together ("Partnerwithbusiness"), and its "ff" is one glyph
that pdfium reads as two characters in one place, of which the second was taken for overprint ("staf")."""

import pypdfium2 as pdfium
import pytest

from lexer_studio.parse.sideways import WORD_GAP, _page_chars, _text
from lexer_studio.vlmparse import words
from lexer_studio.vlmparse.blocks import Reader
from lexer_studio.vlmparse.regions import Region

PAGE = (0.0, 0.0, 1.0, 1.0)


def _pdf(path, content: str, other: str = "space") -> pdfium.PdfDocument:
    """A page in Helvetica with a 0.2 em space, where \\001 is the ff ligature and \\002 the glyph named `other`."""
    widths = [556] * 256
    widths[1], widths[2], widths[32], widths[87] = 600, 200, 200, 800  # W is drawn wider than this: 0.94 em
    font = (f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /FirstChar 0 /LastChar 255 /Widths {widths} "
            f"/Encoding << /BaseEncoding /WinAnsiEncoding /Differences [1 /ff /{other}] >> >>").replace(",", "")
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 4 0 R >> >> >>",
        font,
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
    ]
    out, offsets = "%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("latin-1"))
    return pdfium.PdfDocument(path)


def _show(*lines: str, x: float = 72, y: float = 700) -> str:
    return "BT /F1 10 Tf 12 TL " + f"{x} {y} Td " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"


BULLET = ("\\225 Partner with business subject matter experts ", "and sta\\001 across Council")


@pytest.fixture
def bullet(tmp_path):
    return _pdf(tmp_path / "bullet.pdf", _show(*BULLET))


def test_a_narrow_printed_space_ends_a_word(bullet):
    page = words.native_page(bullet, 1)
    assert words.lines_in(page, PAGE) == ["• Partner with business subject matter experts", "and staff across Council"]
    assert [w.text for w in words.words_in(page, PAGE)] == (
        "• Partner with business subject matter experts and staff across Council".split())
    assert _text(_page_chars(bullet, 1)[0]) == "• Partner with business subject matter experts and staff across Council"


def test_a_list_item_whose_bullet_the_model_leaves_out_keeps_its_spaces(bullet):
    region = Region(page=1, box=(0.1, 0.1, 0.8, 0.05), kind="text", table=None, order=0, score=None, level=None,
                    text="Partner with business subject matter experts and staff across Council")
    block = Reader(1, "m", "r", words.native_page(bullet, 1), None).block(region)
    assert block.type == "List Item"  # the page prints the bullet; Markdown writes its own
    assert block.content == "Partner with business subject matter experts and staff across Council"
    assert block.confidence == "high"


@pytest.mark.parametrize("turn", ["0 1 -1 0 300 100", "-1 0 0 -1 500 500", "0 -1 1 0 300 700"])
def test_a_printed_space_ends_a_word_in_text_that_runs_another_way(tmp_path, turn):
    pdf = _pdf(tmp_path / "turned.pdf", f"q {turn} cm {_show('Partner with business and sta\\001 across', x=0, y=0)} Q")
    assert words.lines_in(words.native_page(pdf, 1), PAGE) == ["Partner with business and staff across"]


def test_a_ligature_drawn_twice_in_place_is_read_once(tmp_path):
    line = "sta\\001 across Council"
    pdf = _pdf(tmp_path / "twice.pdf", _show(line) + " " + _show(line, x=72.3))
    assert _text(_page_chars(pdf, 1)[0]) == "staff across Council"


def test_a_space_that_starts_a_run_stored_out_of_order_ends_the_word_before_it(tmp_path):
    pdf = _pdf(tmp_path / "runs.pdf", "BT /F1 10 Tf 1 0 0 1 107.36 700 Tm (th) Tj 1 0 0 1 94.24 700 Tm ( wi) Tj "
                                      "1 0 0 1 72 700 Tm (Part) Tj ET")
    assert _text(_page_chars(pdf, 1)[0]) == "Part with"


@pytest.mark.parametrize(
    ("size", "gap", "read"),
    [(10, 2.2, "Partner w"), (5, 0.7, "Partnerw")],
    ids=["a word's gap", "the gap a subscript leaves"],
)
def test_a_space_pdfium_adds_ends_a_word_only_where_the_runs_lie_apart(tmp_path, size, gap, read):
    """No space in the file. The last letter before the gap is set in `size`."""
    end = 72 + 6 * 5.56
    pdf = _pdf(tmp_path / "apart.pdf", f"{_show('Partne')} BT /F1 {size} Tf {end} 699 Td (r) Tj ET "
                                       f"BT /F1 10 Tf {end + size * 0.556 + gap} 700 Td (w) Tj ET")
    page = pdf[0].get_textpage()
    assert "r w" in page.get_text_range()  # pdfium adds one in both
    before, after = page.get_charbox(6, loose=True), page.get_charbox(8, loose=True)
    assert after[0] - before[2] < WORD_GAP * (after[3] - after[1])  # too narrow a gap to end a word by itself
    assert _text(_page_chars(pdf, 1)[0]) == read


@pytest.mark.parametrize("small", [5, 7])
def test_small_text_beside_larger_text_keeps_its_spaces(tmp_path, small):
    """A gap is wide or narrow for the letters beside it, not for the other text in the box: an invoice's small labels
    under large headings ran together ("Invoicenumber")."""
    large = _show("Statement of account for the whole of the year", "and a second line of it in the same size", y=700)
    pdf = _pdf(tmp_path / "small.pdf", f"{large} BT /F1 {small} Tf 0.2 Tw 72 640 Td (Invoice number and date) Tj ET")
    assert words.lines_in(words.native_page(pdf, 1), PAGE)[-1] == "Invoice number and date"
    assert _text(_page_chars(pdf, 1)[0]).endswith("in the same size Invoice number and date")


def test_large_text_beside_smaller_text_is_not_cut_between_its_letters(tmp_path):
    small = _show("small print under it", "and more small print under it", y=640)
    pdf = _pdf(tmp_path / "large.pdf", f"BT /F1 30 Tf 3 Tc 72 700 Td (Statement) Tj ET {small}")
    assert words.lines_in(words.native_page(pdf, 1), PAGE)[0] == "Statement"


@pytest.mark.parametrize("turn", ["1 0 0 1 72 700", "0 1 -1 0 300 100"])
def test_a_space_drawn_by_itself_ends_a_word(tmp_path, turn):
    """Word writes some spaces as text of their own, which pdfium leaves out of the page's text."""
    end = 5 * 5.56
    lone = f"{_show('until', x=0, y=0)} {_show(' ', x=end, y=0)} {_show('the meeting of the whole council', x=end + 1.5, y=0)}"
    pdf = _pdf(tmp_path / "lone.pdf", f"q {turn} cm {lone} Q")
    assert "untilthe meeting" in pdf[0].get_textpage().get_text_range()
    assert words.lines_in(words.native_page(pdf, 1), PAGE) == ["until the meeting of the whole council"]


def test_a_word_drawn_in_pieces_stays_one_word(tmp_path):
    pdf = _pdf(tmp_path / "pieces.pdf", f"{_show('un')} {_show('til', x=72 + 2 * 5.56 + 1.5)}")
    assert _text(_page_chars(pdf, 1)[0]) == "until"


def test_a_letter_that_leans_over_its_space_still_ends_its_word(tmp_path):
    """An italic f's ink reaches into the space after it: "of our" read as "ofour"."""
    pdf = _pdf(tmp_path / "leans.pdf", f"{_show('oW')} {_show('our', x=72 + 5.56 + 8 + 2.2)}")
    page = pdf[0].get_textpage()
    assert "oW our" in page.get_text_range()
    before, after = page.get_charbox(1, loose=True), page.get_charbox(3, loose=True)
    assert 0.04 <= (after[0] - before[2]) / (after[3] - after[1]) < 0.1
    assert _text(_page_chars(pdf, 1)[0]) == "oW our"


@pytest.mark.parametrize("space", ["space", "uni00A0", "uni2009", "uni202F"], ids=["space", "no-break", "thin", "narrow no-break"])
def test_any_unicode_space_ends_a_word(tmp_path, space):
    pdf = _pdf(tmp_path / "space.pdf", _show("Monti\\002Mercer"), space)
    assert _text(_page_chars(pdf, 1)[0]) == "Monti Mercer"
