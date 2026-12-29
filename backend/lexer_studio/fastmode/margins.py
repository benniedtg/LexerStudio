"""Running headers, footers and page numbers."""

import re
from collections import Counter

from lexer_studio.fastmode.piece import Line, Piece
from lexer_studio.fastmode.reader import PageText


class Margins:
    """The lines at the top and bottom of the pages that are not part of the text. A margin ends with a line set off
    from the text that is a page number, or that comes back on page after page: the same words (numbers apart), or any
    words in the same place. Every line further out belongs to the margin too."""

    ZONE = 0.13  # of the page's height, at each end
    LINES = 3  # at each end that can be one
    MIN_PAGES = 3
    SHARE = 0.4  # of the pages: how many must have a line there, for a line whose words change
    SET_OFF = 0.8  # line heights between such a line and the text
    PLACE = 3  # points: lines this close stand in the same place

    NUMBER = re.compile(r"[\W_]*(?:page\s*)?(?:\d{1,4}|[ivxlc]{1,7})(?:\s*(?:of|/)\s*\d{1,4})?[\W_]*", re.I)

    def __init__(self, pages: list[PageText], large: float):
        """`large`: a line this high is a heading; one that starts a page stands where a running header would."""
        self._large = large
        self._ends = {page.number: self._candidates(page) for page in pages if page.texts}
        self._words: Counter = Counter()
        self._places: Counter = Counter()
        for ends in self._ends.values():
            self._words.update({key for end, line, _ in ends for key in self._word_keys(end, line)})
            self._places.update({key for end, line, off in ends if off for key in self._place_keys(end, line)})
        self._enough = max(self.MIN_PAGES, self.SHARE * len(self._ends))

    def split(self, page: PageText) -> tuple[list[Line], list[Piece], list[Line]]:
        """The page's header lines, the pieces of its text, and its footer lines."""
        found: dict[str, list[Line]] = {"top": [], "bottom": []}
        for end, lines in found.items():
            near = [(line, off) for at, line, off in self._ends.get(page.number, []) if at == end]
            last = max((k for k, (line, off) in enumerate(near) if off and self._repeats(end, line)), default=-1)
            lines += [line for line, _ in near[:last + 1]]
        taken = {id(p) for lines in found.values() for line in lines for p in line.pieces}
        body = [p for p in page.texts[0].pieces if id(p) not in taken] if page.texts else []
        return found["top"], body, sorted(found["bottom"], key=lambda line: line.box[1])

    def _repeats(self, end: str, line: Line) -> bool:
        return (
            self.NUMBER.fullmatch(line.text) is not None
            or max(self._words[key] for key in self._word_keys(end, line)) >= self.MIN_PAGES
            or max(self._places[key] for key in self._place_keys(end, line)) >= self._enough
        )

    def _candidates(self, page: PageText) -> list[tuple[str, Line, bool]]:
        """The first and last lines of the page, from its edge inwards: which end, the line, and whether it is set off
        from the next one. A heading ends them."""
        text = page.texts[0]
        lines = Line.group(text.pieces)
        lines.sort(key=lambda line: line.box[1])
        out = []
        for end, near in (("top", lines), ("bottom", lines[::-1])):
            for k, line in enumerate(near[:self.LINES]):
                _, top, _, bottom = line.box
                if (bottom > self.ZONE * text.height) if end == "top" else (top < (1 - self.ZONE) * text.height):
                    break
                if line.main.size >= self._large:
                    break
                following = near[k + 1].box if k + 1 < len(near) else None
                gap = float("inf") if following is None else following[1] - bottom if end == "top" else top - following[3]
                out.append((end, line, gap >= self.SET_OFF * line.main.size))
        return out

    def _word_keys(self, end: str, line: Line) -> list[tuple]:
        words = re.sub(r"\d+", "#", line.text.lower())
        return [(end, words, place) for place in self._near(line)] if len(words) > 1 else [()]

    def _place_keys(self, end: str, line: Line) -> list[tuple]:
        return [(end, place) for place in self._near(line)]

    def _near(self, line: Line) -> list[int]:
        """The line's place on the page in steps of PLACE points, with the next one so that a rounding edge between
        two pages' lines does not part them."""
        step = line.box[1] / self.PLACE
        return [int(step), int(step + 0.5)] if int(step) != int(step + 0.5) else [int(step), int(step) - 1]
