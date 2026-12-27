"""One message to a notebook's conversation (SPEC.md §5 "Notebooks", Chat): the rewrite of a follow-up into a standalone
question, the answer through the M2c pipeline over the notebook's search, and storing both. The route in api.py joins
the steps (model-server demand, error mapping, one log line).

The messages are never logged. The rewritten question and the passages read are not stored."""

import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import ClassVar

import httpx
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from lexer_studio.db import ChunkSet, Document, Message, new_id
from lexer_studio.gpu import models
from lexer_studio.notebooks.conversations import Conversations
from lexer_studio.notebooks.errors import NotebookError
from lexer_studio.notebooks.search import FoundFile, Scope, ScopeRequest
from lexer_studio.retrieval import answer, search
from lexer_studio.schema import AskCitation, AskIn, ParseResponse, SearchHit

MAX_QUESTION = 1000  # characters, as ask's question


@dataclass
class Posted:
    """A message as sent."""

    content: str
    scope: ScopeRequest
    raw_filters: list | None  # as sent and validated: stored with the message

    @classmethod
    def read(cls, body: dict) -> "Posted":
        """The body of a message: `content` as ask's question (1–1,000 characters), `document_ids` and `filters` as a
        notebook search takes them."""
        try:
            content = AskIn.model_validate({"question": body.get("content")}, strict=True).question
        except ValidationError as e:
            raise NotebookError.invalid(f"content: {e.errors()[0]['msg']}") from None
        return cls(content, ScopeRequest.read(body), body.get("filters"))


