"""The conversations of one notebook (SPEC.md §5 "Notebooks", Chat). The messages are content: stored with their
conversation, deleted with it, never logged."""

from sqlalchemy import func, select, tuple_
from sqlalchemy.exc import OperationalError

from lexer_studio import deletion
from lexer_studio.db import Conversation, Document, Message, new_id
from lexer_studio.notebooks.errors import NotebookError
from lexer_studio.notebooks.notebook import NotebookPart, Notebooks


class Conversations(NotebookPart):
    def create(self) -> Conversation:
        self.notebook()
        conversation = Conversation(id=new_id("conv"), org_id=self.org_id, notebook_id=self.notebook_id)
        self.session.add(conversation)
        self.session.commit()
        self.session.refresh(conversation)
        return conversation

    def get(self, conversation_id: str, *, lock: bool = False) -> Conversation:
        """The conversation of an active notebook of the org. With `lock`, its row is locked at once or the message in
        progress makes it `409 conversation_busy`."""
        self.notebook()
        query = select(Conversation).where(
            Conversation.id == conversation_id, Conversation.org_id == self.org_id,
            Conversation.notebook_id == self.notebook_id,
        )
        if lock:
            query = query.with_for_update(nowait=True).execution_options(populate_existing=True)
        try:
            conversation = self.session.scalar(query)
        except OperationalError as e:
            self.session.rollback()
            if getattr(e.orig, "sqlstate", None) != "55P03":  # lock_not_available
                raise
            raise NotebookError(
                409, "conversation_busy", "Another message in this conversation is being answered."
            ) from None
        if conversation is None:
            raise NotebookError.not_found(f"Conversation {conversation_id} not found.")
        return conversation

    def page(self, limit: int, cursor: str | None) -> tuple[list[dict], str | None]:
        """The notebook's conversations, the latest activity first, and the cursor of the next page."""
        self.notebook()
        count = select(func.count()).where(Message.conversation_id == Conversation.id).scalar_subquery()
        query = (
            select(Conversation, count)
            .where(Conversation.org_id == self.org_id, Conversation.notebook_id == self.notebook_id)
        )
        if cursor:
            after = self.get(cursor)
            query = query.where(tuple_(Conversation.updated_at, Conversation.id) < tuple_(after.updated_at, after.id))
        rows = self.session.execute(
            query.order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(limit + 1)
        ).all()
        page = rows[:limit]
        return [self.out(c, n) for c, n in page], page[-1][0].id if len(rows) > limit else None

    def detail(self, conversation_id: str) -> dict:
        """The conversation with its messages in order."""
        conversation = self.get(conversation_id)
        messages = list(self.session.scalars(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.position)
        ))
        current = self.current_ids()
        return {
            **self.out(conversation, len(messages)), "messages": [self.message_out(m, current) for m in messages]
        }

    def delete(self, conversation_id: str) -> None:
        """Delete the rows now (the messages go with them) and write the ledger line, so a restore cannot bring the
        conversation back. The line is written before the commit: if it cannot be, nothing is deleted."""
        conversation = self.get(conversation_id, lock=True)
        self.session.delete(conversation)
        self.session.flush()
        deletion.ledger_item("conversation", self.org_id, conversation_id)
        self.session.commit()

    def current_ids(self) -> set[str]:
        """The ids of the notebook's current files: a citation of any other document is `removed`."""
        return set(self.session.scalars(
            select(Document.id).where(Notebooks.current_files(self.org_id, self.notebook_id))
        ))

    @staticmethod
    def out(conversation: Conversation, message_count: int) -> dict:
        return {
            "id": conversation.id, "notebook_id": conversation.notebook_id, "title": conversation.title,
            "message_count": message_count, "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
        }

    @staticmethod
    def message_out(message: Message, current: set[str]) -> dict:
        """A message as stored; each citation also says whether its document is gone (`removed`)."""
        citations = None if message.citations is None else [
            {**c, "removed": c["document_id"] is not None and c["document_id"] not in current}
            for c in message.citations
        ]
        return {
            "id": message.id, "position": message.position, "role": message.role, "content": message.content,
            "document_ids": message.document_ids, "filters": message.filters, "citations": citations,
            "status": message.status, "confidence": message.confidence, "created_at": message.created_at,
        }
