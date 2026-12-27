"""Search over one notebook: which files a search covers, the chunk set each answers from, and the hits."""

from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from lexer_studio.config import settings
from lexer_studio.db import ChunkSet, Document, ParseResult
from lexer_studio.notebooks.errors import NotebookError
from lexer_studio.notebooks.filters import Filter
from lexer_studio.notebooks.notebook import Notebooks
from lexer_studio.retrieval import indexing, search
from lexer_studio.schema import RetrievalConfig, SearchHit, SearchIn


@dataclass
class ScopeRequest:
    """Which files a search or chat message asks for: the ticked ones (None: every file) that pass every filter."""

    document_ids: list[str] | None
    filters: list[Filter]

    @classmethod
    def read(cls, body: dict) -> "ScopeRequest":
        """`document_ids` and `filters` of the body of a notebook search or chat message."""
        ids = body.get("document_ids")
        if ids is not None and not (isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids)):
            raise NotebookError.invalid("document_ids must be a nonempty list of IDs.")
        if ids is not None and len(ids) > settings.notebook_max_files:
            raise NotebookError.invalid(f"document_ids takes at most {settings.notebook_max_files} IDs.")
        return cls(ids, Filter.read_all(body.get("filters")))


@dataclass
class SearchRequest:
    query: str
    limit: int
    scope: ScopeRequest

    @classmethod
    def read(cls, body: dict) -> "SearchRequest":
        """The body of a notebook search. Query and limit follow the per-document search (schema.SearchIn), strictly,
        with this route's 400."""
        try:
            search_in = SearchIn.model_validate({k: body[k] for k in ("query", "limit") if k in body}, strict=True)
        except ValidationError as e:
            error = e.errors()[0]
            raise NotebookError.invalid(f"{'.'.join(map(str, error['loc']))}: {error['msg']}") from None
        return cls(search_in.query, search_in.limit, ScopeRequest.read(body))


class ServingSets:
    """The chunk set each document answers from."""

    def __init__(self, session: Session, org_id: str):
        self.session, self.org_id = session, org_id

    def of(self, document_ids: Sequence[str]) -> dict[str, ChunkSet]:
        """By document id: the set for its current settings on its latest final result (indexing.find_set's rule), else
        its newest set, made with the current embedding model, on any final result, so a file keeps answering while its
        new index is built. Only active documents; those with no set are absent. Two queries, however many
        documents."""
        docs = {d.id: d for d in self.session.scalars(
            select(Document).where(
                Document.org_id == self.org_id, Document.lifecycle == "active", Document.id.in_(list(document_ids))
            )
        )}
        rows = self.session.scalars(
            select(ChunkSet).join(ParseResult, ParseResult.id == ChunkSet.parse_result_id)
            .where(
                ChunkSet.org_id == self.org_id, ChunkSet.document_id.in_(list(docs)), ParseResult.phase == "final",
                ChunkSet.embedding_model == indexing.embedding_model(),  # another model's set can't serve our vectors
            )
            .order_by(ChunkSet.created_at, ChunkSet.id)
        )
        by_doc: dict[str, list[ChunkSet]] = {}
        for chunk_set in rows:
            by_doc.setdefault(chunk_set.document_id, []).append(chunk_set)
        return {doc_id: self._serving(docs[doc_id], sets) for doc_id, sets in by_doc.items()}

    @staticmethod
    def _serving(doc: Document, sets: list[ChunkSet]) -> ChunkSet:
        """`sets` from the oldest to the newest."""
        wanted = (doc.latest_parse_result_id, indexing.set_identity(RetrievalConfig.model_validate(doc.retrieval)))
        return next((c for c in sets if (c.parse_result_id, indexing.identity_of(c)) == wanted), sets[-1])


class FoundFile:
    """How a search and an answer name a file."""

    LABEL_PATH, LABEL_TITLE = 120, 80  # characters of the path and the title in the answer prompt

    def __init__(self, doc: Document, guide: str | None = None):
        """`guide`: the line the file's chunk set says it is (ChunkSet.guide), for its label."""
        self.doc, self.guide = doc, guide

    @property
    def title(self) -> str:
        return self.doc.title or indexing.filename_title(self.doc.filename)

    @property
    def label(self) -> tuple[str, str]:
        """How the answer prompt names the file: its path, which no other file of the notebook has, and what it is: its
        guide, else its title. Path and title are cut (the path from its start), as the guide is
        (indexing.GUIDE_CHARS), so those of search.RERANK passages fit the model's context with their text."""
        path = self.doc.notebook_path
        if len(path) > self.LABEL_PATH:
            path = "…" + path[-self.LABEL_PATH:]
        return path, self.guide or self.title[:self.LABEL_TITLE]

    def hit_out(self, hit: SearchHit) -> dict:
        """A hit in the file as the API returns it: with the file's document_id, filename, path and title."""
        return {
            **hit.model_dump(mode="json"), "document_id": self.doc.id, "filename": self.doc.filename,
            "path": self.doc.notebook_path, "title": self.title,
        }


@dataclass
class Scope:
    """The files a search covers, in path order, and the chunk set each one that is ready serves from."""

    session: Session
    files: list[Document]
    sets: dict[str, ChunkSet]

    @classmethod
    def of(cls, session: Session, org_id: str, notebook_id: str, wanted: ScopeRequest) -> "Scope":
        """One query on `documents` picks the notebook's current files that are ticked and pass every filter, so search
        never drops a hit afterwards. A ticked id that is not a current file of the notebook is a 400."""
        current, ids = Notebooks.current_files(org_id, notebook_id), wanted.document_ids
        if ids is not None:
            known = set(session.scalars(select(Document.id).where(current, Document.id.in_(ids))))
            if missing := [i for i in ids if i not in known]:
                raise NotebookError.invalid(f"document_ids: {missing[0]} is not a file of this notebook.")
        query = select(Document).where(current, *(f.condition() for f in wanted.filters))
        if ids is not None:
            query = query.where(Document.id.in_(ids))
        docs = list(session.scalars(query.order_by(Document.notebook_path.collate("C"))))
        return cls(session, docs, ServingSets(session, org_id).of([d.id for d in docs]))

    @property
    def ready(self) -> dict[str, tuple[Document, ChunkSet]]:
        """Each file that is ready with its chunk set, by chunk set id, in path order."""
        return {self.sets[d.id].id: (d, self.sets[d.id]) for d in self.files if d.id in self.sets}

    def hits(self, query: str, limit: int, mode: search.Mode = "full") -> list[tuple[SearchHit, Document]]:
        """M2a search over the chunk sets of the files that are ready; each hit with its file. Raises
        models.ModelServerUnavailable."""
        ready = self.ready
        found = search.run(self.session, [chunk_set for _, chunk_set in ready.values()], query, mode, limit)
        return [(hit, ready[hit.chunk_set_id][0]) for hit in found]

    def search(self, query: str, limit: int) -> list[dict]:
        """The hits as the API returns them."""
        return [FoundFile(doc).hit_out(hit) for hit, doc in self.hits(query, limit)]
