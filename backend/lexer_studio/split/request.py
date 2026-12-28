"""What a split is asked for (M6 plan, §2): the document, the categories and whether pages may match none of them."""

import hashlib
import json
import unicodedata
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from lexer_studio.config import settings
from lexer_studio.split.errors import SplitError
from lexer_studio.split.result import UNCATEGORIZED, Category
from lexer_studio.split.run import Splitter


class CategoryRules:
    """The limits on categories (D3). `check` lists every problem, each with a JSON pointer to its place."""

    MOST, NAME, DESCRIPTION, TOTAL = 20, 60, 500, 8000  # how many; characters in a name, a description, all together

    @classmethod
    def check(cls, categories: Sequence[Category]) -> list[dict[str, str]]:
        issues = []
        if not 1 <= len(categories) <= cls.MOST:
            issues.append(cls._issue("", f"Give 1 to {cls.MOST} categories."))
        seen: set[str] = set()
        for k, category in enumerate(categories):
            for field, most in (("name", cls.NAME), ("description", cls.DESCRIPTION)):
                text = getattr(category, field)
                if not 1 <= len(text) <= most:
                    issues.append(cls._issue(f"/{k}/{field}", f"The {field} must be 1 to {most} characters."))
                elif any(unicodedata.category(c) in ("Cc", "Cs") for c in text):  # the database refuses some of them
                    issues.append(cls._issue(f"/{k}/{field}", f"The {field} has a control character."))
            name = category.name.casefold()
            if name == UNCATEGORIZED:
                issues.append(cls._issue(f"/{k}/name", f'"{UNCATEGORIZED}" is reserved for pages that match none.'))
            elif name and name in seen:
                issues.append(cls._issue(f"/{k}/name", "Another category has this name."))
            seen.add(name)
        if sum(len(c.name) + len(c.description) for c in categories) > cls.TOTAL:
            issues.append(cls._issue("", f"Names and descriptions are limited to {cls.TOTAL} characters together."))
        return issues

    @staticmethod
    def _issue(path: str, message: str) -> dict[str, str]:
        return {"path": f"/categories{path}", "message": message}


class RequestBody:
    @staticmethod
    def read(body: bytes, fields: set[str]) -> dict:
        """A request's JSON object with none but these fields, or 422 invalid_request."""
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            raise SplitError.invalid("The request body must be a JSON object.")
        if unknown := sorted(set(data) - fields):
            raise SplitError.invalid(f"Unknown fields: {', '.join(unknown)}.")
        return data


@dataclass(frozen=True)
class SplitRequest:
    document_id: str
    categories: tuple[Category, ...]
    allow_uncategorized: bool = True

    @classmethod
    def read(cls, body: bytes) -> "SplitRequest":
        """From a request's body. 422 invalid_request when it has another shape, 400 invalid_categories with every
        issue when the categories break the rules. Runs of white space become one space, as in the prompts."""
        data = RequestBody.read(body, {"document_id", "categories", "allow_uncategorized"})
        document_id, categories = data.get("document_id"), data.get("categories")
        allow_uncategorized = data.get("allow_uncategorized", True)
        if not isinstance(document_id, str):
            raise SplitError.invalid("document_id must be a string.")
        if not isinstance(allow_uncategorized, bool):
            raise SplitError.invalid("allow_uncategorized must be a boolean.")
        if not isinstance(categories, list) or not all(cls._is_category(c) for c in categories):
            raise SplitError.invalid("categories must be a list of objects with a name and a description, both strings.")
        read = tuple(Category(" ".join(c["name"].split()), " ".join(c["description"].split())) for c in categories)
        if issues := CategoryRules.check(read):
            raise SplitError(400, "invalid_categories", "The categories are invalid: see issues.", issues=issues)
        return cls(document_id, read, allow_uncategorized)

    @staticmethod
    def _is_category(value) -> bool:
        return isinstance(value, dict) and set(value) == {"name", "description"} and all(
            isinstance(text, str) for text in value.values()
        )

    @staticmethod
    def model() -> str:
        """The model a split is made with, as `model@revision`."""
        return f"{settings.split_model}@{settings.split_revision}"

    def columns(self) -> dict:
        """The request as a `splits` row stores it, with what makes its result."""
        return {
            "categories": [asdict(c) for c in self.categories], "allow_uncategorized": self.allow_uncategorized,
            "model": self.model(), "splitter_version": Splitter.VERSION,
        }

    @staticmethod
    def identity(document_id: str, parse_result_id: str | None, columns: dict) -> str:
        """The hash that two requests for the same split share. Until the document's first final result exists, the
        document stands in for it."""
        same = {**columns, "parse_result": parse_result_id or f"pending:{document_id}"}
        return hashlib.sha256(json.dumps(same, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
