"""Splits a parse result into the documents inside it (M6 plan, §3). Two looks at the pages say which ones start a
document: the model's notes on windows of some 16 pages, and its answers to questions about a page and the one before
it, unless the printed page numbers join the two. The model then reasons over both looks at the whole file (outline.py)
and decides where each document starts, and after that what kind each one is. Every page is scored by how sure those
answers are. The model is Split's own (gpu/split_app.py) and sees each page's picture next to its text. Writes,
enqueues and logs nothing: that is the job's (job.py)."""

import math
from collections.abc import Callable, Sequence
from functools import partial
from itertools import pairwise

from lexer_studio.schema import ParseResponse
from lexer_studio.split.confidence import Confidence
from lexer_studio.split.model import SplitModel
from lexer_studio.split.notes import Note, PageNotes
from lexer_studio.split.numbering import PageNumbers
from lexer_studio.split.outline import Outline
from lexer_studio.split.pages import PageTexts
from lexer_studio.split.pictures import PagePictures
from lexer_studio.split.questions import BreakQuestion, CategoryQuestion
from lexer_studio.split.result import UNCATEGORIZED, Category, Segment, Split


class Splitter:
    """Splits one file. `page_image` gives the image the parse stored of a page, by its number from 1; it is called from
    several threads. `on_stage` is told what comes next: "reading", "deciding" or "naming"."""

    VERSION = 1  # goes up when the prompts or the scoring change what a split returns
    # These two turn the average of a page's three log-odds into the log-odds that it starts a document. They belong to
    # the model, the prompts and the pictures: a change to any needs a new fit (docs/m6-eval.md, "The 27B with page
    # pictures").
    SCALE, SHIFT = 1.577, 0.137
    # When the reasoning gives no answer, a page starts a document from this probability on: a missed start spoils two
    # documents, an invented one spoils one.
    STARTS = 1 / 3

    def __init__(
        self, response: ParseResponse, page_image: Callable[[int], bytes], categories: Sequence[Category],
        allow_uncategorized: bool = True, on_stage: Callable[[str], None] = lambda stage: None,
    ):
        self.count = response.usage.num_pages
        self.unread = {p.page for p in response.pages if p.error is not None}
        self.categories, self.allow_uncategorized, self.on_stage = categories, allow_uncategorized, on_stage
        self.texts = PageTexts(response)
        self.model = SplitModel(self.texts, PagePictures(page_image))

    def split(self) -> Split:
        """The documents inside the file, in page order, each with its category and every page's score: the lower of the
        category answer and the break decisions that join or cut the page. Raises models.ModelServerUnavailable,
        httpx.HTTPStatusError when the server refuses a call, and ValueError for a reply that can't be read."""
        starts, breaks = {1}, []  # breaks[k - 1]: the probability that the decision about page index k is right
        if self.count > 1:
            self.on_stage("reading")
            notes, odds = self._looks()
            self.on_stage("deciding")
            starts = self._starts(notes, odds)
            breaks = [Confidence.of_break(k + 1 in starts, odds[k - 1], notes[k]) for k in range(1, self.count)]
        documents = [range(a - 1, b - 1) for a, b in pairwise([*sorted(starts), self.count + 1])]
        self.on_stage("naming")
        kinds = self.model.all([
            partial(self.model.ask, CategoryQuestion(document, self.categories, self.allow_uncategorized))
            for document in documents
        ])
        segments = tuple(
            self._segment(document, *kind, breaks) for document, kind in zip(documents, kinds, strict=True)
        )
        return Split("partial" if self.unread else "succeeded", segments, self.model.usage)

    def _looks(self) -> tuple[list[Note], list[float | None]]:
        """What the two earlier looks take the pages for: the notes, one per page, and for each page after the first the
        log-odds that it starts a document, by the three questions; None where its printed number joins it to the page
        before."""
        prompt, windows = PageNotes(self.categories), PageNotes.windows(self.count)
        joined = PageNumbers(self.texts.within(PageTexts.PAGE_TOKENS)).carries_on()
        open_pages = [k for k, inside in enumerate(joined, 1) if not inside]
        answers = self.model.all([
            *(partial(self.model.write_notes, prompt, window) for window in windows),  # first, as they take longest
            *(partial(self.model.ask, q) for k in open_pages for q in BreakQuestion.about(k, self.categories)),
        ])
        notes, asked = answers[: len(windows)], iter(answers[len(windows) :])
        odds: list[float | None] = [None] * (self.count - 1)
        for k, three in zip(open_pages, zip(asked, asked, asked, strict=True), strict=True):
            odds[k - 1] = self.SCALE * sum(three) / 3 + self.SHIFT
        return PageNotes.merge(self.count, list(zip(windows, notes, strict=True))), odds

    def _starts(self, notes: list[Note], odds: list[float | None]) -> set[int]:
        """The pages that start a document, by number: the model's answer after reasoning over the whole file. When it
        gives none (its reply holds no list, or the outline is longer than the server takes), the three questions decide
        alone."""
        prompt = Outline(self.categories).prompt(notes, odds, self.texts.within(PageNotes.PAGE_TOKENS))
        starts = Outline.read(self.model.reason(prompt), self.count)
        if starts is None:
            cut = math.log(self.STARTS / (1 - self.STARTS))
            starts = {1} | {page for page, x in enumerate(odds, 2) if x is not None and x >= cut}
        return starts

    def _segment(self, document: range, kind: int, probability: float, breaks: list[float]) -> Segment:
        """One document's pages with their scores; `kind` is the category's index."""
        pages = []
        for k in document:
            decided = [breaks[k - 1]] if k > 0 else []
            if k == document[-1] and k < self.count - 1:  # the decision that ended the document
                decided.append(breaks[k])
            pages.append(Confidence.of_page(k + 1, probability, decided, k + 1 in self.unread))
        return Segment([*(c.name for c in self.categories), UNCATEGORIZED][kind], tuple(pages))
