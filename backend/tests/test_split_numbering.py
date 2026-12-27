"""Printed page numbers that join a page to the one before (M6 plan, §3)."""

import pytest

from lexer_studio.split.numbering import PageNumbers


def carries_on(texts: list[str]) -> list[bool]:
    return PageNumbers(texts).carries_on()


def pages(*footers: str | None) -> list[str]:
    return ["Text: words\nText: more words\nText: and more" + (f"\nFooter: {f}" if f else "") for f in footers]


@pytest.mark.parametrize("footers, inside", [
    (["1", "2", "3"], [True, True]),
    (["Page 1 of 4", "Page 2 of 4", "Page 3 of 4"], [True, True]),
    (["page 1/3", "page 2/3"], [True]),
    (["- 4 -", "- 5 -"], [True]),
    (["2", "4", "6"], [True, True]),  # only the fronts were scanned
    (["2", "5"], [False]),
    (["4", None, None, "7"], [True, True, True]),
    (["4", None, None, None, "8"], [False] * 4),  # too far apart to say
    (["1", "2", "1", "2"], [True, False, True]),
    (["2", "1", "4"], [False, False]),  # a page 1 in between: 4 does not carry on from 2
    (["3", "3"], [False]),
    (["5", "4"], [False]),
    (["2 of 3", "3 of 5"], [False]),  # two numberings
    ([None, None], [False]),
    (["4/12", "5/12"], [False]),  # dates of two receipts
    (["04/12/2025", "05/12/2025"], [False]),
])
def test_a_page_is_inside_when_the_numbers_run_on(footers, inside):
    assert carries_on(pages(*footers)) == inside


def test_a_numbering_stamped_on_the_whole_file_says_nothing():
    assert carries_on(pages("11", "12", "13", "14", "15")) == [False] * 4
    assert carries_on(pages("1 of 4", "2 of 4", "3 of 4", "4 of 4")) == [False] * 3
    # the documents' own numbers still count beside it
    both = [f"{text}\nHeader: {k} of 5" for k, text in enumerate(pages("1", "2", "1", "2", None), 1)]
    assert carries_on(both) == [True, False, True, False]


def test_a_stamp_is_known_by_the_share_of_the_file_it_covers():
    # a stamp that could not be read on 6 of 29 pages; the documents under it have no numbers of their own
    stamp = [None if k in (2, 10, 11, 12, 13, 28) else f"Page {k}" for k in range(1, 30)]
    assert carries_on(pages(*stamp)) == [False] * 28
    # one long document's own numbers, on 13 of 20 pages, still join it
    own = [None] * 3 + [str(k) for k in range(1, 14)] + [None] * 4
    assert carries_on(pages(*own)) == [False] * 3 + [True] * 12 + [False] * 4


def test_numbers_inside_the_text_are_not_page_numbers():
    texts = ["Text: a\nText: b\nText: 1\nText: c\nText: d", "Text: a\nText: b\nText: 2\nText: c\nText: d"]
    assert carries_on(texts) == [False]
    assert carries_on(["Text: 1", "Text: 2"]) == [False]  # a number is all there is: not a page number
    assert carries_on([]) == [] and carries_on(["Text: a"]) == []
