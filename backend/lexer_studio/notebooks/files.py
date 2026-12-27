"""The files of one notebook: adding, finding and removing them, and what a folder's upload has to send."""

import logging
import re
from collections.abc import Sequence

from sqlalchemy import func, select

from lexer_studio import deletion
from lexer_studio.auth import Caller
from lexer_studio.config import settings
from lexer_studio.db import Deletion, Document, Notebook
from lexer_studio.notebooks.errors import NotebookError
from lexer_studio.notebooks.notebook import CONTROL, NotebookPart, Notebooks
from lexer_studio.notebooks.replacements import Replacements
from lexer_studio.notebooks.status import FileStatus

log = logging.getLogger(__name__)


class NotebookFiles(NotebookPart):
    MAX_PATH = 500
    MAX_MANIFEST = 2000  # files in one sync plan
    _SHA256 = re.compile(r"[0-9a-f]{64}")

    @classmethod
    def valid_path(cls, value) -> str:
        """A relative, `/`-separated path of 1 to 500 characters: no leading or trailing `/`, no empty, `.` or `..`
        segment, no backslash. It is not rewritten: a path that isn't already normalized is refused."""
        if not isinstance(value, str) or not 1 <= len(value) <= cls.MAX_PATH:
            raise NotebookError.invalid(f"path must be 1 to {cls.MAX_PATH} characters.", "invalid_path")
        if (
            "\\" in value or value.startswith("/") or CONTROL.search(value)
            or any(part in ("", ".", "..") for part in value.split("/"))
        ):
            raise NotebookError.invalid(
                "path must be relative and use `/` between names, with no empty, `.` or `..` part and no control "
                "characters.", "invalid_path",
            )
        return value

    @classmethod
    def valid_manifest(cls, raw) -> list[dict]:
        """A sync plan's files: at most 2,000 {path, size, sha256}, with valid and distinct paths, a size of 0 or more
        and a lowercase hex SHA256."""
        if not isinstance(raw, list) or len(raw) > cls.MAX_MANIFEST:
            raise NotebookError.invalid(f"files must be a list of at most {cls.MAX_MANIFEST} entries.")
        seen = set()
        for entry in raw:
            if not isinstance(entry, dict) or set(entry) != {"path", "size", "sha256"}:
                raise NotebookError.invalid("Each file needs exactly path, size and sha256.")
            cls.valid_path(entry["path"])
            size = entry["size"]
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                raise NotebookError.invalid("size must be an integer of 0 or more.")
            if not isinstance(entry["sha256"], str) or not cls._SHA256.fullmatch(entry["sha256"]):
                raise NotebookError.invalid("sha256 must be 64 lowercase hex characters.")
            if entry["path"] in seen:
                raise NotebookError.invalid("A path appears twice in files.")
            seen.add(entry["path"])
        return raw

    def all(self, document_ids: Sequence[str] | None = None) -> list[Document]:
        """The notebook's current files in path order, or only those named."""
        query = select(Document).where(Notebooks.current_files(self.org_id, self.notebook_id))
        if document_ids is not None:
            query = query.where(Document.id.in_(document_ids))
        return list(self.session.scalars(query.order_by(Document.notebook_path.collate("C"))))

    def get(self, document_id: str, *, deleting_too: bool = False) -> Document:
        """One current file of the notebook; with `deleting_too`, also one whose deletion is under way."""
        self.notebook()
        query = select(Document).where(
            Document.id == document_id, Document.org_id == self.org_id, Document.notebook_id == self.notebook_id,
            Document.replaces_id.is_(None),
        )
        doc = self.session.scalar(query if deleting_too else query.where(Document.lifecycle == "active"))
        if doc is None:
            raise NotebookError.not_found(f"File {document_id} not found.")
        return doc

    def lock_for_add(self, caller: Caller, path: str, sha256: str) -> tuple[Notebook, Document | None, bool]:
        """Before a file is stored: lock the notebook, so concurrent adds keep the file limit, one file per path and
        one pending replacement per path. Returns (notebook, current file at the path, replace):
        - no file there: (notebook, None, False), a plain add; 409 notebook_full past the limit;
        - the same bytes as the file, or as its pending replacement that has not failed: (notebook, file, False),
          nothing to make. A pending replacement with other bytes goes: the upload is the folder's truth;
        - other bytes: (notebook, file, True), a replacement. A pending one with other bytes, or one that failed, is
          deleted first (the upload is newer).
        A pending replacement at the path that does not point at the current file (its file was removed by another
        route) is deleted before anything new is made. Deleting commits and so lets go of the lock: it is taken
        again."""
        session = self.session
        while True:
            notebook = self.notebook(lock=True)
            existing = session.scalar(
                select(Document)
                .where(Notebooks.current_files(self.org_id, notebook.id), Document.notebook_path == path)
                .execution_options(populate_existing=True)
            )
            stray, pending = self._pending_at(path, existing, sha256)
            if stray:
                for doc in stray:
                    try:
                        deletion.request(session, caller, doc.id)
                    except deletion.NotFound:
                        session.rollback()
                continue
            if existing is None:
                count = session.scalar(
                    select(func.count()).select_from(Document).where(Notebooks.current_files(self.org_id, notebook.id))
                )
                if count >= settings.notebook_max_files:
                    raise NotebookError(
                        409, "notebook_full", f"A notebook holds at most {settings.notebook_max_files} files."
                    )
                return notebook, None, False
            return notebook, existing, existing.sha256 != sha256 and pending is None

    def _pending_at(self, path: str, existing: Document | None, sha256: str) -> tuple[list[Document], Document | None]:
        """The pending replacements at the path that have to go before an upload of `sha256`, and the one of the
        current file there, if it has one."""
        pendings = list(self.session.scalars(
            select(Document).where(
                Document.org_id == self.org_id, Document.notebook_id == self.notebook_id,
                Document.notebook_path == path, Document.replaces_id.is_not(None), Document.lifecycle == "active",
            )
        ))
        stray = [p for p in pendings if existing is None or p.replaces_id != existing.id]
        pending = next((p for p in pendings if p not in stray), None)
        if existing is not None and pending is not None and not (
            existing.sha256 != sha256 and pending.sha256 == sha256
            and pending.id not in FileStatus(self.session).failed([pending])
        ):
            stray.append(pending)
        return stray, pending

    def remove(self, caller: Caller, document_id: str) -> Deletion | None:
        """Request the deletion of a current file and of its pending replacement, in one transaction with the notebook
        locked (a swap cannot run between them). Returns the file's deletion record (deletion.request)."""
        session = self.session
        self.notebook(lock=True)
        doc = self.get(document_id, deleting_too=True)
        try:
            for pending in Replacements(session).pending([doc]).values():
                deletion.request(session, caller, pending.id, commit=False)
            rec = deletion.request(session, caller, doc.id)
            session.commit()  # request returns without committing when the deletion was already under way
            return rec
        except deletion.NotFound:
            session.rollback()
            raise

    def sync_plan(self, manifest: list[dict]) -> dict:
        """What a folder's upload has to send, from its manifest (valid_manifest). `unchanged`: the file at that path,
        or its pending replacement that has not failed (when there is one, only that), has that SHA256; `upload`: the
        other paths of the manifest; `missing`: current paths absent from it. Read-only. Paths in manifest order,
        `missing` in path order."""
        self.notebook()
        docs = self.all()
        pending = Replacements(self.session).pending(docs)
        failed = FileStatus(self.session).failed(list(pending.values())) if pending else set()
        # What a path already has: its file's bytes, or its replacement's. With a replacement pending, the file's own
        # bytes are sent again (the upload deletes the replacement); one that failed is sent again too.
        have = {d.notebook_path: d.sha256 for d in docs}
        for d in docs:
            if (p := pending.get(d.id)) is not None:
                have[d.notebook_path] = None if p.id in failed else p.sha256
        missing = sorted({d.notebook_path for d in docs} - {e["path"] for e in manifest})
        plan = {"upload": [], "unchanged": [], "missing": missing}
        for entry in manifest:
            plan["unchanged" if have.get(entry["path"]) == entry["sha256"] else "upload"].append(entry["path"])
        log.info(
            "notebook %s: sync plan of %d file(s): %d to upload, %d unchanged, %d missing", self.notebook_id,
            len(manifest), len(plan["upload"]), len(plan["unchanged"]), len(plan["missing"]),
        )
        return plan
