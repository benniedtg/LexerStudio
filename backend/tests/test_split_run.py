"""Splitting a parse result into its documents (M6 plan, §3), against a stub model."""

import base64
import io
import json
import math
import re
import threading

import httpx
import pytest
from PIL import Image

from lexer_studio.config import settings
from lexer_studio.gpu import models
from lexer_studio.schema import PageError, PageInfo, PageScores
from lexer_studio.split import questions
from lexer_studio.split.confidence import Confidence
from lexer_studio.split.model import SplitModel
from lexer_studio.split.notes import NO_NOTE, Note, PageNotes
from lexer_studio.split.pictures import PagePictures
from lexer_studio.split.result import UNCATEGORIZED, Category, Page
from lexer_studio.split.run import Splitter
from tests.test_chunking import block, response

CATEGORIES = [Category("Receipt", "A shop receipt"), Category("Letter", "A signed letter")]
SHEET = re.compile(
    r"Sheet (\d+):\n(?:<picture of page (\d+)>\n)?Text read from sheet \1:\n```\n(.*?)\n```", re.DOTALL
)
NOTED = re.compile(r"=== Page (\d+) ===\n<small picture of page (\d+)>\nText read from page \1:\n")
OUTLINED = re.compile(r"^Page (\d+): ", re.MULTILINE)
KIND = "What kind of document is it?"
MARK = re.compile(r"page-(\d+) doc-(\w+) kind-(\w)")


@pytest.fixture(autouse=True)
def plain_probabilities(monkeypatch):
    """The stub's probabilities as they are, without the model's fit: a break decision scores what the three questions
    give it."""
    monkeypatch.setattr(Splitter, "SCALE", 1.0)
    monkeypatch.setattr(Splitter, "SHIFT", 0.0)
    monkeypatch.setattr(Confidence, "RIGHT", 0.0)
    monkeypatch.setattr(Confidence, "PAIR_WEIGHT", 1.0)
    monkeypatch.setattr(Confidence, "NOTE_WEIGHT", 0.0)


@pytest.fixture(autouse=True)
def page_numbers_for_pictures(monkeypatch):
    """A page's image is its number, and so is the picture in the message."""
    def stand_in(url: str) -> dict:
        return {"type": "image_url", "image_url": {"url": url}}

    monkeypatch.setattr(PagePictures, "_sheet", lambda self, k: stand_in(f"picture of page {k + 1}"))
    monkeypatch.setattr(PagePictures, "small", lambda self, k: stand_in(f"small picture of page {k + 1}"))


def split(doc, categories, **kwargs):
    return Splitter(doc, lambda page: str(page).encode(), categories, **kwargs).split()


def shown(parts: list[dict]) -> str:
    """The message as text, each picture replaced by its page number."""
    return "\n".join(p["text"] if p["type"] == "text" else f"<{p['image_url']['url']}>" for p in parts)


def file(docs: list[tuple[int, str]], filler: str = ""):
    """A parse result of the documents (number of pages, the letter the stub answers for it), each page marked with its
    number and document for the stub to read."""
    blocks, page = [], 0
    for d, (size, letter) in enumerate(docs):
        for _ in range(size):
            page += 1
            content = f"page-{page} doc-d{d} kind-{letter} {filler}"
            blocks.append(block(f"p{page}-b1", "Text", content, page=page))
    return response(blocks)


def reply(alternatives: dict[str, float]) -> models.Reply:
    """As vLLM sends it: one token, the likeliest, with its alternatives' probabilities."""
    top = {letter: math.log(p) for letter, p in alternatives.items()}
    return models.Reply(max(top, key=top.get), None, "length", 100, 1, top_logprobs=[top])


def answer(probability_new: float, new: str) -> models.Reply:
    """The reply to a break question, `new` being the letter of "starts a document"."""
    return reply({new: probability_new, "B" if new == "A" else "A": 1 - probability_new})


