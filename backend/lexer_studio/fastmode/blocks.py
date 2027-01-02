"""Lines as the result's blocks: headings, list items and paragraphs, with their boxes."""

import re
from collections import Counter
from statistics import median

from lexer_studio.fastmode.grid import Grid
from lexer_studio.fastmode.piece import Box, Line, Piece
from lexer_studio.fastmode.reader import PageText, Text
from lexer_studio.schema import BBox, Block, BlockType, GranularConfidence


class Headings:
    """Which lines are headings, and at what depth: by size and weight against the document's body text, and by
    numbering."""

    LARGE, SMALL = 1.15, 0.8  # times the body's size: large enough alone, and too small to be one
    MAX_WORDS, MAX_BOLD_WORDS, MAX_NUMBERED_WORDS = 20, 12, 16
    MAX_LEVEL = 6
    LETTERS = 0.6  # of the characters: a formula or a figure's numbers can be large too

    NUMBERED = re.compile(
        r"(?:(?i:part|chapter|division|section|schedule|appendix|annex|article)\s+[\dA-Z]+\b"
        r"|[A-Z]?\d{1,3}(?:\.\d{1,3})*\.?\s+\S|[A-Z](?:\.\d{1,3})*\.?\s+\S)"
    )
    LETTERED = re.compile(r"(?:[IVX]{1,5}|[A-H])\.\s+\S")
    DEPTH = re.compile(r"((?:[A-Z]?\d{1,3}|[A-Z](?=\.\d))(?:\.\d{1,3})*)\.?\s")
    CAPTION = re.compile(r"(?:table|figure|fig\.?|chart|box|graph)\s*\d", re.I)

    def __init__(self, pages: list[PageText]):
        sizes: Counter = Counter()
        for page in pages:
            for text in page.texts[:1]:
                for p in text.pieces:
                    sizes[round(p.size, 1)] += len(p.text)
        self.body = sizes.most_common(1)[0][0] if sizes else 10.0

    def is_heading(self, line: Line) -> bool:
        text, size = line.text, line.main.size
        words = len(text.split())
        if line.is_row or words > self.MAX_WORDS or len(text) > 160 or self.CAPTION.match(text):
            return False
        letters = sum(c.isalpha() or c.isspace() for c in text)
        if sum(c.isalpha() for c in text) < 2 or letters < self.LETTERS * len(text):
            return False
        closed = text[-1] in ".,;"
        if size >= self.LARGE * self.body:
            return not (closed and words > 8)
        if closed or size < self.SMALL * self.body:
            return False
        if all(p.bold for p in line.pieces):
            return words <= (self.MAX_NUMBERED_WORDS if self.NUMBERED.match(text) else self.MAX_BOLD_WORDS)
        if words > self.MAX_NUMBERED_WORDS or not self.NUMBERED.match(text):
            return False
        # "III. RESULTS", "2.1 DATA" and an italic "B. Data": how papers without bold headings set them
        return text.isupper() or (all(p.italic for p in line.pieces) and bool(self.LETTERED.match(text)))

    def is_paragraph(self, line: Line, text: str) -> bool:
        """Whether a line that looks like a heading starts a longer `text`: a clause in capitals or in bold."""
        return line.main.size < self.LARGE * self.body and (len(text.split()) > self.MAX_WORDS or text[-1] in ".,;")

    def rank(self, headings: list[tuple[Block, Line]]) -> None:
        """Set the headings' levels: a numbered one's depth ("2.1" is 2), else where its style stands among the
        document's heading styles. The largest one on the first page, if larger than the rest there, is the title."""
        if not headings:
            return
        first = [(line.main.size, k) for k, (block, line) in enumerate(headings) if block.bbox.page == 1]
        if first:
            size, k = max(first, key=lambda f: (f[0], -f[1]))
            if size >= self.LARGE * self.body and all(other < 0.97 * size for other, j in first if j != k):
                headings[k][0].type = "Title"
        styles = sorted({self._style(line) for block, line in headings if block.type != "Title"}, reverse=True)
        for block, line in headings:
            if block.type == "Title":
                continue
            numbered = self.DEPTH.match(line.text)
            level = numbered[1].count(".") + 1 if numbered else styles.index(self._style(line)) + 1
            block.level = min(level, self.MAX_LEVEL)

    @staticmethod
    def _style(line: Line) -> tuple[int, bool]:
        return round(line.main.size), line.main.bold