class _Rewrite(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


class FollowUp:
    """A message that may refer to the ones before it, and its rewrite into a standalone question."""

    TURN_CHARS = 1000  # an earlier answer is cut to this many characters in the rewrite prompt
    MAX_TOKENS = 1200  # the schema's maxLength bounds the text; other scripts need more tokens per character
    NO_ANSWER = "(the files did not answer)"  # what the rewrite sees of a not_found message
    INSTRUCTION = (
        "Rewrite the latest message as a standalone question. Use the conversation only to resolve what the message "
        'refers to (pronouns, "the other one", "that invoice"). If the message is already a standalone question, repeat '
        "it unchanged. Never answer it."
    )
    SCHEMA: ClassVar[dict] = {
        "type": "object",
        "properties": {"question": {"type": "string", "maxLength": MAX_QUESTION}},
        "required": ["question"],
    }

    def __init__(self, history: Sequence[Message], content: str):
        self.history, self.content = history, content

    def prompt(self) -> str:
        turns = "\n".join(
            f"{'User' if m.role == 'user' else 'Assistant'}: {(m.content or self.NO_ANSWER)[:self.TURN_CHARS]}"
            for m in self.history
        )
        return f"{self.INSTRUCTION}\n\nConversation:\n{turns}\n\nLatest message: {self.content}"

    def rewrite(self) -> tuple[str, models.Reply]:
        """The latest message as a standalone question, from the earlier turns. Raises answer.AnswerFailed when the
        reply is cut off or unusable, models.ModelServerUnavailable when the model server cannot answer."""
        try:
            reply = models.chat(None, self.prompt(), json_schema=self.SCHEMA, max_tokens=self.MAX_TOKENS)
        except httpx.HTTPStatusError as e:
            raise answer.AnswerFailed(f"The model server refused the prompt (HTTP {e.response.status_code}).") from None
        if reply.finish_reason == "length":
            raise answer.AnswerFailed(f"The model's rewrite was cut off at {self.MAX_TOKENS} tokens.")
        try:
            question = _Rewrite.model_validate_json(reply.text).question.strip()
        except ValidationError:
            raise answer.AnswerFailed("The model's rewrite was not a valid question.") from None
        if not question:
            raise answer.AnswerFailed("The model's rewrite was not a valid question.")
        return question, reply


class NotebookAnswer:
    """Answers a question from the files in scope. `read` gives a chunk set's parse result, once per set."""

    def __init__(self, scope: Scope, read: Callable[[ChunkSet], ParseResponse]):
        self.scope, self.read = scope, read
        self.by_set = scope.ready  # each file and its chunk set, by chunk set id
        self.labels = {set_id: FoundFile(doc, chunk_set.guide).label for set_id, (doc, chunk_set) in self.by_set.items()}

    def to(self, question: str) -> answer.Answer:
        """Search the files in scope and answer from the hits as M2c does: the same budget, abstain threshold, quote
        check and block location; the prompt has a notebook's instruction and labels each passage with its file. A
        question that wants detail is searched for its topics too, the model picks the pages it needs from their
        summaries, and `answer.respond_detail` answers from more text."""
        started = time.perf_counter()
        with ThreadPoolExecutor(1) as pool:  # beside the search, so a question for a fact waits no longer
            named = pool.submit(self._topics, question)
            hits = self._hits(question)
            topics = named.result()
        detail = bool(topics and hits and hits[0].score >= answer.MIN_SCORE)
        passages = self._wider(question, topics, hits) if detail else answer.budget(hits)

        def make_prompt(passages: list[SearchHit], instruction: str | None = None) -> str:
            return answer.prompt(passages, question, [self.labels[p.chunk_set_id] for p in passages], instruction)

        search_s = time.perf_counter() - started
        if detail:
            return answer.respond_detail(passages, question, make_prompt, self._read_hit, search_s)
        return answer.respond(
            passages, lambda: make_prompt(passages), self._read_hit, "search", search_s, answer.NOTEBOOK_SCHEMA
        )

    def _topics(self, question: str) -> list[str]:
        return answer.topics(question) if self.by_set and answer.wants_detail(question) else []

    def _hits(self, question: str, mode: search.Mode = "full") -> list[SearchHit]:
        return [hit for hit, _ in self.scope.hits(question, search.RERANK, mode)]

    def _wider(self, question: str, topics: list[str], hits: list[SearchHit]) -> list[SearchHit]:
        """The passages for a question that wants detail."""
        session = self.scope.session
        summaries = search.pages(session, [chunk_set for _, chunk_set in self.by_set.values()], question)
        labels = {set_id: ": ".join(label) for set_id, label in self.labels.items()}
        with ThreadPoolExecutor(1) as pool:  # beside the topics' searches
            picked = pool.submit(answer.pick_pages, question, summaries, labels)
            more = [self._hits(topic, "fused") for topic in topics]
            pages = picked.result()
        return answer.widen(session, [hits, *more], pages)

    def _read_hit(self, hit: SearchHit) -> ParseResponse:
        return self.read(self.by_set[hit.chunk_set_id][1])


@dataclass
class Sent:
    message: Message  # the stored answer
    question: str  # what was searched: the message, or its rewrite
    out: answer.Answer
    by_set: dict[str, tuple[Document, ChunkSet]]
    rewrite: models.Reply | None  # None when the message was not rewritten


class Chat:
    """A conversation taken for one message: its row stays locked until the commit."""

    MAX_MESSAGES = 500  # per conversation
    HISTORY = 6  # earlier messages (3 exchanges) the rewrite reads
    TITLE_CHARS = 80

    def __init__(self, session: Session, org_id: str, notebook_id: str, conversation_id: str):
        """Locks the conversation and reads its last HISTORY messages in order. 409 conversation_busy, 409
        conversation_full."""
        self.session = session
        self.conversation = Conversations(session, org_id, notebook_id).get(conversation_id, lock=True)
        if self._count() + 2 > self.MAX_MESSAGES:  # a message adds the question and its answer
            raise NotebookError(
                409, "conversation_full", f"A conversation holds at most {self.MAX_MESSAGES} messages."
            )
        recent = session.scalars(
            select(Message).where(Message.conversation_id == self.conversation.id)
            .order_by(Message.position.desc()).limit(self.HISTORY)
        )
        self.history = list(reversed(list(recent)))

    def post(self, scope: Scope, posted: Posted, read: Callable[[ChunkSet], ParseResponse]) -> Sent:
        """Rewrite (a follow-up, when a file is ready), search, answer and store. With no file ready nothing is searched
        and no model is called: the answer is `not_found`. Raises as `FollowUp.rewrite` and `answer.respond` do; nothing
        is stored then."""
        question, reply = posted.content, None
        if scope.sets and self.history:
            question, reply = FollowUp(self.history, posted.content).rewrite()
        answering = NotebookAnswer(scope, read)
        out = answering.to(question)
        return Sent(self._store(posted, out, answering.by_set), question, out, answering.by_set, reply)

    def _count(self) -> int:
        return self.session.scalar(
            select(func.count()).select_from(Message).where(Message.conversation_id == self.conversation.id)
        )

    def _store(self, posted: Posted, out: answer.Answer, by_set: dict[str, tuple[Document, ChunkSet]]) -> Message:
        """The user's message and the answer, in one transaction with the conversation's title and activity. Returns
        the answer's row. The passages and the rewritten question are not stored."""
        session, conversation, position = self.session, self.conversation, self._count()
        base = {"org_id": conversation.org_id, "conversation_id": conversation.id}
        session.add(Message(
            id=new_id("msg"), position=position, role="user", content=posted.content,
            document_ids=posted.scope.document_ids, filters=posted.raw_filters, created_at=func.clock_timestamp(),
            **base,
        ))
        assistant = Message(
            id=new_id("msg"), position=position + 1, role="assistant", content=out.answer, status=out.status,
            confidence=out.confidence, citations=[self._citation(c, out.passages, by_set) for c in out.citations],
            created_at=func.clock_timestamp(), **base,
        )
        session.add(assistant)
        if conversation.title is None:
            conversation.title = " ".join(posted.content.split())[:self.TITLE_CHARS]
        conversation.updated_at = func.clock_timestamp()  # when it was stored, not when the transaction began
        session.commit()
        session.refresh(conversation)
        session.refresh(assistant)
        return assistant

    @staticmethod
    def _citation(
        c: AskCitation, passages: list[SearchHit], by_set: dict[str, tuple[Document, ChunkSet]]
    ) -> dict:
        """A citation as stored: where it came from, and its blocks and cells (ids, pages and boxes, never text). A
        citation of a passage number the model made up has no document."""
        doc, chunk_set = (
            by_set[passages[c.passage - 1].chunk_set_id] if 1 <= c.passage <= len(passages) else (None, None)
        )
        return {
            "passage": c.passage, "quote": c.quote, "match": c.match, "document_id": doc and doc.id,
            "parse_result_id": chunk_set and chunk_set.parse_result_id, "chunk_set_id": chunk_set and chunk_set.id,
            "blocks": [b.model_dump(mode="json", exclude_none=True) for b in c.blocks],
        }