def notes_reply(new: dict[int, float]) -> models.Reply:
    """One window's notes, by page the probability that it starts a document."""
    tokens, tops = [], []
    for page, p in new.items():
        tokens += [f"{page} | Title {page}", " | about it |", " new" if p >= 0.5 else " same", "\n"]
        tops += [{}, {}, {" new": math.log(p), " same": math.log(1 - p)}, {}]
    return models.Reply("".join(tokens), None, "stop", 1000, 50, tokens=tokens, top_logprobs=tops)


class Stub:
    """Answers from the pages a prompt shows. The reasoning finds the documents of `docs`, unless `answer` gives its
    reply or an error; a document's category is its first sheet's mark. `new` sets the probabilities that a page starts
    a document, by page number, for the pair, the swapped pair and the page alone; `notes` the one in its note; `kinds`
    the category's, by the document's first page."""

    def __init__(self, monkeypatch, docs: list[tuple[int, str]], new: dict | None = None, kinds: dict | None = None,
                 notes: dict | None = None, answer: str | Exception | None = None):
        starts, page = [], 1
        for size, _ in docs:
            starts.append(page)
            page += size
        self.new = {p: (0.99,) * 3 if p in starts else (0.01,) * 3 for p in range(1, page)} | (new or {})
        self.notes = {p: 0.99 if p in starts else 0.01 for p in range(1, page)} | (notes or {})
        self.answer = json.dumps({"first_pages": starts}) if answer is None else answer
        self.kinds = kinds or {}
        self.calls: list[tuple[str, dict]] = []  # the questions about sheets
        self.asked: list[tuple[int, int]] = []  # (page, which of the three questions)
        self.windows: list[tuple[str, dict]] = []
        self.reasoned: list[tuple[str, dict]] = []
        self.lock = threading.Lock()
        monkeypatch.setattr(models, "chat", self)
        monkeypatch.setattr(models, "reason", self.reason)

    def reason(self, prompt, **kwargs):
        self.reasoned.append((prompt, kwargs))
        if isinstance(self.answer, Exception):
            raise self.answer
        return models.Reply(self.answer, None, "stop", 2000, 7000)

    def __call__(self, image, parts, **kwargs):
        prompt = shown(parts)
        if "regex" in kwargs:
            pages = NOTED.findall(prompt)
            assert image is None and all(page == picture for page, picture in pages)
            with self.lock:
                self.windows.append((prompt, kwargs))
            return notes_reply({int(page): self.notes[int(page)] for page, _ in pages})
        sheets = SHEET.findall(prompt)
        assert image is None and [int(k) for k, _, _ in sheets] == list(range(1, len(sheets) + 1))
        marks = [MARK.search(text).groups() for _, _, text in sheets]
        assert [picture for _, picture, _ in sheets] == [*(mark[0] for mark in marks[:2]), ""][: len(sheets)]
        with self.lock:
            self.calls.append((prompt, kwargs))
        if KIND in prompt:
            page, letter = int(marks[0][0]), marks[0][2]
            p = self.kinds.get(page, 0.99)
            return reply({letter: p, "B" if letter == "A" else "A": 1 - p})
        page = int(marks[-1][0])
        which = 2 if len(sheets) == 1 else 1 if f"A. {questions.NEW_PAGE}" in prompt else 0
        with self.lock:
            self.asked.append((page, which))
        return answer(self.new[page][which], "BAA"[which])


def shape(result) -> list[tuple[str, list[int]]]:
    return [(s.category, [p.page for p in s.pages]) for s in result.segments]


FILES = {
    1: ([(1, "A")], [("Receipt", [1])]),
    2: ([(1, "A"), (1, "B")], [("Receipt", [1]), ("Letter", [2])]),
    5: ([(2, "A"), (1, "C"), (2, "B")], [("Receipt", [1, 2]), (UNCATEGORIZED, [3]), ("Letter", [4, 5])]),
    6: ([(1, "B"), (4, "A"), (1, "A")], [("Letter", [1]), ("Receipt", [2, 3, 4, 5]), ("Receipt", [6])]),
    11: (
        [(3, "A"), (1, "B"), (1, "B"), (4, "A"), (2, "B")],
        [("Receipt", [1, 2, 3]), ("Letter", [4]), ("Letter", [5]), ("Receipt", [6, 7, 8, 9]), ("Letter", [10, 11])],
    ),
}


