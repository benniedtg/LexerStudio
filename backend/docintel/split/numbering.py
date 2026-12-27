"""Printed page numbers: which pages carry on the numbering of a page before them. On M6's tuning half this was right
for 284 of 284 pages (docs/m6-eval.md), where the model, given the same numbers, often called the page a new
document."""

import re
from collections import Counter


class PageNumbers:
    """The page numbers printed on a file's pages, from the pages' texts."""

    GAP = 3  # sheets between two numbers of one run; the sheets between them may show none
    MISSING = 1  # numbers a run may skip, as when only the fronts were scanned
    # A numbering on this share of the file's sheets was stamped on the whole file, across its documents. In the 43
    # measured bundles such stamps were read on 79% of the sheets or more, and one document's own numbers on 63% at
    # most.
    WIDE = 0.7

    # "3/4" counts only after the word "page": by itself it may be a date, and receipts of 4/12 and 5/12 are two
    # documents
    _OF = re.compile(
        r"(?<![\d/.,-])(\d{1,3})\s*of\s*(\d{1,3})(?![\d/.,-])|\bpage\s*:?\s*(\d{1,3})\s*/\s*(\d{1,3})(?![\d/.,-])",
        re.IGNORECASE,
    )
    _PAGE = re.compile(r"\bpage\s*:?\s*(\d{1,3})\b(?!\s*(?:of|/))", re.IGNORECASE)
    _ALONE = re.compile(r"[\s\-–—|.]*(\d{1,3})[\s\-–—|.]*")

    def __init__(self, texts: list[str]):
        self.numbers = self._without_stamps([self._printed(text) for text in texts])  # per page {total: number}

    def carries_on(self) -> list[bool]:
        """For each page after the first, whether it lies inside a run of page numbers that began on a page before
        it."""
        n = len(self.numbers)
        inside = [False] * max(0, n - 1)
        for j in range(1, n):
            for i in range(j - 1, max(-1, j - 1 - self.GAP), -1):
                if any(1 in page.values() for page in self.numbers[i + 1 : j + 1]):
                    break  # a page 1 in between starts another document
                if self._runs_on(i, j):
                    inside[i:j] = [True] * (j - i)
                    break
        return inside

    def _runs_on(self, i: int, j: int) -> bool:
        """Whether a number on page index `j` fits one on page index `i` before it."""
        before = self.numbers[i]
        return any(
            total in before and j - i <= number - before[total] <= j - i + self.MISSING
            for total, number in self.numbers[j].items()
        )

    def _without_stamps(self, numbers: list[dict[int, int]]) -> list[dict[int, int]]:
        n = len(numbers)
        offsets = Counter((total, number - k) for k, page in enumerate(numbers) for total, number in page.items())
        wide = {offset for offset, count in offsets.items() if n > 3 and count >= self.WIDE * n}
        return [
            {total: number for total, number in page.items() if total != n and (total, number - k) not in wide}
            for k, page in enumerate(numbers)
        ]

    @classmethod
    def _printed(cls, text: str) -> dict[int, int]:
        """The page numbers a page text shows in its headers, its footers and its first and last two lines: {total:
        number}, total 0 when only the number is printed."""
        lines = [line for line in text.split("\n") if line.strip()]
        edges = [line for line in lines if line.startswith(("Header:", "Footer:"))]
        body = [line for line in lines if line not in edges]
        found: dict[int, int] = {}
        for line in [*edges, *body[:2], *body[-2:]]:
            content, edge = line.split(": ", 1)[-1], line in edges
            if edge or len(content) < 60:
                for match in cls._OF.finditer(content):
                    number, total = (int(g) for g in match.groups() if g is not None)
                    if 1 <= number <= total and total > 1:
                        found.setdefault(total, number)
                for match in cls._PAGE.finditer(content):
                    found.setdefault(0, int(match[1]))
            if (alone := cls._ALONE.fullmatch(content)) and (edge or len(lines) > 3):
                found.setdefault(0, int(alone[1]))
        return found
