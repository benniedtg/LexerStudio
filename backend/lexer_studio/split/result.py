"""What a split is asked for and what it gives back (M6 plan, §2)."""

from dataclasses import dataclass
from typing import Literal

from lexer_studio.extract.context import _collapse

UNCATEGORIZED = "uncategorized"  # the category of a document that is none of the user's kinds


@dataclass(frozen=True)
class Category:
    name: str
    description: str

    @property
    def line(self) -> str:
        """As the prompts name it: "name: description", on one line."""
        return f"{_collapse(self.name)}: {_collapse(self.description)}"


@dataclass(frozen=True)
class Page:
    page: int  # from 1
    score: float | None  # 0-1, two decimals; None when the parse could not read the page
    weakest: Literal["boundary", "category"] | None  # None when score is


@dataclass(frozen=True)
class Segment:
    category: str  # one of the names, or UNCATEGORIZED
    pages: tuple[Page, ...]  # consecutive

    @property
    def score(self) -> float | None:
        return min((p.score for p in self.pages if p.score is not None), default=None)


@dataclass(frozen=True)
class Split:
    status: Literal["succeeded", "partial"]  # partial when any page could not be read
    segments: tuple[Segment, ...]  # every page exactly once, in order
    usage: dict[str, int]  # {"calls", "prompt_tokens", "completion_tokens"}; answered calls only