@pytest.mark.parametrize("n", FILES)
def test_each_page_after_the_first_is_asked_about_three_times(monkeypatch, n):
    docs, expected = FILES[n]
    stub = Stub(monkeypatch, docs)
    # a different probability for each page, so an answer credited to the wrong page shows in the scores
    stub.new = {p: ((0.9 - p / 100) if q[0] > 0.5 else (0.1 + p / 100),) * 3 for p, q in stub.new.items()}
    result = split(file(docs), CATEGORIES)

    assert shape(result) == expected
    assert sorted(stub.asked) == [(page, which) for page in range(2, n + 1) for which in range(3)]
    for segment in result.segments:
        for p in segment.pages:
            ends = p == segment.pages[-1] and p.page < n
            joined = [q for q in (p.page, p.page + 1 if ends else None) if q and q > 1]
            assert p.score == round(min([0.9 - q / 100 for q in joined], default=0.99), 2)
    calls, wide = 3 * (n - 1) + len(expected), int(n > 1)  # one page alone is not looked at for breaks
    assert (len(stub.windows), len(stub.reasoned)) == (wide, wide)
    assert result.usage == {
        "calls": calls + 2 * wide, "prompt_tokens": 100 * calls + 3000 * wide, "completion_tokens": calls + 7050 * wide,
    }
    for prompt, kwargs in stub.calls:
        assert "- Receipt: A shop receipt" in prompt or "A. Receipt: A shop receipt" in prompt
        assert questions.DATA in prompt
        assert kwargs == {
            "server": settings.split_url, "model": settings.split_model, "max_tokens": 1, "top_logprobs": 20,
            "timeout_s": SplitModel.TIMEOUT_S,
        }


def test_the_reasoning_decides_against_both_looks_and_the_page_scores_low(monkeypatch):
    # both looks take page 2 for a start and page 3 for a later page; the reasoning says the opposite
    Stub(monkeypatch, [(1, "A"), (2, "B")], answer='{"first_pages": [1, 3]}')
    result = split(file([(1, "A"), (2, "B")]), CATEGORIES)
    assert shape(result) == [("Receipt", [1, 2]), ("Letter", [3])]
    assert [(p.score, p.weakest) for s in result.segments for p in s.pages] == [
        (0.99, "category"), (0.01, "boundary"), (0.01, "boundary"),
    ]


def test_a_break_scores_by_how_far_both_looks_agree_with_it(monkeypatch):
    monkeypatch.setattr(Confidence, "RIGHT", 1.0)
    monkeypatch.setattr(Confidence, "PAIR_WEIGHT", 0.5)
    monkeypatch.setattr(Confidence, "NOTE_WEIGHT", 0.25)
    sure, half = Note(1.0, "", ""), NO_NOTE

    def odds(p: float) -> float:
        return math.log(p / (1 - p))

    assert odds(Confidence.of_break(True, 2.0, half)) == pytest.approx(1 + 0.5 * 2)
    assert odds(Confidence.of_break(False, 2.0, half)) == pytest.approx(1 - 0.5 * 2)
    # neither look counts for more than 5
    assert odds(Confidence.of_break(True, 13.8, sure)) == pytest.approx(1 + 0.5 * 5 + 0.25 * 5)
    assert odds(Confidence.of_break(False, None, half)) == pytest.approx(1 + 0.5 * math.log(99))  # its number joins it


