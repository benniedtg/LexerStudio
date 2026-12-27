"""Deleting a whole notebook: its files go as documents do, then its row."""

import logging
from collections.abc import Sequence

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from lexer_studio import deletion
from lexer_studio.auth import Caller
from lexer_studio.db import Conversation, Deletion, Document, Notebook
from lexer_studio.notebooks.errors import NotebookError
from lexer_studio.notebooks.replacements import BULK_ACTOR

log = logging.getLogger(__name__)


class NotebookRemoval:
    def __init__(self, session: Session):
        self.session = session

    def request(self, caller: Caller, notebook_id: str) -> dict:
        """Delete a notebook: it is unknown to every other route at once, and each of its files is deleted as a
        document is. Repeating it asks again for what is left (a file whose deletion failed is queued again). Returns
        {id, status, files_remaining}: the files not yet purged."""
        session = self.session
        notebook = session.scalar(
            select(Notebook).where(Notebook.id == notebook_id, Notebook.org_id == caller.org_id).with_for_update()
        )
        if notebook is None:
            raise NotebookError.not_found(f"Notebook {notebook_id} not found.")
        if notebook.lifecycle == "active":
            notebook.lifecycle = "deleting"
            notebook.deletion_requested_at = func.now()
            # Before the commit: a failed write changes nothing.
            deletion.ledger_item("notebook", caller.org_id, notebook.id)
        session.commit()
        requested = self._delete_files(caller, [doc_id for doc_id, _ in self._files_left(notebook_id)])
        remaining = session.scalar(select(func.count()).select_from(Document).where(Document.notebook_id == notebook_id))
        log.info("notebook %s deletion requested for %d file(s); %d remain", notebook_id, requested, remaining)
        return {"id": notebook_id, "status": "deleting", "files_remaining": remaining}

    def finish(self) -> int:
        """Janitor: remove the row of each deleting notebook once none of its documents remain. First ask again for a
        file whose deletion was never requested or failed, so a notebook cannot stay deleting for ever. Returns the
        notebooks removed."""
        session = self.session
        for doc_id, org_id in self._files_left():
            self._delete_files(Caller(org_id=org_id, key_id=BULK_ACTOR, scopes=frozenset()), [doc_id])
        empty = ~select(Document.id).where(Document.notebook_id == Notebook.id).exists()
        gone = list(session.scalars(select(Notebook.id).where(Notebook.lifecycle == "deleting", empty)))
        # Conversations go first, in the same transaction (their messages go with them).
        session.execute(delete(Conversation).where(Conversation.notebook_id.in_(gone)))
        removed = session.execute(delete(Notebook).where(Notebook.id.in_(gone))).rowcount
        session.commit()
        if removed:
            log.info("removed %d deleted notebook(s)", removed)
        return removed

    def _delete_files(self, caller: Caller, document_ids: Sequence[str]) -> int:
        """Request deletion of each document; returns how many were requested (one already gone is skipped)."""
        requested = 0
        for doc_id in document_ids:
            try:
                deletion.request(self.session, caller, doc_id)
                requested += 1
            except deletion.NotFound:
                self.session.rollback()
        return requested

    def _files_left(self, notebook_id: str | None = None) -> list[tuple[str, str]]:
        """(document id, org id) of the files of deleting notebooks whose deletion still has to be requested: files
        still active, and files whose deletion failed (deletion.request queues those again)."""
        query = (
            select(Document.id, Document.org_id)
            .join(Notebook, Notebook.id == Document.notebook_id)
            .outerjoin(Deletion, Deletion.document_id == Document.id)
            .where(Notebook.lifecycle == "deleting", or_(Document.lifecycle == "active", Deletion.status == "failed"))
        )
        if notebook_id is not None:
            query = query.where(Notebook.id == notebook_id)
        return [tuple(row) for row in self.session.execute(query)]