class Blocks:
    """The blocks of one document, page by page."""

    CLOSE = 0.6  # line heights between two lines of one paragraph, at most, in single-spaced text
    LOOSER = 0.35  # and how much more than between the lines of the paragraphs around it, in wider-spaced text
    FULL = 0.85  # of the width: after a line this long, the next one goes on with its paragraph
    SAME_SIZE = 0.12
    INDENT = 0.8  # line heights: a line starting this far in, after a full stop, starts a paragraph
    SHORT = 0.85  # of the paragraph's width: a line ending before this, with a full stop, ends it
    STRETCHED = 2  # line heights: the widest a word space gets in a justified line; between cells it is wider

    TITLE_NUMBER = re.compile(r"(\d{1,3})\.\s")

    def __init__(self, headings: Headings):
        self.headings = headings
        self.found: list[Block] = []
        self._paragraphs: list[tuple[int, list[Line]]] = []  # where each stands in `found`, and its lines
        self._count: Counter = Counter()

    def add_margin(self, page: PageText, lines: list[Line], kind: BlockType) -> None:
        for line in lines:
            for p in line.pieces:  # a running title and the page number are two texts
                self._add(page, page.texts[0], kind, p.text, [Line([p])])

    def add(self, page: PageText, text: Text, pieces: list[Piece], grid: Grid) -> None:
        """One part of the page, its lines read from top to bottom. `grid` lays out its table rows."""
        lines = Line.group(pieces)
        self._close = self._spacing(lines)
        self._right = max(line.box[2] for line in lines)
        k = 0
        while k < len(lines):
            end = self._rows_end(lines, k)
            if end > k + 1:  # rows of cells: one block, laid out as printed
                rows = grid.rows(lines[k:end])
                self._add(page, text, "Text", "\n".join(rows), lines[k:end])
            else:
                end = self._paragraph_end(lines, k)
                self._add_paragraph(page, text, lines[k:end])
            k = end

    def add_loose(self, page: PageText, text: Text) -> None:
        """Slanted text: each piece on its own."""
        for p in text.pieces:
            self._add(page, text, "Text", p.text, [Line([p])])

    def finish(self) -> list[Block]:
        self._find_titles()
        self.headings.rank([
            (self.found[k], lines[0]) for k, lines in self._paragraphs if self.found[k].type == "Section Header"
        ])
        return self.found

    def _find_titles(self) -> None:
        """A short numbered line ("5. Annual Quota.") is a list item until a section before or after it has a title in
        the same style. Two such titles have text between them, or at least the points of the first one's section; a
        list's items have nothing between them, or longer items."""
        last: dict[tuple, tuple[int, int]] = {}  # of each style: the latest numbered title's number, and its place
        for k, lines in self._paragraphs:
            block, line = self.found[k], lines[0]
            number = self.TITLE_NUMBER.match(block.content)
            if len(lines) > 1 or not number or len(line.text.split()) > self.headings.MAX_BOLD_WORDS:
                continue
            style = round(line.main.size), line.main.bold, line.main.italic, line.text.isupper()
            before, last[style] = last.get(style), (int(number[1]), k)
            between = {b.type for b in self.found[before[1] + 1:k]} - {"Header", "Footer"} if before else set()
            if ("Text" in between and before[0] < int(number[1])) or (between and before[0] + 1 == int(number[1])):
                block.type = self.found[before[1]].type = "Section Header"

    def _is_bookmarked(self, page: PageText, text: str) -> bool:
        """Whether one of the PDF's bookmarks leads to this text on this page. Either can be without its number."""
        return self.name(text) in {self.name(title) for title in page.bookmarks} - {""}

    @staticmethod
    def name(title: str) -> str:
        return re.sub(r"^(?:\d+ )+", "", " ".join(re.findall(r"\w+", title.lower())))

    def _spacing(self, lines: list[Line]) -> float:
        """How far apart, in line heights, two lines of one paragraph can be here: a double-spaced text's lines stand
        further apart than another text's paragraphs."""
        left, right = min(line.box[0] for line in lines), max(line.box[2] for line in lines)
        gaps = [
            (b.box[1] - a.box[3]) / b.main.size for a, b in zip(lines, lines[1:])
            if not a.is_row and not b.is_row and a.box[2] - left >= self.FULL * (right - left)
        ]
        return max(self.CLOSE, median(gaps) + self.LOOSER) if len(gaps) >= 3 else self.CLOSE

    def _rows_end(self, lines: list[Line], start: int) -> int:
        """The end of the run of table rows from `start`. A single text close under a row is the rest of a wrapped
        cell when it stands under a later column, or fits in the first one."""
        if not lines[start].is_row:
            return start
        left, second, end = lines[start].box[0], lines[start].pieces[1].l, start + 1
        while end < len(lines):
            line = lines[end]
            gap = line.box[1] - lines[end - 1].box[3]
            if gap > 2 * line.main.size:
                break
            if line.is_row:
                left, second = min(left, line.box[0]), min(second, line.pieces[1].l)
            elif gap > self._close * line.main.size or (line.box[0] < left + line.main.size and line.box[2] >= second):
                break
            end += 1
        return end

    def _paragraph_end(self, lines: list[Line], start: int) -> int:
        end = start + 1
        while end < len(lines) and self._rows_end(lines, end) <= end + 1 and self._continues(lines[start:end], lines[end]):
            end += 1
        return end

    def _is_cells(self, line: Line) -> bool:
        """Whether a row with no other beside it holds cells, and not a line of text with its words pushed apart."""
        gaps = (b.l - a.r for a, b in zip(line.pieces, line.pieces[1:]))
        return line.is_row and max(gaps) > self.STRETCHED * line.main.size

    def _continues(self, paragraph: list[Line], line: Line) -> bool:
        """Whether the line goes on with the paragraph."""
        before, size = paragraph[-1], line.main.size
        if line.bullet or self._is_cells(line) or self._is_cells(before):
            return False
        heading, first = self.headings.is_heading(line), paragraph[0]
        # After a bullet in bold, a bold line that does not stand under its text is the next heading.
        outside = heading and first.is_bulleted and line.box[0] - first.box[0] < 0.5 * size
        if (outside or heading != self.headings.is_heading(first)) and not self._wraps(before, line):
            return False
        left, top, right, _ = line.box
        previous_left, _, previous_right, bottom = before.box
        if top - bottom > self._close * size or abs(size - before.main.size) > self.SAME_SIZE * size:
            return False
        if min(right, previous_right) <= max(left, previous_left):
            return False
        if before.text[-1] in ".?!:" and not paragraph[0].bullet:
            widest = max(other.box[2] for other in paragraph)
            start = min(other.box[0] for other in paragraph[1:] or paragraph)
            if left - start > self.INDENT * size:
                return False
            if len(paragraph) > 1 and previous_right - start < self.SHORT * (widest - start):
                return False
        return True

    def _wraps(self, before: Line, line: Line) -> bool:
        """Whether the line goes on with a full one in the same type: its first word had no room there."""
        if (before.main.bold, before.main.italic) != (line.main.bold, line.main.italic):
            return False
        left, _, right, _ = line.box
        word = (len(line.text.split()[0]) + 1) / len(line.text) * (right - left)
        return before.box[2] + word > self._right

    def _add_paragraph(self, page: PageText, text: Text, lines: list[Line]) -> None:
        content = self.joined([line.text for line in lines])
        bullet = lines[0].bullet
        if content.strip():
            self._paragraphs.append((len(self.found), lines))
        heading = self.headings.is_heading(lines[0]) and not self.headings.is_paragraph(lines[0], content)
        if (heading and not lines[0].is_bulleted) or self._is_bookmarked(page, content):
            self._add(page, text, "Section Header", content, lines)
        elif bullet:
            # A bullet is only a mark (Markdown writes its own); a number or letter is what the text is cited by.
            self._add(page, text, "List Item", content[len(bullet):].strip() if lines[0].is_bulleted else content, lines)
        else:
            self._add(page, text, "Text", content, lines)

    @staticmethod
    def joined(lines: list[str]) -> str:
        """Lines as running text. A word cut at the line's end is made whole; a compound ("state-of-the-") keeps its
        hyphen."""
        out = ""
        for line in lines:
            if out.endswith("-") and line[:1].isalpha():
                word = out.split()[-1]
                cut = line[0].islower() and word[:-1].isalpha()
                out = (out[:-1] if cut else out) + line
            else:
                out = f"{out} {line}" if out else line
        return out

    def _add(self, page: PageText, text: Text, kind: BlockType, content: str, lines: list[Line]) -> Block:
        boxes = [line.box for line in lines]
        whole = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
        if content.strip():
            self._count[page.number] += 1
        block = Block(
            type=kind, content=content, bbox=self._bbox(page, page.shown(text, whole)), confidence="high",
            granular_confidence=GranularConfidence(parse_confidence=None, text_source="native"),
            id=f"p{page.number}-b{self._count[page.number]}",
        )
        if content.strip():
            self.found.append(block)
        return block

    @staticmethod
    def _bbox(page: PageText, box: Box) -> BBox:
        l, r = (min(max(v / page.width, 0.0), 1.0) for v in (box[0], box[2]))  # noqa: E741
        t, b = (min(max(v / page.height, 0.0), 1.0) for v in (box[1], box[3]))
        return BBox(
            left=round(l, 4), top=round(t, 4), width=round(r - l, 4), height=round(b - t, 4), page=page.number,
            original_page=page.number,
        )