def test_the_reasoning_reads_the_notes_the_answers_and_the_words_of_every_page(monkeypatch):
    docs = [(2, "A"), (1, "B")]
    stub = Stub(monkeypatch, docs, new={2: (0.5,) * 3})
    split(file(docs), CATEGORIES)
    [(prompt, kwargs)] = stub.reasoned
    assert kwargs == {
        "server": settings.split_url, "model": settings.split_model,
        "reasoning_tokens": SplitModel.REASONING_TOKENS,
        "max_tokens": SplitModel.REASONING_TOKENS + SplitModel.ANSWER_TOKENS, "seed": SplitModel.SEED,
    }
    assert "\n- Receipt: A shop receipt\n- Letter: A signed letter\n" in prompt
    assert [line for line in prompt.split("\n") if OUTLINED.match(line)] == [
        "Page 1: Title 1 -- about it | look A: start | look B: start | first words: Text: page-1 doc-d0 kind-A"
        " | last words: Text: page-1 doc-d0 kind-A",
        "Page 2: Title 2 -- about it | look A: goes on | look B: unsure | first words: Text: page-2 doc-d0 kind-A"
        " | last words: Text: page-2 doc-d0 kind-A",
        "Page 3: Title 3 -- about it | look A: start | look B: start | first words: Text: page-3 doc-d1 kind-B"
        " | last words: Text: page-3 doc-d1 kind-B",
    ]


def test_a_long_file_is_noted_in_windows(monkeypatch):
    docs = [(30, "A")]
    stub = Stub(monkeypatch, docs)
    assert shape(split(file(docs), CATEGORIES)) == [("Receipt", list(range(1, 31)))]
    shows = sorted([int(page) for page, _ in NOTED.findall(prompt)] for prompt, _ in stub.windows)
    assert shows == [list(range(1, 17)), list(range(8, 24)), list(range(15, 31))]
    for prompt, kwargs in stub.windows:
        window = range(int(NOTED.search(prompt)[1]), int(NOTED.findall(prompt)[-1][0]) + 1)
        assert kwargs == {
            "server": settings.split_url, "model": settings.split_model, "regex": PageNotes.pattern(window),
            "max_tokens": 1440, "top_logprobs": 8, "timeout_s": SplitModel.TIMEOUT_S,
        }


def refusal(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "http://split.test")
    return httpx.HTTPStatusError("refused", request=request, response=httpx.Response(status, request=request))


@pytest.mark.parametrize("none", ["", "I could not decide", '{"first_pages": []}', refusal(400)])
def test_without_an_answer_about_the_whole_file_the_three_questions_decide(monkeypatch, none):
    docs = [(2, "A"), (1, "B")]
    Stub(monkeypatch, docs, answer=none)
    assert shape(split(file(docs), CATEGORIES)) == [("Receipt", [1, 2]), ("Letter", [3])]


@pytest.mark.parametrize("error", [refusal(413), models.ModelServerUnavailable("down")])
def test_a_failed_call_about_the_whole_file_raises(monkeypatch, error):
    Stub(monkeypatch, [(2, "A")], answer=error)
    with pytest.raises(type(error)):
        split(file([(2, "A")]), CATEGORIES)


def test_the_three_answers_are_averaged_as_log_odds(monkeypatch):
    # page 2: odds 4, 4 and 1/2 multiply to 8, whose cube root is 2, so it starts a document with probability 2/3
    # page 3: odds 4, 1/4 and 1/27 multiply to 1/27, whose cube root is 1/3, so it carries on with probability 3/4
    docs = [(1, "A"), (2, "B")]
    Stub(monkeypatch, docs, new={2: (0.8, 0.8, 1 / 3), 3: (0.8, 0.2, 1 / 28)}, answer="none")
    result = split(file(docs), CATEGORIES)
    assert shape(result) == [("Receipt", [1]), ("Letter", [2, 3])]
    assert [p.score for s in result.segments for p in s.pages] == [0.67, 0.67, 0.75]


