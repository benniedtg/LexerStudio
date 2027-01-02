"""What the reader builds a page from: pieces of text, and the lines they stand on."""

import re
from dataclasses import dataclass, field
from functools import cached_property

Box = tuple[float, float, float, float]  # left, top, right, bottom in points, top-left origin


@dataclass(slots=True)
class Piece:
    """Characters printed next to each other on one line: a word, a phrase or a whole line of prose. A gap wider than
    a word space ends it, so a table's cells are pieces of their own. Its box is in the frame where it reads left to
    right."""

    text: str
    l: float  # noqa: E741
    t: float
    r: float
    b: float
    size: float = 0  # the characters' mean height: one tall symbol does not change it
    bold: bool = False
    italic: bool = False

    @property
    def middle(self) -> float:
        return (self.t + self.b) / 2

    def beside(self, other: "Piece") -> bool:
        """Whether both stand on one line: they overlap by half the lower one's height."""
        return min(self.b, other.b) - max(self.t, other.t) >= 0.5 * min(self.b - self.t, other.b - other.t)


@dataclass
class Line:
    """The pieces on one line, left to right."""

    pieces: list[Piece]
    bullet: str = field(init=False, default="")  # the list marker the line starts with, "" for none

    # The last five symbols are the private characters Word's own bullets have in a PDF (Symbol and Wingdings).
    BULLET = re.compile(r"[•●○▪■□◦‣∙·–—*➢✓\uf0b7\uf0a7\uf0d8\uf0fc\uf076-](?=\s|$)")
    NUMBER = re.compile(r"(?:\(?(?:\d{1,3}|[a-z]{1,2}|[ivx]{1,5})\)|\([A-Z]{1,2}\)|\d{1,3}\.)(?=\s|$)")
    # "2.1", "S7.2", "A", "IV."
    LABEL = re.compile(r"(?:[A-Z]?\d{1,3}(?:\.\d{1,3})*\.?|[A-Z](?:\.\d{1,3})*\.?|[IVX]{1,5}\.)$")

    def __post_init__(self):
        first = self.pieces[0].text
        found = self.BULLET.match(first) or self.NUMBER.match(first)
        if found:
            self.bullet = found[0]
        elif first == "o" and len(self.pieces) > 1:  # Word's second-level bullet: the letter, set apart from its text
            self.bullet = first

    @classmethod
    def group(cls, pieces: list[Piece]) -> "list[Line]":
        """Pieces as lines, top to bottom."""
        rows: list[list[Piece]] = []
        tallest: list[Piece] = []  # of each row
        for p in sorted(pieces, key=lambda p: p.middle):
            for k in range(len(rows) - 1, max(-1, len(rows) - 6), -1):  # a raised or lowered piece can come lines late
                if p.beside(tallest[k]) and not cls._under(p, rows[k], tallest[k]):
                    rows[k].append(p)
                    if p.b - p.t > tallest[k].b - tallest[k].t:
                        tallest[k] = p
                    break
            else:
                rows.append([p])
                tallest.append(p)
        return [cls(sorted(row, key=lambda p: p.l)) for row in rows]

    @staticmethod
    def _under(p: Piece, row: list[Piece], tallest: Piece) -> bool:
        """Whether the piece stands under one of the row's: a large text beside two lines overlaps both. A small one
        can be a subscript under its superscript."""
        return p.size >= 0.7 * tallest.size and any(
            min(p.r, q.r) - max(p.l, q.l) > 0.5 * min(p.r - p.l, q.r - q.l) and not p.beside(q) for q in row
        )

    @cached_property
    def box(self) -> Box:
        return (
            self.pieces[0].l, min(p.t for p in self.pieces), max(p.r for p in self.pieces),
            max(p.b for p in self.pieces),
        )

    @cached_property
    def main(self) -> Piece:
        return max(self.pieces, key=lambda p: len(p.text))

    @cached_property
    def text(self) -> str:
        return " ".join(p.text for p in self.pieces)

    @property
    def is_bulleted(self) -> bool:
        """Whether its list marker is a symbol, and not a number or a letter in order."""
        return bool(self.bullet) and self.bullet[-1] not in ")."

    @cached_property
    def is_row(self) -> bool:
        """Whether the line holds cells side by side. A list marker or a heading's number set apart from its text is
        not a cell."""
        first = self.pieces[0].text
        if len(self.pieces) == 2 and (first == self.bullet or self.LABEL.match(first)):
            return not self.pieces[1].text[0].isalpha() and first != self.bullet
        return len(self.pieces) > 1
