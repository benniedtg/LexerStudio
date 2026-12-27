"""The notes on windows of pages and the outline of a whole file (M6 plan, §3)."""

import math
import re
from itertools import pairwise

import pytest

from lexer_studio.gpu import models
from lexer_studio.split.notes import NO_NOTE, PAGES_FOLLOW, Note, PageNotes
from lexer_studio.split.outline import Outline
from lexer_studio.split.result import Category

MEMO = [Category("Memo", "A memo")]


@pytest.mark.parametrize("n, expected", [
    (2, [(1, 2)]),
    (20, [(1, 20)]),
    (21, [(1, 16), (6, 21)]),
    (30, [(1, 16), (8, 23), (15, 30)]),
    (36, [(1, 16), (11, 26), (21, 36)]),
])
def test_the_windows_of_a_file(n, expected):
    assert [(w[0], w[-1]) for w in PageNotes.windows(n)] == expected


@pytest.mark.parametrize("n", [*range(2, 120), 500])
def test_the_windows_cover_the_file_and_overlap(n):
    windows = PageNotes.windows(n)
    assert (windows[0][0], windows[-1][-1]) == (1, n)
    assert all(len(w) <= PageNotes.MOST for w in windows)
    assert all(a[-1] - b[0] + 1 >= PageNotes.OVERLAP for a, b in pairwise(windows))


def test_the_message_about_a_window_shows_each_page_under_its_own_number():
    picture = {"type": "image_url", "image_url": {"url": "x"}}
    first, later = (
        PageNotes(MEMO).prompt(window, ["one", "two"], [picture] * 2)
        for window in (range(1, 3), range(8, 10))
    )
    assert [p.get("text") for p in later[1:-1]] == [
        "=== Page 8 ===", None, "Text read from page 8:\n```\none\n```",
        "=== Page 9 ===", None, "Text read from page 9:\n```\ntwo\n```",
    ]
    assert later[2] is picture and later[0]["text"].endswith(PAGES_FOLLOW)
    assert "each one is a document.\n- Memo: A memo\n" in later[0]["text"]
    assert later[-1]["text"].startswith("Pages 8 to 9 are shown above.")
    assert later[-1]["text"].endswith("Page 8 may lie in the middle of a document: earlier pages are not shown.")
    assert first[-1]["text"].endswith("the page before.")


def written(tokens: list[tuple[str, dict[str, float]]]) -> models.Reply:
    return models.Reply(
        "".join(t for t, _ in tokens), None, "stop", 1, 1, tokens=[t for t, _ in tokens],
        top_logprobs=[{word: math.log(p) for word, p in top.items()} for _, top in tokens],
    )


def test_notes_are_read_with_the_probability_of_new():
    reply = written([
        ("8 | New order", {}), (" | a form", {}), (" |", {}),
        (" new", {" new": 0.6, " same": 0.2, "x": 0.2}), ("\n", {}),
        ("9", {}), (" | same", {"same": 1.0}), (" | its back | ", {}), ("s", {"s": 0.5, "same": 0.4, "n": 0.1}),
        ("ame", {}), ("\n", {}),
        ("10 | cut sho", {}),
    ])
    assert re.fullmatch(PageNotes.pattern(range(8, 10)), reply.text.removesuffix("10 | cut sho"))
    assert PageNotes.read(reply) == {
        8: Note(pytest.approx(0.75), "New order", "a form"), 9: Note(pytest.approx(0.1), "same", "its back"),
    }


def test_a_page_in_two_windows_takes_the_note_from_where_it_lies_deeper():
    a, b = ({p: Note(0.5, name, "") for p in window} for name, window in (("a", range(1, 17)), ("b", range(6, 22))))
    notes = PageNotes.merge(21, [(range(1, 17), a), (range(6, 22), b)])
    assert "".join(note.title for note in notes) == "a" * 11 + "b" * 10
    del a[3]
    assert PageNotes.merge(21, [(range(1, 17), a), (range(6, 22), b)])[2] == NO_NOTE


def test_the_outline_says_in_words_what_each_look_took_a_page_for():
    notes = [Note(new, "T", "n") for new in (0.0, 0.9, 0.5, 0.1, 0.09, 0.5)]
    prompt = Outline(MEMO).prompt(notes, [2.0, 0.7, -0.7, -2.0, None], ["a  b\nc"] * 6)
    assert re.findall(r"^Page (\d): T -- n \| look A: (.*) \| look B: (.*) \| first words: a b c \| last words: a b c$",
                      prompt, re.MULTILINE) == [
        ("1", "start", "start"),
        ("2", "start", "start"),
        ("3", "probably a start", "probably a start"),
        ("4", "perhaps a start", "unsure"),
        ("5", "goes on", "probably goes on"),
        ("6", "probably a start", "goes on, by its printed page number"),
    ]
    assert "goes on |" in Outline([]).prompt(notes[:2], [-2.1], ["a", "b"]).split("look B: ")[-1]
    assert "each one is a document of its own.\n- Memo: A memo\n\nBelow is an outline" in prompt
    assert prompt.endswith('{"first_pages": [the number of every page that starts a document, beginning with 1]}')


@pytest.mark.parametrize("text, starts", [
    ('{"first_pages": [1, 3, 5]}', {1, 3, 5}),
    ('```json\n{"first_pages": [\n 3,\n 5\n]}\n```', {1, 3, 5}),  # page 1 always starts one
    ('{"first_pages": [1, 2]} no: {"first_pages": [1, 4]}', {1, 4}),  # the last answer counts
    ('{"first_pages": [0, 4, 6]}', {1, 4}),  # pages the file has not
    ('{"first_pages": []}', None),
    ('{"first_pages": [1, 3', None),
    ("", None),
])
def test_the_starts_named_in_a_reply(text, starts):
    assert Outline.read(text, 5) == starts