@pytest.mark.parametrize("probability, starts, score", [(0.34, True, 0.34), (0.33, False, 0.67)])
def test_a_page_starts_a_document_from_a_probability_of_one_third(monkeypatch, probability, starts, score):
    docs = [(1, "A"), (1, "A")]
    Stub(monkeypatch, docs, new={2: (probability,) * 3}, answer="none")
    result = split(file(docs), CATEGORIES)
    assert len(result.segments) == (2 if starts else 1)
    assert result.segments[-1].pages[-1].score == score


def test_the_fit_is_a_scale_and_a_shift_of_the_average_log_odds(monkeypatch):
    monkeypatch.setattr(Splitter, "SCALE", 2.0)
    monkeypatch.setattr(Splitter, "SHIFT", math.log(3))
    docs = [(1, "A"), (1, "A")]
    Stub(monkeypatch, docs, new={2: (0.5, 0.5, 0.5)})  # odds 1, squared, times 3: probability 3/4
    assert [s.score for s in split(file(docs), CATEGORIES).segments] == [0.75, 0.75]


def test_a_picture_is_the_page_image_with_its_longer_side_at_the_measured_size(monkeypatch):
    monkeypatch.undo()  # the real pictures
    for size, large, small in (((1224, 1584), (791, 1024), (495, 640)), ((1000, 500), (1024, 512), (640, 320))):
        stored = io.BytesIO()
        Image.new("L", size, 200).save(stored, "WEBP")
        pictures = PagePictures(lambda page, stored=stored: stored.getvalue())
        for part, expected in ((pictures.sheet(0), large), (pictures.small(0), small)):
            kind, data = part["image_url"]["url"].split(",")
            picture = Image.open(io.BytesIO(base64.b64decode(data)))
            assert kind == "data:image/jpeg;base64" and (picture.format, picture.size) == ("JPEG", expected)


def test_one_very_sure_answer_does_not_silence_the_other_two(monkeypatch):
    stub = Stub(monkeypatch, [(1, "A"), (1, "A")], answer="none")

    def chat(image, parts, **kwargs):
        prompt = shown(parts)
        if "regex" in kwargs or KIND in prompt:
            return stub(image, parts, **kwargs)
        if questions.SINGLE_QUESTION in prompt:
            return reply({"B": 1.0})  # "a later page", the other letter not even listed
        return answer(0.9999, "A" if f"A. {questions.NEW_PAGE}" in prompt else "B")

    monkeypatch.setattr(models, "chat", chat)
    assert shape(split(file([(1, "A"), (1, "A")]), CATEGORIES)) == [("Receipt", [1]), ("Receipt", [2])]


@pytest.mark.parametrize("answer", [None, "none"])  # with the reasoning and without
def test_a_page_whose_printed_number_carries_on_is_not_asked_about(monkeypatch, answer):
    docs = [(3, "A"), (1, "B")]
    stub = Stub(monkeypatch, docs, new={3: (0.99,) * 3}, answer=answer)  # the model would cut page 3 off
    doc = file(docs)
    for page, number in ((2, "2"), (3, "3")):
        doc.result.chunks[0].blocks.append(block(f"p{page}-b2", "Footer", number, page=page))
    result = split(doc, CATEGORIES)
    assert shape(result) == [("Receipt", [1, 2, 3]), ("Letter", [4])]
    assert {page for page, _ in stub.asked} == {2, 4}
    assert "Page 3: Title 3 -- about it | look A: goes on | look B: goes on, by its printed" in stub.reasoned[0][0]
    assert result.segments[0].pages[1].score == 0.99


def test_three_documents_of_one_category_in_a_row_stay_three(monkeypatch):
    docs = [(1, "A"), (1, "A"), (1, "A")]
    Stub(monkeypatch, docs)
    assert shape(split(file(docs), CATEGORIES)) == [
        ("Receipt", [1]), ("Receipt", [2]), ("Receipt", [3]),
    ]


