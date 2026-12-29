"""A part of the page as fixed-width text, laid out as printed."""

from collections import defaultdict
from statistics import median

from lexer_studio.fastmode.piece import Line, Piece


class Grid:
    """Each piece goes to the text column its position gives. Pieces that share an edge on several lines, a table's
    column, share a text column too: names line up on the left, numbers on the right, however long the texts before
    them are. (The idea of LiteParse's grid projection; docs/fast-mode.md.)"""

    EDGE = 1.5  # points: edges this close are one
    GAP = 2  # spaces between two pieces, at least
    MAX_INDENT = 8
    PASSES = 10  # a shared edge moves right until no piece before it is in the way
    BLANK = 0.5  # a gap this much higher than the usual one, in line heights, shows as a blank line

    def __init__(self, character_width: float):
        self.width = max(1.0, character_width)

    @classmethod
    def fit(cls, pieces: list[Piece]) -> "Grid":
        """A grid as fine as the page's text."""
        widths = [(p.r - p.l) / len(p.text) for p in pieces if len(p.text) > 2]
        return cls(median(widths) if widths else 5.0)

    def text(self, lines: list[Line]) -> str:
        """The lines, with a blank one where the page leaves more room than between its other lines."""
        rows = self.rows(lines)
        gaps = [b.box[1] - a.box[3] for a, b in zip(lines, lines[1:])]
        usual = median(gaps) if gaps else 0
        out = rows[:1]
        for line, gap, row in zip(lines[1:], gaps, rows[1:]):
            if gap > usual + self.BLANK * line.main.size:
                out.append("")
            out.append(row)
        return "\n".join(out)

    def rows(self, lines: list[Line]) -> list[str]:
        """One text row for each line."""
        if not lines:
            return []
        origin = min(line.pieces[0].l for line in lines)
        if all(len(line.pieces) == 1 for line in lines):  # running text: only its indents
            return [" " * min(self.MAX_INDENT, self._column(line.pieces[0].l - origin)) + line.text for line in lines]
        edges = self._edges(lines)
        columns, restless = self._settled(lines, edges, origin)
        while restless:
            # Texts printed over each other (a figure's labels) can push two edges in turn, for ever: their pieces
            # are placed each on its own. Every round leaves fewer shared edges, so this ends.
            edges = {piece: ("left", -piece) if edge in restless else edge for piece, edge in edges.items()}
            columns, restless = self._settled(lines, edges, origin)
        out = []
        for line in lines:
            row = ""
            for p in line.pieces:
                side, _ = edge = edges[id(p)]
                start = columns[edge] - (len(p.text) if side == "right" else 0)
                row = row.ljust(max(start, len(row) + self.GAP if row else 0)) + p.text
            out.append(row)
        return out

    def _column(self, distance: float) -> int:
        return round(distance / self.width)

    def _edges(self, lines: list[Line]) -> dict[int, tuple[str, int]]:
        """The edge each piece (by id) is placed by: the one it shares with most lines, its left one if equal."""
        shared: dict[tuple[str, int], set[int]] = defaultdict(set)
        for n, line in enumerate(lines):
            for p in line.pieces:
                shared["left", round(p.l / self.EDGE)].add(n)
                shared["right", round(p.r / self.EDGE)].add(n)
        out = {}
        for line in lines:
            for p in line.pieces:
                left, right = ("left", round(p.l / self.EDGE)), ("right", round(p.r / self.EDGE))
                out[id(p)] = right if len(shared[right]) > len(shared[left]) else left
        return out

    def _settled(
        self, lines: list[Line], edges: dict[int, tuple[str, int]], origin: float
    ) -> tuple[dict[tuple[str, int], int], set[tuple[str, int]]]:
        """The text column of each edge: where its position puts it, moved right as far as any of its lines needs. Also
        the edges that were still moving at the end."""
        columns: dict[tuple[str, int], int] = {}
        moved: set[tuple[str, int]] = set()
        for _ in range(self.PASSES):
            moved = set()
            for line in lines:
                room = 0  # the first column the next piece may start in
                for p in line.pieces:
                    side, _ = edge = edges[id(p)]
                    length = len(p.text) if side == "right" else 0
                    at = columns.get(edge)
                    if at is None:
                        at = self._column((p.r if side == "right" else p.l) - origin)
                    at = max(at, room + length)
                    if columns.get(edge) != at:
                        columns[edge] = at
                        moved.add(edge)
                    room = at - length + len(p.text) + self.GAP
            if not moved:
                break
        return columns, moved
