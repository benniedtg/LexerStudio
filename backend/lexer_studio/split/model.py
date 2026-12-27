"""The calls to Split's own model server (gpu/split_app.py)."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx

from lexer_studio.config import settings
from lexer_studio.gpu import models
from lexer_studio.split.notes import Note, PageNotes
from lexer_studio.split.pages import PageTexts
from lexer_studio.split.pictures import PagePictures
from lexer_studio.split.questions import Question


class SplitModel:
    """Asks the model about one file, and counts what the answered calls used. Its calls raise
    models.ModelServerUnavailable, and httpx.HTTPStatusError when the server refuses one."""

    CONCURRENCY = 8  # calls in flight per split; the server works on one or two prompts with pictures at a time
    TIMEOUT_S = 600.0  # a window's notes wait their turn when the server is busy with several files
    HALVINGS = 2  # times a refused prompt is sent again with half the text per page
    # The most tokens the model reasons over the whole file before it has to answer (2 of 109 measured replies went
    # round in circles until then), and the room for that answer: some 6 tokens a document, for up to 500 documents.
    REASONING_TOKENS, ANSWER_TOKENS, SEED = 20_000, 4_000, 1

    def __init__(self, texts: PageTexts, pictures: PagePictures):
        self.texts, self.pictures = texts, pictures
        self.usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}

    def ask(self, question: Question) -> tuple[Any, models.Reply]:
        """The answer and the reply. A prompt the server refuses as too long (the character estimate is low for pages
        full of digits) is sent again with less of each page's text. The reply is one token, and the answer is read from
        its likeliest alternatives."""
        budget = PageTexts.PAGE_TOKENS
        for halving in range(self.HALVINGS + 1):
            message = question.message(self.texts.within(budget), self.pictures)
            try:
                reply = models.chat(
                    None, message, server=settings.split_url, model=settings.split_model, max_tokens=1,
                    top_logprobs=20, timeout_s=self.TIMEOUT_S,
                )
                break
            except httpx.HTTPStatusError as e:
                if e.response.status_code != 400 or halving == self.HALVINGS:
                    raise
            budget //= 2
        return question.read(reply), reply

    def write_notes(self, notes: PageNotes, window: range) -> tuple[dict[int, Note], models.Reply]:
        """The notes on a window's pages, and the reply."""
        texts = self.texts.within(PageNotes.PAGE_TOKENS)
        message = notes.prompt(window, [texts[p - 1] for p in window], [self.pictures.small(p - 1) for p in window])
        reply = models.chat(
            None, message, server=settings.split_url, model=settings.split_model, regex=notes.pattern(window),
            max_tokens=PageNotes.NOTE_TOKENS * len(window), top_logprobs=8, timeout_s=self.TIMEOUT_S,
        )
        return notes.read(reply), reply

    def reason(self, prompt: str) -> str:
        """The reply to a question the model thinks about first; empty when the server takes the prompt as too long."""
        try:
            reply = models.reason(
                prompt, server=settings.split_url, model=settings.split_model, reasoning_tokens=self.REASONING_TOKENS,
                max_tokens=self.REASONING_TOKENS + self.ANSWER_TOKENS, seed=self.SEED,
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 400:
                raise
            return ""
        self._count(reply)
        return reply.text

    def all(self, calls: list[Callable[[], tuple[Any, models.Reply]]]) -> list[Any]:
        """The calls' answers in order, several asked at a time. The first failure cancels what hasn't started."""
        pool = ThreadPoolExecutor(max_workers=self.CONCURRENCY)
        try:
            futures = [pool.submit(call) for call in calls]
            results = [f.result() for f in futures]
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        for _, reply in results:
            self._count(reply)
        return [answer for answer, _ in results]

    def _count(self, reply: models.Reply) -> None:
        self.usage["calls"] += 1
        self.usage["prompt_tokens"] += reply.prompt_tokens
        self.usage["completion_tokens"] += reply.completion_tokens
