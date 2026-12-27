"""How sure a split is of each page (M6 plan, §3)."""

import math
from typing import Literal

from lexer_studio.split.notes import Note
from lexer_studio.split.result import Page


class Confidence:
    """Turns the model's answers into the pages' scores."""

    # How likely a break decision is right, as log-odds: this much, plus how far each earlier look agrees with it, in
    # log-odds of at most AGREES. Fitted on the 23 older bundles (docs/m6-eval.md, "In the engine").
    RIGHT, PAIR_WEIGHT, NOTE_WEIGHT, AGREES = 1.332, 0.75, 0.192, 5.0
    HIGH = 0.90  # a page is "high" from this score on, as in the measurements
    NUMBERED = -math.log(99)  # the log-odds given to a page that its printed number joins to the page before

    @classmethod
    def of_break(cls, starts: bool, odds: float | None, note: Note) -> float:
        """The probability that a break decision is right, from how far the two earlier looks agree with it."""
        side = 1 if starts else -1
        pair = cls.NUMBERED if odds is None else odds
        seen = math.log(max(note.new, 1e-6) / max(1 - note.new, 1e-6))
        pair, seen = (side * max(-cls.AGREES, min(cls.AGREES, x)) for x in (pair, seen))
        return 1 / (1 + math.exp(-(cls.RIGHT + cls.PAIR_WEIGHT * pair + cls.NOTE_WEIGHT * seen)))

    @staticmethod
    def of_page(page: int, category: float, breaks: list[float], unread: bool) -> Page:
        """The lower of the category answer and the break decisions that join or cut the page."""
        if unread:
            return Page(page, None, None)
        boundary = min(breaks, default=math.inf)
        weakest = "category" if category <= boundary else "boundary"
        return Page(page, round(min(category, boundary), 2), weakest)

    @classmethod
    def label(cls, score: float | None) -> Literal["high", "low"]:
        """A page the parse could not read has no score, and is low."""
        return "high" if score is not None and score >= cls.HIGH else "low"
