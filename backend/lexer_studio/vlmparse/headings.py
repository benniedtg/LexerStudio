"""Headings the model read as plain text. A PDF's text layer says which lines are headings: by their type against the
body's (Fast mode's rules, lexer_studio/fastmode) and by the document's bookmarks. A scan has neither."""

import re
from pathlib import Path

import pypdfium2 as pdfium
from docling.utils.locks import pypdfium2_lock

from lexer_studio.fastmode.blocks import Blocks
from lexer_studio.fastmode.parser import FastParser
from lexer_studio.fastmode.piece import Line
from lexer_studio.schema import Block
from lexer_studio.vlmparse.regions import heading_marks


class PrintedHeadings:
    def __init__(self, normalized: Path):
        with pypdfium2_lock:
            pdf = pdfium.PdfDocument(str(normalized))  # its own handle: reading flattens the pages
        try:
            self.pages = FastParser.read(pdf)
        finally:
            with pypdfium2_lock:
                pdf.close()
        self.levels: dict[tuple[int, str], int] = {}  # of each heading, by its page and its name
        for block in FastParser.arrange(self.pages)[0]:
            if block.type in ("Title", "Section Header") and (name := Blocks.name(block.content)):
                self.levels.setdefault((block.bbox.page, name), block.level or 1)

    def apply(self, blocks: list[Block]) -> list[Block]:
        """One page's blocks, with the headings among its text blocks made headings."""
        out: list[Block] = []
        for block in blocks:
            out += self._split(block) if self._may_be_heading(block) else [block]
        return out

    @staticmethod
    def _may_be_heading(block: Block) -> bool:
        """What the model called text. A numbered line can be a section's title ("5. Annual Quota."), a bulleted one
        is an item."""
        numbered = block.type == "List Item" and Line.NUMBER.match(block.content) is not None
        return numbered or block.type in ("Text", "Key Value")

    def _split(self, block: Block) -> list[Block]:
        text = heading_marks(block.content)[1]
        level = self.levels.get((block.bbox.page, Blocks.name(text)))
        if level is not None:
            return [block.model_copy(update={"type": "Section Header", "level": level, "content": text})]
        for title in self.pages[block.bbox.page - 1].bookmarks:
            if end := self._run_in(title, text):  # "2.1. Data. We use ...": a heading on the line its text starts on
                number = re.match(r"\d+(?:\.\d+)*", text)
                level = number[0].count(".") + 1 if number else 1
                heading = {"type": "Section Header", "level": level, "content": text[:end].strip(), "bbox": self._first_line(block)}
                return [block.model_copy(update=heading), block.model_copy(update={"content": text[end:].strip()})]
        return [block]

    @staticmethod
    def _run_in(title: str, text: str) -> int:
        """Where the text goes on after a bookmark's title that it starts with and a full stop, 0 when it doesn't."""
        words = Blocks.name(title).split()
        if not words:
            return 0
        found = re.match(r"(?:\d+(?:\.\d+)*\.?\s+)?" + r"\W+".join(words) + r"\.\s+(?=\S)", text, re.IGNORECASE)
        return found.end() if found else 0

    def _first_line(self, block: Block):
        """The box of the block's first printed line; the whole block's when the text layer has none there."""
        page, box = self.pages[block.bbox.page - 1], block.bbox
        lines = [
            (p.t, p.b) for text in page.texts[:1] for p in text.pieces
            if box.left * page.width <= (p.l + p.r) / 2 <= (box.left + box.width) * page.width
            and box.top * page.height <= (p.t + p.b) / 2 <= (box.top + box.height) * page.height
        ]
        return box.model_copy(update={"height": round(min(lines)[1] / page.height - box.top, 4)}) if lines else box
