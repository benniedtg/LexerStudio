"""The order a page is read in."""

from collections import Counter
from statistics import median

from lexer_studio.fastmode.piece import Line, Piece


class Layout:
    """Splits a page's pieces into the parts a person reads one after the other: the left column before the right one,
    a box beside another after it. A table's columns are never split: its rows belong together.

    `height` is the usual height of the page's characters; distances are multiples of it."""

    MIN_LINES = 4  # on each side of a gutter
    MIN_BOX_LINES = 3
    MAX_DEPTH = 4
    FILL = 0.7  # of a column's width: prose fills it nearly edge to edge, a table's cells do not
    SPLIT = 0.3  # of a side's lines: with more of them in several pieces, the side is a table's columns
    CROSSED = 0.6  # of the pieces: with more of them across the gutter, there is none
    SIDE = 0.2  # of the width: a gutter closer to the edge than this is an indent or a margin
    BOX_GAP = 1.5
    ALIGNED = 0.75  # of a side's lines with a line beside them: rows of one table, not two boxes
    BAND_GAP = 0.6  # a blank strip this high ends a band
    SLACK = 2  # points a line may stick out into the gutter

    def __init__(self, height: float):
        self.height = height

    def columns(self, pieces: list[Piece], depth: int = 0) -> list[list[Piece]]:
        """The page cut at its gutters. What runs across a gutter (a title, a wide figure's caption) is read between
        the columns above it and those below."""
        if not pieces:
            return []
        x = self._gutter(pieces) if depth < self.MAX_DEPTH and len(pieces) >= 2 * self.MIN_LINES else None
        if x is None:
            return [pieces]
        rest = [p for p in pieces if not self._crosses(p, x)]
        out: list[list[Piece]] = []
        across: list[Piece] = []
        for p in [*sorted((p for p in pieces if self._crosses(p, x)), key=lambda p: p.middle), None]:
            above = [q for q in rest if p is None or q.middle < p.t]
            lead = self._lead(above, x) if p is not None else []
            above = self._without(above, lead)
            if above:
                if across:
                    out.append(across)
                    across = []
                rest = self._without(rest, above)
                out += self.columns([q for q in above if q.l < x - self.SLACK], depth + 1)
                out += self.columns([q for q in above if q.l >= x - self.SLACK], depth + 1)
            if p is not None:
                beside = [q for q in rest if p.beside(q)]
                rest = self._without(self._without(rest, beside), lead)
                across += [*lead, p, *beside]
        if across:
            out.append(across)
        return out

    def boxes(self, pieces: list[Piece]) -> list[list[Piece]]:
        """A column cut where short texts stand side by side (a buyer's address beside the order's details)."""
        out: list[list[Piece]] = []
        plain: list[Piece] = []
        for band in self._bands(pieces):
            x = self._box_edge(band)
            if x is None:
                plain += band
                continue
            if plain:
                out.append(plain)
                plain = []
            out += self.boxes([p for p in band if p.l < x]) + self.boxes([p for p in band if p.l >= x])
        return [*out, plain] if plain else out

    def _lead(self, above: list[Piece], x: float) -> list[Piece]:
        """The line over a full-width text that belongs to it and not to the column it stands under, such as the
        heading of a list below two columns: on its own under a blank strip, with nothing beside it."""
        bands = self._bands(above)
        if len({p.l >= x - self.SLACK for band in bands[:-1] for p in band}) < 2:  # not under two columns
            return []
        last = bands[-1]
        return last if len({p.l >= x - self.SLACK for p in last}) == 1 and len(Line.group(last)) == 1 else []

    @staticmethod
    def _without(pieces: list[Piece], taken: list[Piece]) -> list[Piece]:
        ids = {id(p) for p in taken}
        return [p for p in pieces if id(p) not in ids]

    def _crosses(self, p: Piece, x: float) -> bool:
        return p.l < x - self.SLACK and p.r > x + self.SLACK

    def _gutter(self, pieces: list[Piece]) -> float | None:
        """Where the right-hand column starts, or None when the pieces are one column (or a table)."""
        left, right = min(p.l for p in pieces), max(p.r for p in pieces)
        width = right - left
        if width < 20 * self.height:
            return None
        starts = Counter(round(p.l / 3) for p in pieces if left + self.SIDE * width < p.l < right - self.SIDE * width)
        best: tuple[float, float] | None = None
        for start, _ in starts.most_common(12):
            x = 3 * start - 1.5
            before = [p for p in pieces if p.l < x - self.SLACK and p.r <= x + self.SLACK]
            after = [p for p in pieces if p.l >= x - self.SLACK]
            crossing = len(pieces) - len(before) - len(after)
            if min(len(before), len(after)) < self.MIN_LINES or crossing > self.CROSSED * len(pieces):
                continue
            overlap = min(max(p.b for p in s) for s in (before, after)) - max(min(p.t for p in s) for s in (before, after))
            if overlap < 3 * self.height:
                continue
            sides = Line.group(before), Line.group(after)
            if not (self._prose(sides[0], x - left) and self._prose(sides[1], right - x)):
                continue
            score = min(len(lines) for lines in sides) - 0.5 * crossing
            if best is None or score > best[0]:
                best = score, x
        return best[1] if best else None

    def _prose(self, lines: list[Line], width: float) -> bool:
        """Whether the lines are a column of running text: most of them whole, and as wide as the column."""
        if len(lines) < self.MIN_LINES or sum(line.is_row for line in lines) > self.SPLIT * len(lines):
            return False
        return median(sum(p.r - p.l for p in line.pieces) for line in lines) >= self.FILL * width

    def _bands(self, pieces: list[Piece]) -> list[list[Piece]]:
        """The pieces between one blank strip and the next, from top to bottom."""
        out: list[list[Piece]] = []
        bottom = float("-inf")
        for p in sorted(pieces, key=lambda p: p.t):
            if p.t - bottom > self.BAND_GAP * self.height:
                out.append([])
            out[-1].append(p)
            bottom = max(bottom, p.b)
        return out

    def _box_edge(self, band: list[Piece]) -> float | None:
        """Where the right-hand one of two boxes starts: no piece crosses the gap before it, both sides have a few
        lines, and those lines do not pair up into rows."""
        best: tuple[float, float] | None = None
        reach = float("-inf")
        for p in sorted(band, key=lambda p: p.l):
            if p.l - reach >= self.BOX_GAP * self.height and (best is None or p.l - reach > best[0]):
                before, after = [q for q in band if q.l < p.l], [q for q in band if q.l >= p.l]
                if before and self._apart(Line.group(before), Line.group(after)):
                    best = p.l - reach, p.l
            reach = max(reach, p.r)
        return best[1] if best else None

    def _apart(self, before: list[Line], after: list[Line]) -> bool:
        if min(len(before), len(after)) < self.MIN_BOX_LINES:
            return False
        paired = [
            sum(any(line.main.beside(other.main) and abs(line.main.middle - other.main.middle) < 0.25 * self.height
                    for other in others) for line in lines) / len(lines)
            for lines, others in ((before, after), (after, before))
        ]
        return max(paired) < self.ALIGNED