def test_a_category_is_read_from_the_first_pages_of_a_document_only(monkeypatch):
    stub = Stub(monkeypatch, [(5, "A")])
    split(file([(5, "A")]), CATEGORIES)
    prompt = next(prompt for prompt, _ in stub.calls if KIND in prompt)
    sheets = [(MARK.search(text)[1], picture) for _, picture, text in SHEET.findall(prompt)]
    assert sheets == [("1", "1"), ("2", "2"), ("3", "")]  # the third as text only
    assert f"C. {questions.NO_KIND}" in prompt and "If no description fits, choose C." in prompt


def test_the_score_and_weakest_of_each_page(monkeypatch):
    # documents: pages 1-2, page 3, pages 4-5. Answers for pages 2..5: same .9, new .6, new .95, same .8.
    # Category answers: .97, .99, .7.
    #   page 1: category .97; no break before it, and it does not end its document       -> .97 category
    #   page 2: category .97; joined .9; ends its document with page 3's .6             -> .60 boundary
    #   page 3: category .99; cut .6; ended by page 4's .95                             -> .60 boundary
    #   page 4: category .7; cut .95                                                    -> .70 category
    #   page 5: category .7; joined .8; the file's last page, so nothing after it       -> .70 category
    docs = [(2, "A"), (1, "B"), (2, "A")]
    new = {2: (0.1,) * 3, 3: (0.6,) * 3, 4: (0.95,) * 3, 5: (0.2,) * 3}
    Stub(monkeypatch, docs, new=new, kinds={1: 0.97, 3: 0.99, 4: 0.7})
    result = split(file(docs), CATEGORIES)
    assert [s.pages for s in result.segments] == [
        (Page(1, 0.97, "category"), Page(2, 0.6, "boundary")),
        (Page(3, 0.6, "boundary"),),
        (Page(4, 0.7, "category"), Page(5, 0.7, "category")),
    ]
    assert [s.score for s in result.segments] == [0.6, 0.6, 0.7]
    assert result.status == "succeeded"


def test_a_tie_between_the_two_scores_is_the_category():
    assert Confidence.of_page(2, 0.48, [0.48], False) == Page(2, 0.48, "category")


def test_a_category_is_scored_among_the_letters_only(monkeypatch):
    monkeypatch.setattr(models, "chat", lambda *a, **kw: reply({"The": 0.5, "B": 0.4, "A": 0.1}))
    segment = split(file([(1, "B")]), CATEGORIES).segments[0]
    assert segment.category == "Letter" and segment.score == 0.8


def test_without_uncategorized_the_next_likeliest_category_is_taken_from_the_same_reply(monkeypatch):
    calls = []

    def chat(image, parts, **kwargs):
        calls.append(parts)
        return reply({"C": 0.7, "A": 0.1, "B": 0.2})

    monkeypatch.setattr(models, "chat", chat)
    kept = split(file([(1, "C")]), CATEGORIES)
    assert kept.segments[0].category == UNCATEGORIZED and kept.segments[0].score == 0.7
    forced = split(file([(1, "C")]), CATEGORIES, allow_uncategorized=False)
    assert forced.segments[0].category == "Letter" and forced.segments[0].score == 0.2
    assert len(calls) == 2 and calls[0] == calls[1]  # one call each, "none" offered both times

    monkeypatch.setattr(models, "chat", lambda *a, **kw: reply({"C": 0.9}))
    with pytest.raises(ValueError, match="no other choice"):
        split(file([(1, "C")]), CATEGORIES, allow_uncategorized=False)


def test_an_unread_page_has_no_score_and_makes_the_split_partial(monkeypatch):
    Stub(monkeypatch, [(2, "A"), (1, "B")])
    doc = file([(2, "A"), (1, "B")])
    scores = PageScores(native_text=None, layout=None, ocr=None)
    doc.pages = [
        PageInfo(page=p, width=1, height=1, rotation=0, text_source="none", scores=scores,
                 error=PageError(code="x", message="x") if p == 3 else None)
        for p in (1, 2, 3)
    ]
    result = split(doc, CATEGORIES)
    assert result.status == "partial"
    assert result.segments[1].pages == (Page(3, None, None),) and result.segments[1].score is None
    assert result.segments[0].score == 0.99


