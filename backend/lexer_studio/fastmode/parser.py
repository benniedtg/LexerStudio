"""A PDF's text by rules alone: the same result a parse gives, and each page as text laid out as printed."""

import time
from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium

from lexer_studio import eta
from lexer_studio.config import settings
from lexer_studio.errors import ErrorCode, ProcessingError
from lexer_studio.fastmode.blocks import Blocks, Headings
from lexer_studio.fastmode.grid import Grid
from lexer_studio.fastmode.layout import Layout
from lexer_studio.fastmode.margins import Margins
from lexer_studio.fastmode.piece import Line
from lexer_studio.fastmode.reader import PageReader, PageText
from lexer_studio.markdown import markdown
from lexer_studio.parse import ingest
from lexer_studio.parse.budget import Deadline
from lexer_studio.parse.render import PageImages
from lexer_studio.schema import (
    Block, Chunk, FullResult, PageError, PageInfo, PageScores, ParseResponse, PassInfo, Processing, Usage,
)


class FastParser:
    """parse_document (lexer_studio/parse/pipeline.py) for a PDF that has a text layer: the same files in workdir and the
    same result, with each page's laid-out text too. Raises ProcessingError when nothing can be read. A scanned page
    among others comes back with an error, and the result as "partial"."""

    OTHER_MODES = "Parse it in Standard or Agentic mode instead."

    def __init__(self, workdir: Path, *, document_id: str, job_id: str):
        self.workdir, self.document_id, self.job_id = workdir, document_id, job_id

    def parse(
        self, data: bytes, content_type: str, *, deadline_for: Callable[[int], Deadline] | None = None,
        on_progress: Callable[[str, list[tuple[str, int]]], None] | None = None,
    ) -> ParseResponse:
        started = time.monotonic()
        if content_type != ingest.PDF:
            raise ProcessingError(ErrorCode.NO_TEXT, f"Fast mode cannot read a picture. {self.OTHER_MODES}")
        pdf = ingest.open_pdf(data)
        images: PageImages | None = None
        try:
            if len(pdf) > settings.max_pages:
                raise ProcessingError(
                    ErrorCode.TOO_MANY_PAGES, f"The document has {len(pdf)} pages; the limit is {settings.max_pages}."
                )
            pdf, source_pages = ingest.split_spreads(pdf)
            deadline = deadline_for(len(pdf)) if deadline_for else Deadline(len(pdf), started)
            deadline.check("starting")  # a recovery attempt may inherit a spent cap
            if on_progress:
                on_progress("reading", eta.initial_work(len(pdf), False, fast=True))
            pages = self.read(pdf)
            if all(page.problem for page in pages):
                raise ProcessingError(ErrorCode.NO_TEXT, f"No page could be read. {pages[0].problem} {self.OTHER_MODES}")
            for page in pages:
                if pdf[page.number - 1].get_rotation() != page.rotation:
                    pdf[page.number - 1].set_rotation(page.rotation)
            self.workdir.mkdir(parents=True, exist_ok=True)
            pdf.save(self.workdir / "normalized.pdf")
            images = PageImages(pdf, self.workdir / "pages", settings.render_scale)  # from here on, only it uses pdf
            images.start()
            blocks, spatial = self.arrange(pages)
            images.result()
        finally:
            if images is not None and images.is_alive():
                images.join()  # it still reads pdf
            pdf.close()
        for block in blocks:
            block.bbox.original_page = source_pages[block.bbox.page - 1]
        response = self._response(pages, blocks, spatial, source_pages, time.monotonic() - started)
        response.processing = Processing(
            mode="fast", budget_s=deadline.budget_s, page_count=len(pages), elapsed_s=round(deadline.elapsed(), 2),
            preparation_s=0, spreads_split=len(source_pages) - len(set(source_pages)), timeout_stage=None,
            passes=[PassInfo(
                stage="text", pages=[1, len(pages)], full_page_ocr=False, tables=False, timeout_s=deadline.budget_s,
                elapsed_s=response.duration, completed_pages=len(pages), timed_out=False,
            )],
        )
        return response

    @staticmethod
    def read(pdf: pdfium.PdfDocument) -> list[PageText]:
        reader = PageReader(pdf)
        return [reader.read(number) for number in range(1, len(pdf) + 1)]

    @staticmethod
    def arrange(pages: list[PageText]) -> tuple[list[Block], list[str]]:
        """The document's blocks in reading order, and each page as fixed-width text."""
        headings = Headings(pages)
        margins = Margins(pages, headings.LARGE * headings.body)
        layout, blocks = Layout(headings.body), Blocks(headings)
        spatial = []
        for page in pages:
            if not page.texts:
                spatial.append("")
                continue
            header, body, footer = margins.split(page)
            grid = Grid.fit(page.texts[0].pieces)
            parts = [grid.text(header)]
            blocks.add_margin(page, header, "Header")
            for column in layout.columns(body):
                parts.append(grid.text(Line.group(column)))
                for box in layout.boxes(column):
                    blocks.add(page, page.texts[0], box, grid)
            for text in page.texts[1:]:  # printed sideways or slanted: after the page's own text
                if text.slanted:
                    parts += [p.text for p in text.pieces]
                    blocks.add_loose(page, text)
                    continue
                for column in layout.columns(text.pieces):
                    parts.append(grid.text(Line.group(column)))
                    blocks.add(page, text, column, grid)
            parts.append(grid.text(footer))
            blocks.add_margin(page, footer, "Footer")
            spatial.append("\n\n".join(part for part in parts if part))
        return blocks.finish(), spatial

    def _response(
        self, pages: list[PageText], blocks: list[Block], spatial: list[str], source_pages: list[int], duration: float
    ) -> ParseResponse:
        content = markdown(blocks)
        return ParseResponse(
            job_id=self.job_id, document_id=self.document_id, duration=round(duration, 2),
            result=FullResult(chunks=[Chunk(content=content, embed=content, blocks=blocks)]),
            usage=Usage(num_pages=len(pages)), status="partial" if any(page.problem for page in pages) else "succeeded",
            pages=[
                PageInfo(
                    page=page.number, original_page=source_pages[page.number - 1], width=round(page.width, 2),
                    height=round(page.height, 2), rotation=page.rotation, text_source="native" if page.texts else "none",
                    error=PageError(code=ErrorCode.NO_TEXT, message=page.problem) if page.problem else None,
                    scores=PageScores(native_text=None, layout=None, ocr=None), text=text or None,
                )
                for page, text in zip(pages, spatial, strict=True)
            ],
        )
