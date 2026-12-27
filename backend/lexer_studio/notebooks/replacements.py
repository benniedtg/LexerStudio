"""Pending replacements: a changed file is parsed and indexed beside the one it replaces, which keeps answering, and
takes over its path once it is ready."""

import logging
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from lexer_studio import deletion
from lexer_studio.auth import Caller
from lexer_studio.db import Document, Job, Notebook
from lexer_studio.notebooks.notebook import Notebooks
from lexer_studio.retrieval import indexing

log = logging.getLogger(__name__)

# Deletion.actor_key_id of a file that goes without a caller: replaced, or removed by the janitor with its notebook
BULK_ACTOR = "notebook"


class Replacements:
    def __init__(self, session: Session):
        self.session = session

    def pending(self, docs: Sequence[Document]) -> dict[str, Document]:
        """Current file id -> its pending replacement (an active document with `replaces_id` set)."""
        query = select(Document).where(Document.replaces_id.in_([d.id for d in docs]), Document.lifecycle == "active")
        return {p.replaces_id: p for p in self.session.scalars(query)}

    def index_finished(self, document_id: str) -> None:
        """Called by the index job once it ends with a chunk set for the document's current settings (also when the set
        already existed), and by the janitor for a swap that was missed. The notebook's file then serves the
        configuration it was built for, and a pending replacement takes over its path: one transaction, with the
        notebook locked, clears `replaces_id` and requests the old document's deletion (when it is already going, only
        the pointer is cleared; when another file has taken the path meanwhile, the replacement is deleted instead).
        Safe to repeat."""
        session = self.session
        doc = session.get(Document, document_id)
        if doc is None or doc.notebook_id is None:
            return
        notebook = session.scalar(select(Notebook).where(Notebook.id == doc.notebook_id).with_for_update())
        doc = session.scalar(
            select(Document).where(Document.id == document_id).with_for_update()
            .execution_options(populate_existing=True)
        )
        result, retrieval = indexing.target(session, doc)  # after the lock: the settings may have changed meanwhile
        if (
            notebook is None or doc.lifecycle != "active" or result is None
            or indexing.find_set(session, result.id, retrieval) is None
        ):
            session.rollback()
            return
        doc.notebook_config_version = notebook.config_version
        if doc.replaces_id is not None:
            caller = Caller(org_id=doc.org_id, key_id=BULK_ACTOR, scopes=frozenset())
            old = session.scalar(select(Document).where(Document.id == doc.replaces_id).with_for_update())
            if old is not None and old.lifecycle == "active":
                # The old file leaves the current ones first, or the path would briefly hold two (unique index).
                deletion.request(session, caller, old.id, commit=False)
            elif self._path_taken(doc):
                deletion.request(session, caller, doc.id, commit=False)  # another file holds the path: no place for it
                session.commit()
                return
            doc.replaces_id = None
            log.info(
                "notebook %s: file %s replaced %s", notebook.id, doc.id, old.id if old is not None else "a removed file"
            )
        session.commit()

    def finish_missed(self) -> int:
        """Janitor: run index_finished again for each pending replacement with no parse or index job queued or running
        (a swap whose process stopped before it ran, or that failed). Returns how many were looked at."""
        busy = select(Job.id).where(
            Job.document_id == Document.id, Job.kind.in_(("parse", "index")), Job.status.in_(("queued", "running"))
        ).exists()
        ids = list(self.session.scalars(
            select(Document.id).where(Document.lifecycle == "active", Document.replaces_id.is_not(None), ~busy)
        ))
        for doc_id in ids:
            try:
                self.index_finished(doc_id)
            except Exception as e:  # noqa: BLE001 (the next sweep tries again)
                self.session.rollback()
                log.warning("document %s: swap not finished: %s", doc_id, type(e).__name__)
        return len(ids)

    def _path_taken(self, doc: Document) -> bool:
        """Another current file holds this document's path."""
        return self.session.scalar(
            select(Document.id).where(
                Notebooks.current_files(doc.org_id, doc.notebook_id), Document.notebook_path == doc.notebook_path,
                Document.id != doc.id,
            )
        ) is not None