def refusing(monkeypatch, times: int, status: int = 400) -> list[str]:
    """The stub, refusing the first `times` questions about sheets; returns every one sent."""
    stub, prompts = Stub(monkeypatch, [(2, "A")]), []
    monkeypatch.setattr(SplitModel, "CONCURRENCY", 1)

    def chat(image, parts, **kwargs):
        if "regex" not in kwargs:
            prompts.append(shown(parts))
            if len(prompts) <= times:
                raise refusal(status)
        return stub(image, parts, **kwargs)

    monkeypatch.setattr(models, "chat", chat)
    return prompts


def test_a_prompt_too_long_is_sent_again_with_half_of_each_page(monkeypatch):
    prompts = refusing(monkeypatch, 2)
    result = split(file([(2, "A")], filler="word " * 1000), CATEGORIES)
    assert shape(result) == [("Receipt", [1, 2])]
    sheets = [len(SHEET.findall(p)[0][2]) for p in prompts[:3]]
    assert [round(n * 0.33, -2) for n in sheets] == [800, 400, 200]
    assert result.usage["calls"] == 6  # refused calls are not counted


@pytest.mark.parametrize("times, status, sent", [(3, 400, 3), (1, 413, 1)])
def test_a_prompt_still_refused_raises(monkeypatch, times, status, sent):
    prompts = refusing(monkeypatch, times, status)
    with pytest.raises(httpx.HTTPStatusError):
        split(file([(2, "A")]), CATEGORIES)
    assert prompts.count(prompts[0]) == sent  # other questions may have started meanwhile


@pytest.mark.parametrize("pages", [1, 2])  # a category answer, a break answer
@pytest.mark.parametrize("bad", [reply({"maybe": 0.9}), models.Reply("A", None, "length", 1, 1)])  # no token
def test_a_reply_that_cannot_be_read_raises_without_document_text(monkeypatch, bad, pages):
    stub = Stub(monkeypatch, [(pages, "A")])
    monkeypatch.setattr(models, "chat", lambda *a, **kw: stub(*a, **kw) if "regex" in kw else bad)
    with pytest.raises(ValueError, match="none of the letters") as e:
        split(file([(pages, "A")], filler="Zebulon Quarry"), CATEGORIES)
    assert "Zebulon" not in str(e.value) and "maybe" not in str(e.value)


def test_an_unavailable_model_server_propagates_and_stops_the_rest(monkeypatch):
    calls = []

    def chat(*a, **kw):
        calls.append(1)
        raise models.ModelServerUnavailable("down")

    monkeypatch.setattr(models, "chat", chat)
    monkeypatch.setattr(SplitModel, "CONCURRENCY", 1)
    with pytest.raises(models.ModelServerUnavailable):
        split(file([(1, "A")] * 30), CATEGORIES)
    assert len(calls) < 29


def test_chat_asks_for_top_logprobs_only_when_told_to(model_server):
    model_server.reply = lambda body: "A"
    assert models.chat(None, "q", choice=["A", "B"]).top_logprobs == []
    models.chat(None, "q", choice=["A", "B"], top_logprobs=20)
    plain, asked = (json.loads(r.content) for r in model_server.requests)
    assert "top_logprobs" not in plain and asked == {**plain, "top_logprobs": 20}


