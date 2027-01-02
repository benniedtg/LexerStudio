"""List items, checkboxes and key-values among the regions a document VLM calls text: its categories have none of them."""

import json

import pypdfium2 as pdfium
import pytest

from lexer_studio.vlmparse import page, words
from lexer_studio.vlmparse.blocks import Reader
from lexer_studio.vlmparse.regions import Region
from lexer_studio.vlmparse.words import spotted_words
from tests.test_vlmparse_blocks import _page_tree_sized_pdf
from tests.test_vlmparse_headings import block, printed, shown  # noqa: F401 (printed is a fixture)


def read(text: str, kind: str = "text"):
    region = Region(page=1, box=(0.1, 0.1, 0.5, 0.05), kind=kind, text=text, table=None, order=0, score=None)
    return Reader(1, "m", "r", None, None).block(region)


@pytest.mark.parametrize(
    ("text", "content"),
    [
        ("- Led a team of five", "Led a team of five"),  # Markdown writes its own bullet
        ("* Led a team of five", "Led a team of five"),
        ("• Led a team of five", "Led a team of five"),
        ("•Led a team of five", "Led a team of five"),
        ("– 60% of staff", "60% of staff"),
        ("\uf0b7 Led a team of five", "Led a team of five"),  # Word's bullet in a PDF's text layer
        ("o tested a sample", "tested a sample"),  # and its second level's
        ("1. Open the lid", "1. Open the lid"),  # a number is what the item is cited by
        ("(a) the rules; or", "(a) the rules; or"),
        ("(4A) This section applies.", "(4A) This section applies."),
        ("- Languages: English, Vietnamese", "Languages: English, Vietnamese"),
    ],
)
def test_text_after_a_list_marker_is_a_list_item(text, content):
    found = read(text)
    assert (found.type, found.content, found.level) == ("List Item", content, None)


@pytest.mark.parametrize("text", ["I am writing to apply.", "-5.2 per cent", "*** COPY ***", "- 12 -", "2026 was a good year.", "over the fence"])
def test_other_text_stays_text_as_it_is(text):
    found = read(text)
    assert (found.type, found.content) == ("Text", text)


@pytest.mark.parametrize("kind", ["footnote", "vision_footnote", "figure_title", "aside_text", "abstract"])
def test_only_the_category_text_is_looked_at(kind):
    for text in ("* p < 0.05", "(a) Reference solution", "Source: World Bank"):
        assert (read(text, kind).type, read(text, kind).content) == ("Text", text)


def test_an_entry_of_a_bibliography_is_a_list_item():
    assert read("[12] A. Author, A paper, 2020.", "reference_content").type == "List Item"


@pytest.mark.parametrize(
    "text", ["Invoice No: INV-001", "Company: Acme Inc.", "Part number: AB-12", "Total: $45.00", "For the year ended 28 March 2025\nComparative figures: 28 March 2024"]
)
def test_a_label_with_its_value_is_a_key_value(text):
    assert (read(text).type, read(text).content) == ("Key Value", text)


@pytest.mark.parametrize(
    "text",
    [
        "Note 2A: Taxation revenue",
        "Table 3: Results by year",
        "Figure S-3: Residual analysis results",
        "Note: see section 46 for the annual report.",
        "Note: For example, this section would apply:",
        "For more information, visit our website: example.com",
        "Dear Hiring Manager:",
        "Bill To\nIronbark Hydraulics Co.\nPhone: (07) 5550 5787",
        r"Here $\mathcal{I}: L^2$ is the projection",
    ],
)
def test_titles_sentences_and_mixed_lines_are_not_key_values(text):
    assert read(text).type == "Text"


def test_a_line_with_a_checkbox_is_a_checkbox_heading_or_not():
    assert read("Yes ☐ No ☒").type == read("- ☑ Agreed").type == "Checkbox"
    found = read("Listed entity ☐ Yes ☒ No", "paragraph_title")
    assert (found.type, found.level) == ("Checkbox", None)


def _items(raw: str, tmp_path, lines: list[tuple[float, str]]):
    """One region of `raw` over the printed lines of a page with a text layer."""
    _page_tree_sized_pdf(tmp_path / "letter.pdf", lines)
    record = {"model": "ovisocr3", "revision": "r", "finish_reason": "stop",
              "raw": json.dumps([{"bbox": [50, 50, 950, 500], "category": "text", "content": raw}])}
    return page.parse_page(record, page=1, native=words.native_page(pdfium.PdfDocument(tmp_path / "letter.pdf"), 1)).blocks


def test_a_region_of_several_items_is_a_block_for_each_where_it_is_printed(tmp_path):
    """A cover letter's bullets that the model read as one region. The second item is printed on two lines."""
    lines = [(1000, "In my last role I:"), (980, "- led a team of five engineers"), (960, "- cut the cost of our servers by half in"),
             (945, "one year"), (925, "- wrote the hiring guide")]
    blocks = _items(
        "In my last role I:\n- led a team of five engineers\n- cut the cost of our servers by half in one year\n- wrote the hiring guide",
        tmp_path, lines,
    )
    assert [(b.type, b.content) for b in blocks] == [
        ("Text", "In my last role I:"),
        ("List Item", "led a team of five engineers"),
        ("List Item", "cut the cost of our servers by half in one year"),
        ("List Item", "wrote the hiring guide"),
    ]
    assert all(b.confidence == "high" for b in blocks)
    edges = [(b.bbox.top, b.bbox.top + b.bbox.height) for b in blocks]
    assert all(bottom <= top for (_, bottom), (top, _) in zip(edges, edges[1:]))  # one under the other
    assert blocks[2].bbox.height > 1.5 * blocks[1].bbox.height


def test_a_short_bullet_is_read_twice_whatever_mark_the_model_writes(tmp_path):
    """One character in nine: compared with its bullet, the model's "*" would make the page's "-" a low reading."""
    found = _items("* Python 3", tmp_path, [(1000, "- Python 3"), (300, "References are available on request.")])[0]
    assert (found.type, found.content, found.confidence, found.vlm) == ("List Item", "Python 3", "high", None)


def test_a_scans_items_are_placed_by_its_ocr_words():
    region = Region(page=1, box=(0.1, 0.1, 0.5, 0.2), kind="text", text="1. Open it\n2. Close it", table=None, order=0, score=None)
    ocr = spotted_words([("1. Open it", (0.1, 0.1, 0.4, 0.13)), ("2. Close it", (0.1, 0.2, 0.4, 0.23))])
    first, second = Reader(1, "m", "r", None, ocr).split_lists([region])
    assert (first.text, second.text) == ("1. Open it", "2. Close it")
    assert first.box[1] == 0.1 and second.box[1] == 0.2
    assert Reader(1, "m", "r", None, None).split_lists([region]) == [region]  # nothing says where they are


def test_a_numbered_line_can_still_be_a_heading_and_a_bulleted_one_cannot(printed):  # noqa: F811
    rules = printed([block("5. Annual Quota", "Section Header", level=1), block("Python", "Section Header", level=2)])
    page_blocks = [block("5. Annual Quota", "List Item"), block("Python", "List Item")]
    assert shown(rules.apply(page_blocks)) == [("Section Header", 1, "5. Annual Quota"), ("List Item", None, "Python")]
