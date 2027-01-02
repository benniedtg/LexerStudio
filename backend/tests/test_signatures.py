"""Signatures on pages the document VLM reads (docs/agentic-plan.md, phase 2). The classifier is stubbed: what it is
shown, and what is made of its answer, are tested here; how well it knows a signature is measured in
docs/agentic-eval.md."""

import io
import json

import pytest
from PIL import Image

from lexer_studio.schema import Block
from lexer_studio.signatures.detector import SignatureDetector, _SignedLine
from lexer_studio.signatures.signer import SignerLookup, name_in
from lexer_studio.vlmparse.blocks import Reader
from lexer_studio.vlmparse.page import parse_page
from lexer_studio.vlmparse.regions import Region
from lexer_studio.vlmparse.words import Word

BLANK = "______"


def region(text: str, box, kind: str = "text") -> Region:
    return Region(page=1, box=box, kind=kind, text=text, table=None, order=0, score=None, level=None)


def row(text: str, top: float, left: float = 0.5, line: int = 0) -> list[Word]:
    """A printed line's words, each 0.05 wide and 0.015 high."""
    return [
        Word(t, (left + 0.06 * k, top, left + 0.06 * k + 0.05, top + 0.015), 0, line, (left + 0.06 * k, top, left + 0.06 * k + 0.05, top + 0.015))
        for k, t in enumerate(text.split())
    ]


@pytest.fixture
def detect(monkeypatch):
    """detect(regions, words, digital, score) -> (the regions marked, how many crops the classifier was shown)"""

    def run(regions, words=(), digital=True, score=0.95):
        shown = []
        monkeypatch.setattr(SignatureDetector, "_classify", staticmethod(lambda crops: shown.extend(crops) or [score] * len(crops)))
        png = io.BytesIO()
        Image.new("RGB", (850, 1100), "white").save(png, "PNG")
        return SignatureDetector(png.getvalue(), list(words), digital).mark(regions), len(shown)

    return run


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Ann Lee", "Ann Lee"),
        ("ANN B. LEE", "ANN B. LEE"),
        ("(Ann Lee - Finance) Reviewer", "Ann Lee"),
        ("Name: Ann de la Cruz", "Ann de la Cruz"),
        ("Printed Name (required): Ann O'Hara-Lee, Esq.", "Ann O'Hara-Lee"),
        ("Ann Lee President", "Ann Lee"),
        ("Executive Vice President & General Counsel", None),
        ("Attorney-in-Fact", None),
        ("Northwind Holdings LLC", None),
        ("12 Main Street", None),
        ("March 3, 2026", None),
        ("signed in two copies", None),
        ("", None),
    ],
)
def test_a_persons_name_is_told_from_roles_companies_and_addresses(text, name):
    assert name_in(text) == name


@pytest.mark.parametrize(
    ("line", "marked"),
    [
        ("By: Ann Lee", "By: [Signature: X Y]"),
        ("By:", "By: [Signature: X Y]"),
        ("Ann Lee", "[Signature: X Y]"),
        ("Date: 2026-02-18 Signature of Witness Ann Lee", "Date: 2026-02-18 Signature of Witness [Signature: X Y]"),
        ("Ann Lee 5/4/26", "[Signature: X Y] 5/4/26"),
        ("Signature 5/4/26", "Signature [Signature: X Y] 5/4/26"),
        ("Ann Lee Signature", "[Signature: X Y] Signature"),  # the label stands under the strokes
        ("Contract Approver", "[Signature: X Y] Contract Approver"),  # printed words the strokes run over stay
    ],
)
def test_a_signed_line_keeps_every_word_around_the_signature(line, marked):
    assert _SignedLine.of(line).text("X Y") == marked


