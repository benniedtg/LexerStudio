"""Compare the rule-based reader (lexer_studio/fastmode) with saved parse results of the same PDFs.

usage (from backend/):
  uv run python tools/eval_fast_mode.py PDF_DIR RESULT_DIR

RESULT_DIR holds one ParseResponse for each PDF, as <the PDF's name>.json. They are Docling's or a model's reading, not
the truth: a difference can be either one's mistake. Prints numbers only, never the documents' text. Free: no model runs.

  words     the results' words (prose, no formulas) that the reader has too
  order     the same for pairs of neighbouring words: lines or columns read out of turn lose them
  headings  found / right: the results' headings that are headings here, and the reverse
  margins   the same for headers and footers
  cells     table cells that stand apart from their neighbours, on their row's line of the text grid
  flagged   pages reported as having no text to read
"""

import argparse
import json
import re
import time
from collections import Counter
from pathlib import Path

from lexer_studio.fastmode.parser import FastParser
from lexer_studio.parse import ingest
from lexer_studio.schema import Block, ParseResponse


class Comparison:
    """One document's counts, or the sum of several."""

    def __init__(self):
        self.n: Counter = Counter()

    def add(self, pdf: Path, saved: ParseResponse) -> "Comparison":
        started = time.perf_counter()
        pages = FastParser.read(ingest.open_pdf(pdf.read_bytes()))
        blocks, spatial = FastParser.arrange(pages)
        self.n.update(seconds=time.perf_counter() - started, pages=len(pages), flagged=sum(bool(p.problem) for p in pages))
        reference = [b for chunk in saved.result.chunks for b in chunk.blocks]
        self._text(reference, blocks)
        self._kind("headings", {"Title", "Section Header"}, reference, blocks)
        self._kind("margins", {"Header", "Footer"}, reference, blocks)
        self._cells(reference, spatial)
        return self

    def __iadd__(self, other: "Comparison") -> "Comparison":
        self.n += other.n
        return self

    def row(self, name: str) -> str:
        share = lambda a, b: f"{self.n[a] / self.n[b]:9.3f}" if self.n[b] else f"{'-':>9}"  # noqa: E731
        return (
            f"{name[:28]:28}{self.n['pages']:6}{1000 * self.n['seconds'] / max(1, self.n['pages']):7.1f}"
            f"{share('words', 'words_all')}{share('pairs', 'pairs_all')}"
            f"{share('headings', 'headings_all')}{share('headings', 'headings_mine')}"
            f"{share('margins', 'margins_all')}{share('margins', 'margins_mine')}"
            f"{share('cells', 'cells_all')}{self.n['flagged']:9}"
        )

    HEAD = (
        f"{'':28}{'pages':>6}{'ms/p':>7}{'words':>9}{'order':>9}{'headings':>9}{'right':>9}{'margins':>9}{'right':>9}"
        f"{'cells':>9}{'flagged':>9}"
    )

    @staticmethod
    def _words(text: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", text.lower())

    def _text(self, reference: list[Block], blocks: list[Block]) -> None:
        words, pairs = Counter(), Counter()
        for b in reference:
            if b.type in ("Text", "List Item") and "\\(" not in b.content and "$$" not in b.content:
                found = self._words(b.content)
                words.update(found)
                pairs.update(zip(found, found[1:]))
        mine = [w for b in blocks for w in self._words(b.content)]
        self.n.update(
            words=(words & Counter(mine)).total(), words_all=words.total(),
            pairs=(pairs & Counter(zip(mine, mine[1:]))).total(), pairs_all=pairs.total(),
        )

    def _kind(self, name: str, types: set[str], reference: list[Block], blocks: list[Block]) -> None:
        theirs, mine = (
            Counter((b.bbox.page, " ".join(self._words(b.content))) for b in found if b.type in types)
            for found in (reference, blocks)
        )
        self.n.update({name: (theirs & mine).total(), f"{name}_all": theirs.total(), f"{name}_mine": mine.total()})

    def _cells(self, reference: list[Block], spatial: list[str]) -> None:
        squeezed = lambda text: re.sub(r"\s+", "", text)  # noqa: E731
        for table in reference:
            if table.type != "Table" or not table.cells or table.bbox.page > len(spatial):
                continue
            lines = [
                Counter(squeezed(cell) for cell in re.split(r"\s{2,}", line.strip()))
                for line in spatial[table.bbox.page - 1].split("\n")
            ]
            rows: dict[int, Counter] = {}
            for cell in table.cells:
                if cell.text.strip() and cell.row_span == cell.col_span == 1:
                    rows.setdefault(cell.row, Counter())[squeezed(cell.text)] += 1
            for row in rows.values():
                if row.total() > 1:
                    self.n.update(cells=max(((row & line).total() for line in lines), default=0), cells_all=row.total())


def main() -> None:
    args = argparse.ArgumentParser(description="Compare the rule-based reader with saved parse results.")
    args.add_argument("pdfs", type=Path)
    args.add_argument("results", type=Path)
    asked = args.parse_args()
    total = Comparison()
    print(Comparison.HEAD)
    for pdf in sorted(asked.pdfs.glob("*.pdf")):
        saved = asked.results / f"{pdf.stem}.json"
        if saved.exists():
            one = Comparison().add(pdf, ParseResponse.model_validate(json.loads(saved.read_text())))
            total += one
            print(one.row(pdf.stem), flush=True)
    print(total.row("all"))


if __name__ == "__main__":
    main()