def test_chat_asks_another_server_and_model_only_when_told_to(model_server):
    model_server.reply = lambda body: "A"
    parts = [{"type": "text", "text": "q"}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,"}}]
    models.chat(None, "q")
    models.chat(b"png", "q", server="http://split.test", model="larger")
    models.chat(None, parts, server="http://split.test", model="larger")
    plain, image, several = model_server.requests
    assert (plain.url.host, json.loads(plain.content)["model"]) == ("vlm.test", settings.vlm_model)
    for request in (image, several):
        assert (request.url.host, json.loads(request.content)["model"]) == ("split.test", "larger")
    assert json.loads(several.content)["messages"] == [{"role": "user", "content": parts}]
    with pytest.raises(models.ModelServerUnavailable):
        models.chat(None, parts, server="")  # Split's server not set: never the VLM's instead


def test_chat_returns_the_alternatives_of_each_token(monkeypatch, model_server):
    def handler(request):
        top = [{"token": "B", "logprob": -0.1}, {"token": "A", "logprob": -2.5}, {"token": "B", "logprob": -9.0}]
        content = [{"token": "B", "logprob": -0.1, "top_logprobs": top}]
        choice = {"message": {"content": "B"}, "finish_reason": "stop", "logprobs": {"content": content}}
        return httpx.Response(200, json={"choices": [choice]})

    monkeypatch.setattr(models, "transport", httpx.MockTransport(handler))
    assert models.chat(None, "q", top_logprobs=3).top_logprobs == [{"B": -0.1, "A": -2.5}]


def streamed(*events: dict) -> str:
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events) + "data: [DONE]\n\n"


def piece(finish_reason: str | None = None, **delta: str) -> dict:
    return {"choices": [{"delta": delta, "finish_reason": finish_reason}]}


def reasoned(monkeypatch, *replies: httpx.Response) -> tuple[models.Reply, list[httpx.Request]]:
    requests, left = [], list(replies)

    def handler(request):
        requests.append(request)
        return httpx.Response(200) if request.url.path == "/health" else left.pop(0)

    monkeypatch.setattr(models, "transport", httpx.MockTransport(handler))
    return models.reason(
        "q", server="http://split.test", model="larger", reasoning_tokens=7, max_tokens=9, seed=1
    ), requests


def test_reason_reads_a_reply_as_it_is_written_and_drops_the_reasoning(monkeypatch):
    usage = {"prompt_tokens": 5, "completion_tokens": 7}
    text = streamed(
        piece(role="assistant"), piece(reasoning="first "), piece(content='{"a"'), piece(content=": 1}"),
        piece("stop"), {"choices": [], "usage": usage},
    )
    got, [request] = reasoned(monkeypatch, httpx.Response(200, text=text))
    assert (got.text, got.finish_reason, got.prompt_tokens, got.completion_tokens) == ('{"a": 1}', "stop", 5, 7)
    assert request.url == "http://split.test/v1/chat/completions"
    assert json.loads(request.content) == {
        "model": "larger", "messages": [{"role": "user", "content": "q"}], "max_tokens": 9,
        "thinking_token_budget": 7, "temperature": 0.6, "top_p": 0.95, "seed": 1,
        "chat_template_kwargs": {"enable_thinking": True}, "stream": True, "stream_options": {"include_usage": True},
    }


def test_reason_keeps_the_server_awake_while_the_reply_is_written(monkeypatch):
    monkeypatch.setattr(models, "PING_S", 0.0)
    text = streamed(piece(content="a"), piece("stop"))
    _, requests = reasoned(monkeypatch, httpx.Response(200, text=text))
    assert {r.url.path for r in requests[1:]} == {"/health"} and len(requests) > 2


@pytest.mark.parametrize("response, error", [
    (httpx.Response(200, text=streamed(piece(content="half"))), models.ModelServerUnavailable),  # it broke off
    (httpx.Response(200, text=streamed({"error": {"message": "x"}})), models.ModelServerUnavailable),
    (httpx.Response(503), models.ModelServerUnavailable),
    (httpx.Response(400), httpx.HTTPStatusError),
])
def test_reason_raises_for_a_reply_it_does_not_get_whole(monkeypatch, response, error):
    with pytest.raises(error):
        reasoned(monkeypatch, response)


def test_reason_without_a_server_raises():
    with pytest.raises(models.ModelServerUnavailable):
        models.reason("q", server="", model="larger", reasoning_tokens=7, max_tokens=9, seed=1)
