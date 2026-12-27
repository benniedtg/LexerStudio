"""The tags of one notebook's files. Tags are never embedded: changing them makes no job and re-indexes nothing."""

import math
import re
from collections import Counter

from sqlalchemy import select

from lexer_studio.db import Document
from lexer_studio.notebooks.errors import NotebookError
from lexer_studio.notebooks.notebook import CONTROL, NotebookPart, Notebooks


class FileTags(NotebookPart):
    MOST = 20  # tags of one file
    MAX_VALUE = 200  # characters
    KEY = re.compile(r"[a-z0-9_]{1,40}")

    @classmethod
    def valid(cls, value) -> dict:
        """At most 20 keys of [a-z0-9_]{1,40}; a value is a string of at most 200 characters, a finite number or a
        boolean."""
        if not isinstance(value, dict):
            raise NotebookError.invalid("tags must be an object.", "invalid_tags")
        if len(value) > cls.MOST:
            raise NotebookError.invalid(f"A file takes at most {cls.MOST} tags.", "invalid_tags")
        for key, item in value.items():
            if not cls.KEY.fullmatch(key):
                raise NotebookError.invalid(f"Tag key {key!r} must match [a-z0-9_]{{1,40}}.", "invalid_tags")
            ok = (
                isinstance(item, bool)
                or (isinstance(item, str) and len(item) <= cls.MAX_VALUE and not CONTROL.search(item))
                or isinstance(item, int)
                or (isinstance(item, float) and math.isfinite(item))
            )
            if not ok:
                raise NotebookError.invalid(
                    f"Tag {key!r} must be a string of at most {cls.MAX_VALUE} characters without control characters, "
                    "a number or a boolean.", "invalid_tags",
                )
        return value

    def replace(self, document_id: str, tags: dict) -> Document:
        """Replace a file's tags."""
        self.valid(tags)
        self.notebook(lock=True)  # the notebook first, as every writer does
        docs = self._lock([document_id])
        self._store(docs, [tags])
        return docs[0]

    def edit(self, document_ids: list[str], set_: dict, unset: list[str]) -> list[Document]:
        """Merge `set_` into, and remove `unset` keys from, each named file's tags. Limits are checked on the
        result."""
        self.valid(set_)
        self.notebook(lock=True)
        docs = self._lock(document_ids)
        merged = [{**{k: v for k, v in d.tags.items() if k not in unset}, **set_} for d in docs]
        for tags in merged:
            self.valid(tags)
        self._store(docs, merged)
        return docs

    def counts(self) -> list[dict]:
        """Keys in use, each with its values and how many files hold them."""
        self.notebook()
        counts: dict[str, Counter] = {}
        used = select(Document.tags).where(Notebooks.current_files(self.org_id, self.notebook_id))
        for (tags,) in self.session.execute(used):
            for key, value in tags.items():
                counts.setdefault(key, Counter())[(type(value), value)] += 1  # type: True and 1 are different values
        return [
            {
                "key": key,
                "values": [{"value": v, "files": n} for (_, v), n in sorted(counter.items(), key=self._value_order)],
            }
            for key, counter in sorted(counts.items())
        ]

    def _lock(self, document_ids: list[str]) -> list[Document]:
        """Every named document, locked, or 404 for the whole request when one is not a current file of the
        notebook."""
        ids = list(dict.fromkeys(document_ids))
        docs = list(self.session.scalars(
            select(Document).where(Notebooks.current_files(self.org_id, self.notebook_id), Document.id.in_(ids))
            .order_by(Document.notebook_path.collate("C")).with_for_update()
        ))
        if len(docs) != len(ids):
            raise NotebookError.not_found("A named file was not found in this notebook.")
        return docs

    def _store(self, docs: list[Document], tags: list[dict]) -> None:
        """Tags belong to the path: a pending replacement takes its file's new tags, so the swap doesn't undo an
        edit."""
        by_file = {}
        for doc, new in zip(docs, tags, strict=True):
            doc.tags = by_file[doc.id] = new
        query = select(Document).where(Document.replaces_id.in_(list(by_file)), Document.lifecycle == "active")
        for pending in self.session.scalars(query.with_for_update()):
            pending.tags = by_file[pending.replaces_id]
        self.session.commit()

    @staticmethod
    def _value_order(item) -> tuple:
        """Booleans, then numbers (in numeric order), then strings."""
        (kind, value), _ = item
        return (0 if kind is bool else 1 if kind in (int, float) else 2, value)
