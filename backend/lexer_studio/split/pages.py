"""A short text for each page of a parse result: what Split's prompts read (M6 plan, §3). Headers, footers, the top of
the page and its last lines are what say where a document starts and ends, so those are what a long page keeps."""

import math
from dataclasses import dataclass
from functools import lru_cache

from lexer_studio.extract.context import _MODEL_FIGURE, _collapse, _figure_parts, _table_lines
from lexer_studio.retrieval.chunking import _Table
from lexer_studio.schema import Block, ParseResponse


@dataclass(frozen=True)
class Line:
    """One line of a page's text and what it costs in a prompt."""

    text: str  # "Label: text"
    ratio: float  # prompt tokens per character

    @property
    def tokens(self) -> int:
        return math.ceil((len(self.text) + 1) * self.ratio)  # the newline counts: the sum covers the joined text

    def cut(self, room: int, keep_end: bool = False) -> "Line | None":
        """The line within `room` tokens: whole, or its label with the start (or end) of its text; None if no text
        fits."""
        if self.tokens <= room:
            return self
        label, _, text = self.text.partition(": ")
        head = f"{label}: ... " if keep_end else f"{label}: "
        size = int(room / self.ratio - 1e-9) - 1 - len(head)
        if size <= 0:
            return None
        return Line(head + (text[-size:] if keep_end else text[:size]), self.ratio)


class PageTexts:
    """The texts of a file's pages. Unlike `document_view` they keep headers that repeat across pages. Every line starts
    with a label or is "[...]", so no page text can close a ``` fence."""

    PAGE_TOKENS = 800
    # Prompt tokens per character, measured on Extract's prompts. An estimate is enough: a prompt that turns out too
    # long is sent again with less text (model.py).
    TOKENS_PER_CHAR, TABLE_TOKENS_PER_CHAR = 0.33, 0.47
    NO_TEXT = "(no text on this page)"
    CUT = Line("[...]", TOKENS_PER_CHAR)

    def __init__(self, response: ParseResponse):
        self.count = response.usage.num_pages
        self._headers: list[list[Line]] = [[] for _ in range(self.count)]
        self._body: list[list[Line]] = [[] for _ in range(self.count)]
        self._footers: list[list[Line]] = [[] for _ in range(self.count)]
        parts = {"Header": self._headers, "Footer": self._footers}
        for chunk in response.result.chunks:
            for block in chunk.blocks:
                parts.get(block.type, self._body)[block.bbox.page - 1] += self._lines(block)
        self.within = lru_cache(maxsize=None)(self._within)

    def _within(self, budget: int) -> list[str]:
        """One text per page, in page order: the headers, the body in reading order, then the footers, within `budget`
        estimated tokens."""
        return [self._page(k, budget) for k in range(self.count)]

    def _lines(self, block: Block) -> list[Line]:
        """The block's lines as `document_view` renders them, without ids."""
        ratio = self.TABLE_TOKENS_PER_CHAR if block.type == "Table" else self.TOKENS_PER_CHAR
        described = block.description or block.figure_text or block.chart
        if block.type == "Figure" and described and (parts := _figure_parts(block)):
            return [Line(f"{_MODEL_FIGURE}: {parts}", ratio)]
        if block.type == "Table" and (table := _Table.of(block)) is not None:
            return [Line(line.text.removeprefix(f"[{line.id}] "), ratio) for line in _table_lines(block, table)]
        text = _collapse(block.content)
        return [Line(f"{block.type}: {text}", ratio)] if text else []

    def _page(self, k: int, budget: int) -> str:
        headers, body, footers = self._headers[k], self._body[k], self._footers[k]
        every = headers + body + footers
        if not every:
            return self.NO_TEXT
        if self._cost(every) <= budget:
            return "\n".join(line.text for line in every)
        quarter = budget // 4
        edges = self._share(headers + footers, quarter)
        room = budget - self.CUT.tokens - self._cost(edges)
        tail, start = self._tail(body, room, quarter)
        top = self._top(body[:start], room - self._cost(tail))
        out = [*edges[: len(headers)], *top, self.CUT, *tail, *edges[len(headers) :]]
        return "\n".join(line.text for line in out if line)

    def _tail(self, body: list[Line], room: int, quarter: int) -> tuple[list[Line], int]:
        """The body's last lines within a quarter of the budget, and the index they start at: never the first line,
        which the top takes."""
        start, used = len(body), 0
        while start > 1 and used + body[start - 1].tokens <= quarter:
            start -= 1
            used += body[start].tokens
        tail = body[start:]
        if not tail and len(body) > 1:  # the last line alone is over a quarter: its end, with what the rest leaves free
            spare = room - self._cost(body[:-1])
            if last := body[-1].cut(min(room, max(quarter, spare)), keep_end=True):
                tail, start = [last], len(body) - 1
        return tail, start

    @staticmethod
    def _top(lines: list[Line], room: int) -> list[Line]:
        """The first of the lines that fit, the last of them cut short."""
        top = []
        for line in lines:
            kept = line.cut(room)
            if kept:
                top.append(kept)
                room -= kept.tokens
            if kept is not line:
                break
        return top

    @staticmethod
    def _share(lines: list[Line], room: int) -> list[Line | None]:
        """The headers and footers within `room`: the short ones whole and the rest cut to equal shares, so that one
        long header can't push out the page number in the footer."""
        kept: list[Line | None] = [None] * len(lines)
        for done, i in enumerate(sorted(range(len(lines)), key=lambda i: lines[i].tokens)):
            kept[i] = lines[i].cut(room // (len(lines) - done))
            room -= kept[i].tokens if kept[i] else 0
        return kept

    @staticmethod
    def _cost(lines: list[Line | None]) -> int:
        return sum(line.tokens for line in lines if line)
