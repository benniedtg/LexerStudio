"""Headings a document VLM read as plain text, found in the PDF's own type and bookmarks (docs/agentic-plan.md, phase 6)."""

from types import SimpleNamespace

import pytest

from lexer_studio.fastmode.parser import FastParser
from lexer_studio.fastmode.piece import Piece
from lexer_studio.schema import BBox, Block, GranularConfidence
from lexer_studio.vlmparse import headings
from lexer_studio.vlmparse.headings import PrintedHeadings


def block(content: str, type: str = "Text", *, page: int = 1, level: int | None = None) -> Block:
    return Block(
        id="", type=type, content=content, confidence="high", granular_confidence=GranularConfidence(parse_confidence=1.0),
        bbox=BBox(left=0.1, top=0.2, width=0.8, height=0.1, page=page, original_page=page), level=level,
    )


@pytest.fixture
def printed(monkeypatch):
    """printed(the headings Fast mode finds, the first page's bookmarks) -> PrintedHeadings of a two-page PDF"""

    def build(found=(), bookmarks=()):
        line = Piece("2.1. Data. We use", 60, 160, 300, 170)
        pages = [
            SimpleNamespace(width=600, height=800, texts=[SimpleNamespace(pieces=[line])], bookmarks=tuple(bookmarks)),
            SimpleNamespace(width=600, height=800, texts=[], bookmarks=()),
        ]
        monkeypatch.setattr(headings.pdfium, "PdfDocument", lambda path: SimpleNamespace(close=lambda: None))
        monkeypatch.setattr(FastParser, "read", staticmethod(lambda pdf: pages))
        monkeypatch.setattr(FastParser, "arrange", staticmethod(lambda pages: (list(found), [])))
        return PrintedHeadings("normalized.pdf")

    return build


def shown(blocks: list[Block]) -> list[tuple]:
    return [(b.type, b.level, b.content) for b in blocks]


def test_text_that_is_printed_as_a_heading_becomes_one(printed):
    rules = printed([block("Guide to this Part", "Section Header", level=3), block("Results", "Section Header", page=2, level=1)])
    page = [block("## 9 Guide to this Part"), block("Results"), block("Guide to this Part", "Table"), block("Guides")]
    assert shown(rules.apply(page)) == [
        ("Section Header", 3, "9 Guide to this Part"),  # with or without its number, and never with Markdown's marks
        ("Text", None, "Results"),  # a heading of another page
        ("Table", None, "Guide to this Part"),
        ("Text", None, "Guides"),
    ]


def test_a_heading_the_model_found_is_left_alone(printed):
    found = [block("Results", "Section Header", level=2), block("A Report", "Title")]
    assert printed([block("Results", "Section Header", level=5)]).apply(found) == found


@pytest.mark.parametrize(
    ("bookmark", "text", "parts"),
    [
        ("Data", "2.1. Data. We use two sets.", [("Section Header", 2, "2.1. Data."), ("Text", None, "We use two sets.")]),
        ("2.1 Data", "2.1. Data. We use two sets.", [("Section Header", 2, "2.1. Data."), ("Text", None, "We use two sets.")]),
        ("Thanks", "Thanks. We thank all.", [("Section Header", 1, "Thanks."), ("Text", None, "We thank all.")]),
        ("Our purpose", "Our purpose, as set out in the Act, is to advise.", None),  # a sentence that starts with the title
        ("Data", "Data entry. We type it in.", None),
        ("", "Data. We use two sets.", None),
    ],
)
def test_a_heading_run_into_its_paragraph_is_split_off_by_its_bookmark(printed, bookmark, text, parts):
    out = printed(bookmarks=[bookmark]).apply([block(text)])
    assert shown(out) == (parts or [("Text", None, text)])
    if parts:
        assert out[0].bbox.height == pytest.approx(170 / 800 - 0.2)  # its line; the text keeps the whole block
        assert out[1].bbox == block(text).bbox