def test_a_signature_in_a_larger_block_is_split_off_and_named_from_the_line_below(detect):
    words = [*row("By:" + BLANK, 0.11, line=0), *row("Ann Lee", 0.15, line=1), *row("Chief Financial Officer", 0.17, line=2)]
    block = region("By: Ann B. Lee\n\nAnn Lee\n\nChief Financial Officer", (0.5, 0.1, 0.4, 0.09))
    signature, rest = detect([block], words)[0]
    assert (signature.kind, signature.text, signature.signer, signature.sure) == ("signature", "By: [Signature: Ann Lee]", "Ann Lee", True)
    assert (rest.kind, rest.text) == ("text", "Ann Lee\nChief Financial Officer")
    assert signature.box[1] + signature.box[3] == pytest.approx(rest.box[1]) == pytest.approx(0.15)
    assert rest.box[1] + rest.box[3] == pytest.approx(0.19)


def test_print_is_never_looked_at(detect):
    words = [*row("/s/ Ann Lee", 0.11), *row("Ann Lee", 0.15, line=1)]
    regions = [region("/s/ Ann Lee", (0.5, 0.1, 0.4, 0.03)), region("Ann Lee", (0.5, 0.145, 0.4, 0.02))]
    assert detect(regions, words) == (regions, 0)
    typed = region("Terms of payment", (0.5, 0.2, 0.4, 0.03))  # a scan: the OCR and the model agree
    assert detect([typed], row("Terms of payment", 0.21), digital=False) == ([typed], 0)


def test_a_scanned_name_is_looked_at_although_the_ocr_reads_it_too(detect):
    regions = [region("Ann Lee", (0.5, 0.1, 0.2, 0.03)), region("Attorney-in-Fact", (0.5, 0.14, 0.2, 0.02))]
    marked, _ = detect(regions, [*row("Ann Lee", 0.11), *row("Attorney-in-Fact", 0.145, line=1)], digital=False)
    assert [(r.kind, r.text, r.sure) for r in marked] == [
        ("signature", "[Signature: Ann Lee]", False), ("text", "Attorney-in-Fact", False),  # nowhere printed: a guess
    ]


@pytest.mark.parametrize(
    ("text", "score", "signed"),
    [
        ("By: Ann Lee", 0.15, True),  # a name after the label
        ("By: Ann Lee", 0.05, False),
        ("By:", 0.85, False),  # nothing read on the line: the classifier must be surer
        ("By:", 0.95, True),
        ("Smudge over this", 0.5, False),  # no label
        ("Smudge over this", 0.7, True),
    ],
)
def test_how_sure_the_classifier_must_be_depends_on_what_the_model_read(detect, text, score, signed):
    marked, _ = detect([region(text, (0.5, 0.1, 0.4, 0.03))], digital=False, score=score)
    assert [r.kind for r in marked] == ["signature" if signed else "text"]


def test_only_what_stands_after_the_label_is_looked_at(detect, monkeypatch):
    boxes = []
    crop = SignatureDetector._crop
    monkeypatch.setattr(SignatureDetector, "_crop", staticmethod(lambda page, box: boxes.append(box) or crop(page, box)))
    detect([region("By: Ann Lee", (0.5, 0.1, 0.4, 0.03))], row("By:", 0.11), digital=False)
    assert min(b[0] for b in boxes) == pytest.approx(0.55)
    boxes.clear()
    detect([region("By: Ann Lee", (0.5, 0.1, 0.4, 0.03))], [Word("By:_________", (0.5, 0.11, 0.9, 0.125), 0, 0, (0.5, 0.11, 0.9, 0.125))])
    assert min(b[0] for b in boxes) == pytest.approx(0.6)  # the rule is part of the PDF's word


def test_a_small_picture_is_a_signature_and_a_large_one_is_not_looked_at(detect):
    regions = [region("", (0.1, 0.8, 0.1, 0.03), "image"), region("Ann Lee", (0.1, 0.84, 0.2, 0.02)), region("", (0.1, 0.1, 0.8, 0.4), "image")]
    marked, shown = detect(regions, row("Ann Lee", 0.845, left=0.1))
    assert [(r.kind, r.text) for r in marked] == [("signature", "[Signature: Ann Lee]"), ("text", "Ann Lee"), ("image", "")]
    assert shown == 1


