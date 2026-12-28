"""A page moved by hand: the model proposes the split, and a person has the last word on it (M6 plan, §2)."""

from collections.abc import Iterable
from dataclasses import dataclass

from lexer_studio.split.errors import SplitError
from lexer_studio.split.request import RequestBody


@dataclass(frozen=True)
class Move:
    """Page `page` joins the document that holds `with_page`, or becomes a new document of `category`. One page at a
    time, so that every page stays in exactly one document whatever is sent."""

    page: int
    with_page: int | None = None
    category: str | None = None

    @classmethod
    def read(cls, body: bytes) -> "Move":
        data = RequestBody.read(body, {"page", "with_page", "category"})
        page, with_page, category = data.get("page"), data.get("with_page"), data.get("category")
        if type(page) is not int:
            raise SplitError.invalid("page must be a page number.")
        if (with_page is None) == (category is None):
            raise SplitError.invalid("Give either with_page, a page of the document to join, or category, for a new document.")
        if with_page is not None and type(with_page) is not int:
            raise SplitError.invalid("with_page must be a page number.")
        if category is not None and not isinstance(category, str):
            raise SplitError.invalid("category must be a string.")
        return cls(page, with_page, category)

    def apply(self, segments: list[dict], categories: Iterable[str]) -> list[dict]:
        """The segments, as a `splits` row stores them, after the move: pages in order in each, and the segments by their
        first page. A moved page is certain, as a person placed it."""
        holder = {p["page"]: segment for segment in segments for p in segment["pages"]}
        for page in (self.page, self.with_page):
            if page is not None and page not in holder:
                raise SplitError.invalid(f"The split has no page {page}.")
        source = holder[self.page]
        if self.with_page is not None:
            target = holder[self.with_page]
            if target is source:
                return segments
        elif self.category not in categories:
            raise SplitError.invalid("category must be one of the split's categories.")
        elif source["category"] == self.category and len(source["pages"]) == 1:
            return segments
        else:
            target = {"category": self.category, "pages": []}
        moved = next(p for p in source["pages"] if p["page"] == self.page)
        moved = moved | {"score": 1.0, "weakest": None, "moved": True}
        out = []
        for segment in segments if self.with_page is not None else [*segments, target]:
            pages = [p for p in segment["pages"] if p["page"] != self.page] + ([moved] if segment is target else [])
            if pages:
                out.append({"category": segment["category"], "pages": sorted(pages, key=lambda p: p["page"])})
        return sorted(out, key=lambda segment: segment["pages"][0]["page"])
