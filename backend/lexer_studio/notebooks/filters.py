"""The filters of a notebook search or chat message: conditions on a file's tags and properties."""

import math
import operator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import ClassVar

from sqlalchemy import Numeric, case, func

from lexer_studio.db import Document
from lexer_studio.notebooks.errors import NotebookError
from lexer_studio.notebooks.tags import FileTags
from lexer_studio.schema import RENAMED_MODES


@dataclass(frozen=True)
class Filter:
    """A validated condition, its value ready for SQL: a number is a Decimal, a time a datetime, a boolean the text
    `true` or `false` (as a tag's JSON reads as text)."""

    MOST = 10  # filters of one search
    MAX_VALUES = 100  # in an `in` or `nin`
    OPS = ("eq", "ne", "gt", "gte", "lt", "lte", "in", "nin", "prefix")
    COMPARE: ClassVar[dict] = {
        "eq": operator.eq, "ne": operator.ne, "gt": operator.gt, "gte": operator.ge, "lt": operator.lt,
        "lte": operator.le,
    }
    # The value type each `file.*` field takes; a tag's type is its value's.
    FILE_FIELDS: ClassVar[dict] = {
        "file.path": "string", "file.type": "string", "file.pages": "number", "file.uploaded_at": "time",
        "file.mode": "string", "file.title": "string",
    }

    field: str
    op: str
    kind: str  # string | number | boolean | time
    value: object  # a list for `in` and `nin`

    @classmethod
    def read_all(cls, raw) -> list["Filter"]:
        """`filters` of a search: at most 10 {field, op, value}, all of which must hold. A bad one is `invalid_filter`,
        naming its position."""
        if raw is None:
            return []
        if not isinstance(raw, list) or len(raw) > cls.MOST:
            raise NotebookError.invalid(f"filters must be a list of at most {cls.MOST}.", "invalid_filter")
        return [cls._read(i, item) for i, item in enumerate(raw)]

    @classmethod
    def _read(cls, i: int, raw) -> "Filter":
        def bad(message: str) -> NotebookError:
            return NotebookError.invalid(f"filters[{i}]: {message}", "invalid_filter")

        if not isinstance(raw, dict) or set(raw) != {"field", "op", "value"}:
            raise bad("needs exactly field, op and value.")
        field, op, value = raw["field"], raw["op"], raw["value"]
        if not isinstance(field, str):
            raise bad("field must be a string.")
        kind = cls.FILE_FIELDS.get(field)
        if kind is None and not (field.startswith("tags.") and FileTags.KEY.fullmatch(field[5:])):
            fields = ", ".join(cls.FILE_FIELDS)
            raise bad(f"field must be tags.<key> (a key of [a-z0-9_]{{1,40}}) or one of {fields}.")
        if op not in cls.OPS:
            raise bad(f"op must be one of {', '.join(cls.OPS)}.")
        if op == "prefix" and field != "file.path":
            raise bad("prefix applies to file.path only.")
        many = op in ("in", "nin")
        values = value if many else [value]
        if many and not (isinstance(value, list) and 1 <= len(value) <= cls.MAX_VALUES):
            raise bad(f"value must be a list of 1 to {cls.MAX_VALUES} values for {op}.")
        if kind is None:  # a tag: the value's own type, the same in a list
            kind = cls._kind_of(values[0])
            if kind is None:
                raise bad("value must be a string, a number or a boolean.")
        if kind == "boolean" and op not in ("eq", "ne", "in", "nin"):
            raise bad("a boolean works with eq, ne, in and nin only.")
        typed = [cls._sql_value(kind, v) for v in values]
        if field == "file.mode":
            typed = [RENAMED_MODES.get(v, v) for v in typed]
        if any(v is None for v in typed):
            names = {
                "string": "strings", "number": "numbers", "boolean": "booleans", "time": "ISO 8601 dates or datetimes"
            }
            raise bad(f"{field} takes {names[kind]}.")
        return cls(field, op, kind, typed if many else typed[0])

    @staticmethod
    def _kind_of(value) -> str | None:
        if isinstance(value, bool):  # before int: a bool is an int in Python
            return "boolean"
        if isinstance(value, int) or (isinstance(value, float) and math.isfinite(value)):
            return "number"
        return "string" if isinstance(value, str) else None

    @classmethod
    def _sql_value(cls, kind: str, value):
        """One filter value in SQL's form, or None when it does not fit `kind`."""
        if cls._kind_of(value) != ("string" if kind == "time" else kind):  # a time is written as a string
            return None
        if kind == "number":
            return Decimal(str(value)) if isinstance(value, float) else Decimal(value)
        if kind == "boolean":
            return "true" if value else "false"
        if kind == "time":
            try:
                at = datetime.fromisoformat(value)
            except ValueError:
                return None
            return at if at.tzinfo else at.replace(tzinfo=UTC)  # a date means its start, in UTC
        return value

    def condition(self):
        """The filter as a condition on `documents`."""
        column = self._column()
        if self.op == "prefix":  # not LIKE: a `%` or `_` in a folder name is only itself
            return func.starts_with(column, self.value)
        if self.op == "in":
            return column.in_(self.value)
        if self.op == "nin":
            return column.not_in(self.value)
        return self.COMPARE[self.op](column, self.value)

    def _column(self):
        """What the filter compares: the file's value, or NULL when the file has none (or a tag of another type), so no
        condition holds for it, `ne` and `nin` included."""
        if self.field.startswith("tags."):
            item = Document.tags[self.field[5:]]
            kind = func.jsonb_typeof(item)
            if self.kind == "number":  # the cast only runs for a number: CASE does not evaluate the other branches
                return case((kind == "number", item.astext.cast(Numeric)))
            return case((kind == self.kind, item.astext)).collate("C")
        column = {
            "file.path": Document.notebook_path, "file.type": Document.content_type, "file.pages": Document.page_count,
            "file.uploaded_at": Document.created_at, "file.mode": Document.parsing["mode"].astext,
            "file.title": Document.title,
        }[self.field]
        return column.collate("C") if self.kind == "string" else column  # C: the same order on every database
