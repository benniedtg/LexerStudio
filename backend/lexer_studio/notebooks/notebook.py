"""Notebooks: a folder of files kept parsed and indexed as one (SPEC.md §5 "Notebooks"). The notebook holds one
configuration, copied into each file's document, so the parse and index jobs run unchanged. Routes stay thin in api.py.

Logs hold ids and counts only, in this file and the others of the folder: never names, paths, titles or tags."""

import logging
import re

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from lexer_studio import jobs
from lexer_studio.db import Document, Job, Notebook, new_id
from lexer_studio.notebooks.configuration import NotebookConfig
from lexer_studio.notebooks.errors import NotebookError
from lexer_studio.retrieval import indexing

log = logging.getLogger(__name__)

# C0 controls: a NUL is refused by the database, a newline has no place in a name
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class Notebooks:
    """An organization's notebooks."""

    def __init__(self, session: Session, org_id: str):
        self.session, self.org_id = session, org_id

    @staticmethod
    def valid_name(value) -> str:
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 200 or CONTROL.search(value):
            raise NotebookError.invalid("name must be 1 to 200 characters, with no control characters.")
        return value.strip()

    @staticmethod
    def current_files(org_id: str, *notebook_ids: str):
        """The condition for the current files of these notebooks: active documents that are not pending
        replacements."""
        return and_(
            Document.org_id == org_id, Document.notebook_id.in_(notebook_ids), Document.lifecycle == "active",
            Document.replaces_id.is_(None),
        )

    def get(self, notebook_id: str, *, lock: bool = False) -> Notebook:
        """The org's notebook, unless it is being deleted: from then on every route treats it as unknown."""
        query = select(Notebook).where(
            Notebook.id == notebook_id, Notebook.org_id == self.org_id, Notebook.lifecycle == "active"
        )
        if lock:  # a locked read refreshes the row: the session may hold a copy from before the lock was won
            query = query.with_for_update().execution_options(populate_existing=True)
        notebook = self.session.scalar(query)
        if notebook is None:
            raise NotebookError.not_found(f"Notebook {notebook_id} not found.")
        return notebook

    def create(self, name: str, config: NotebookConfig) -> Notebook:
        notebook = Notebook(id=new_id("nb"), org_id=self.org_id, name=name, config=config.values)
        self.session.add(notebook)
        self.session.commit()
        self.session.refresh(notebook)
        log.info("notebook %s created", notebook.id)
        return notebook

    def rename(self, notebook_id: str, name: str) -> Notebook:
        notebook = self.get(notebook_id, lock=True)
        notebook.name = name
        self.session.commit()
        self.session.refresh(notebook)
        return notebook

    def change_config(self, notebook_id: str, raw: dict, name: str | None = None) -> tuple[Notebook, bool]:
        """Store a new configuration (NotebookConfig.merged of `raw`) and re-process every current file and pending
        replacement, in one transaction with the notebook locked: a re-parse when `parsing` or `enhance` changed (or
        the file has no final result to index), otherwise an index job. Exactly one job per document. The same config
        is a no-op. Returns the notebook and whether jobs were queued.

        409 config_change_running while any of those documents has a parse or index job queued or running. That covers
        an earlier change not finished and the first ingestion alike: a job running now would build its set from the
        old settings, so nothing is changed under it."""
        session = self.session
        notebook = self.get(notebook_id, lock=True)
        old = NotebookConfig(notebook.config)
        config = old.merged(raw)
        if name is not None:
            notebook.name = name
        if config == old:
            session.commit()
            return notebook, False
        docs = list(session.scalars(
            select(Document).where(
                Document.org_id == self.org_id, Document.notebook_id == notebook.id, Document.lifecycle == "active"
            )
            .order_by(Document.id).with_for_update()
        ))
        busy = select(Job.id).where(
            Job.document_id.in_([d.id for d in docs]), Job.kind.in_(("parse", "index")),
            Job.status.in_(("queued", "running")),
        )
        if session.scalar(busy.limit(1)) is not None:
            session.rollback()
            raise NotebookError(
                409, "config_change_running", "Files are still being processed. Try again when they are done."
            )
        reparse = config.reparses(old)
        notebook.config, notebook.config_version = config.values, notebook.config_version + 1
        retrieval, enhance, parsing = config.document_settings()
        for doc in docs:
            doc.retrieval, doc.enhance, doc.parsing = retrieval.model_dump(), enhance.model_dump(), parsing.model_dump()
            if reparse or indexing.target(session, doc)[0] is None:
                jobs.enqueue_parse(session, doc)
            else:
                jobs.enqueue(session, self.org_id, doc.id, kind="index")
        session.commit()
        log.info(
            "notebook %s: configuration changed to version %d; %d file(s) queued", notebook.id,
            notebook.config_version, len(docs),
        )
        return notebook, True


class NotebookPart:
    """What the classes about one notebook's files, tags and conversations share."""

    def __init__(self, session: Session, org_id: str, notebook_id: str):
        self.session, self.org_id, self.notebook_id = session, org_id, notebook_id

    def notebook(self, *, lock: bool = False) -> Notebook:
        """The notebook, or 404 (Notebooks.get)."""
        return Notebooks(self.session, self.org_id).get(self.notebook_id, lock=lock)
