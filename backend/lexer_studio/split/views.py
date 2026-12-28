"""How the API shows a split (M6 plan, §2). Each fact stands in one place, except a segment's score and confidence,
which are worked out from its pages here. Not in lexer_studio/schema.py, which is part of the parse version: a change
there ends the reuse of every stored parse."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from lexer_studio.db import Split
from lexer_studio.schema import ErrorOut, JobOut
from lexer_studio.split.confidence import Confidence
from lexer_studio.split.splits import Splits


class CategoryView(BaseModel):
    name: str
    description: str


class PageView(BaseModel):
    page: int  # from 1, as in the parse result
    # The page's number in the uploaded file, only when it is another: the parse cut a two-page spread in two.
    original_page: int | None = None
    confidence: Literal["high", "low"]  # from the fixed cut (Confidence.HIGH)
    score: float | None  # 0-1, two decimals; null when the parse could not read the page
    weakest: Literal["boundary", "category"] | None
    moved: bool | None = None  # only on a page placed by hand: it is high, with a score of 1

    @classmethod
    def of(cls, stored: dict) -> "PageView":
        return cls(**stored, confidence=Confidence.label(stored["score"]))


class SegmentView(BaseModel):
    category: str
    confidence: Literal["high", "low"]  # low when any page's is
    score: float | None  # the lowest page's
    pages: list[PageView]

    @classmethod
    def of(cls, stored: dict) -> "SegmentView":
        pages = [PageView.of(p) for p in stored["pages"]]
        return cls(
            category=stored["category"], confidence="low" if any(p.confidence == "low" for p in pages) else "high",
            score=min((p.score for p in pages if p.score is not None), default=None), pages=pages,
        )


class SplitSummary(BaseModel):
    """A split without its result: what POST returns and the list holds."""

    split_id: str
    document_id: str
    parse_result_id: str | None  # null until the document's first parse is done
    status: str  # queued | running | succeeded | partial | failed
    error: ErrorOut | None
    stale: bool  # the document has a newer final parse result, so page numbers may differ
    categories: list[CategoryView]
    allow_uncategorized: bool
    model: str
    splitter_version: int
    created_at: datetime
    finished_at: datetime | None

    @classmethod
    def of(cls, row: Split, stale: bool, **more):
        return cls(
            split_id=row.id, document_id=row.document_id, parse_result_id=row.parse_result_id, status=row.status,
            error=None if row.error is None else ErrorOut(**row.error), stale=stale,
            categories=[CategoryView(**c) for c in row.categories], allow_uncategorized=row.allow_uncategorized,
            model=row.model, splitter_version=row.splitter_version, created_at=row.created_at,
            finished_at=row.finished_at, **more,
        )


class SplitView(SplitSummary):
    segments: list[SegmentView] | None  # one per document, by their first page; null until the split is done
    usage: dict[str, int] | None
    job: JobOut

    @classmethod
    def of(cls, row: Split, stale: bool, **more) -> "SplitView":
        stored = Splits.shown(row)
        segments = None if stored is None else [SegmentView.of(s) for s in stored]
        return super().of(row, stale, segments=segments, usage=row.usage, **more)


class StartedSplit(BaseModel):
    split: SplitSummary
    job: JobOut
    reused: bool  # an existing split answered the request


class SplitList(BaseModel):
    splits: list[SplitSummary]
    next_cursor: str | None