@pytest.mark.parametrize(
    ("kind", "under", "score", "signed"),
    [
        ("image", "Ann Lee\nFinance Director", 0.28, True),  # a name right under it is evidence, as a label is
        ("image", "Ann Lee", 0.05, False),  # a portrait
        ("image", "Our year in review", 0.28, False),
        ("image", None, 0.28, False),
        ("seal", "Ann Lee", 0.28, False),
        ("header_image", "Ann Lee", 0.28, False),  # a logo
    ],
)
def test_a_picture_over_a_printed_name_needs_less(detect, kind, under, score, signed):
    regions = [region("", (0.1, 0.8, 0.1, 0.03), kind), *([region(under, (0.1, 0.84, 0.2, 0.02))] if under else [])]
    assert detect(regions, score=score)[0][0].kind == ("signature" if signed else kind)


def test_a_name_signed_over_two_lines_is_one_signature(detect):
    regions = [
        region("Patient Signature:", (0.01, 0.84, 0.13, 0.02)), region("Ann", (0.19, 0.858, 0.12, 0.027)),
        region("Date:", (0.66, 0.84, 0.05, 0.02)), region("Lee", (0.2, 0.889, 0.09, 0.026)),
    ]
    marked, _ = detect(regions, digital=False, score=0.85)  # too little for the label alone
    assert [(r.kind, r.text) for r in marked] == [
        ("text", "Patient Signature:"), ("signature", "[Signature: Ann Lee]"), ("text", "Date:"),
    ]


def test_the_signer_is_the_printed_name_nearest_to_the_strokes():
    box = (0.1, 0.5, 0.3, 0.04)
    beside = region("(Ann Lee - Legal) Reviewer", (0.55, 0.51, 0.3, 0.02))
    far = region("Bob Ray", (0.1, 0.7, 0.2, 0.02))
    below = region("Cy Day", (0.1, 0.55, 0.2, 0.02))
    other = region("Bob Ray", (0.7, 0.55, 0.2, 0.02))  # under another signature
    assert SignerLookup([far, beside]).find(box, [], None) == ("Ann Lee", True)
    assert SignerLookup([below, beside, other]).find(box, [], "C. Day") == ("Cy Day", True)
    assert SignerLookup([beside]).find(box, [], "Zed Poe") == ("Ann Lee", False)  # the strokes read as someone else
    assert SignerLookup([far]).find(box, [], "Zed Poe") == ("Zed Poe", False)
    assert SignerLookup([region("By: Bob Ray", (0.1, 0.55, 0.2, 0.02))]).find(box, [], None) == (None, False)


def test_a_signature_block_carries_its_signer_and_is_high_only_with_a_printed_name():
    def block(sure: bool) -> Block:
        found = region("By: [Signature: Ann Lee]", (0.1, 0.5, 0.3, 0.04), "signature")
        found.signer, found.sure, found.score = "Ann Lee", sure, 0.97
        return Reader(1, "m", "r", None, None).block(found)

    sure, guess = block(True), block(False)
    assert (sure.type, sure.content, sure.signer, sure.confidence) == ("Signature", "By: [Signature: Ann Lee]", "Ann Lee", "high")
    assert (guess.confidence, guess.granular_confidence.parse_confidence) == ("low", 0.97)


def test_a_page_read_with_its_image_has_signature_blocks(monkeypatch):
    monkeypatch.setattr(SignatureDetector, "_classify", staticmethod(lambda crops: [0.9] + [0.0] * (len(crops) - 1)))
    png = io.BytesIO()
    Image.new("RGB", (850, 1100), "white").save(png, "PNG")
    reply = [
        {"bbox": [100, 100, 400, 140], "category": "text", "content": "By: Ann B. L"},
        {"bbox": [100, 145, 300, 165], "category": "text", "content": "Ann Lee"},
    ]
    record = {"model": "ovisocr3", "raw": json.dumps(reply), "finish_reason": "stop"}
    printed = [*row("By:", 0.11, left=0.1), *row("Ann Lee", 0.147, left=0.1, line=1)]
    with_image = parse_page(record, page=1, scan_words=printed, png=png.getvalue()).blocks
    assert [(b.id, b.type, b.content) for b in with_image][0] == ("p1-b1", "Signature", "By: [Signature: Ann Lee]")
    assert [b.type for b in parse_page(record, page=1, scan_words=printed).blocks] == ["Key Value", "Text"]
