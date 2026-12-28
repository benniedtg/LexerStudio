import json

import pytest

from tools.eval_split import load_half, main, passes, score_bundle

# Ten pages: two receipts in a row, a letter, a page that fits nothing, another letter.
LABELS = {
    "category_set": "office",
    "pages": 10,
    "documents": [
        {"pages": [1, 2], "category": "Receipt"},
        {"pages": [3, 3], "category": "Receipt"},
        {"pages": [4, 6], "category": "Letter"},
        {"pages": [7, 7], "category": "uncategorized"},
        {"pages": [8, 10], "category": "Letter"},
    ],
}


def segment(first, last, category, score):
    pages = [{"page": page, "score": score} for page in range(first, last + 1)]
    return {"category": category, "score": score, "pages": pages}


def answer(entry, score=1.0):
    return [segment(*document["pages"], document["category"], score) for document in entry["documents"]]


def test_the_labels_themselves_score_100_percent():
    assert score_bundle(LABELS, answer(LABELS)) == {
        "labelled": 5,
        "right": 5,
        "found": 5,
        "sure": 5,
        "sure_right": 5,
        "breaks": 4,
        "missed": 0,
        "invented": 0,
        "high": 10,
        "high_right": 10,
    }


def test_a_wrong_answer_counted_by_hand():
    segments = [
        segment(1, 3, "Receipt", 0.95),  # two receipts joined: both lost, the break before page 3 missed
        segment(4, 6, "Letter", 0.97),  # right
        segment(7, 7, "Receipt", 0.92),  # right page, wrong category
        segment(8, 8, "Letter", 0.60),  # one letter cut in two: lost, a break invented before page 9
        segment(9, 10, "Letter", 0.90),
    ]
    assert score_bundle(LABELS, segments) == {
        "labelled": 5,
        "right": 1,
        "found": 5,
        "sure": 4,  # 0.90 counts as sure, 0.60 does not
        "sure_right": 1,
        "breaks": 4,
        "missed": 1,
        "invented": 1,
        "high": 9,
        "high_right": 6,  # pages 1, 2, 4, 5, 6 and 10; not 3 (break), 7 (category) or 9 (break)
    }


def test_an_unread_page_is_never_sure():
    counts = score_bundle(LABELS, answer(LABELS, score=None))
    assert (counts["right"], counts["sure"], counts["high"]) == (5, 0, 0)


@pytest.mark.parametrize(
    "spans",
    [
        [(1, 9)],  # page 10 missing
        [(1, 5), (5, 10)],  # page 5 twice
        [(6, 10), (1, 5)],  # out of order
        [(1, 11)],  # a page the file doesn't have
    ],
)
def test_pages_must_each_appear_once_in_order(spans):
    with pytest.raises(ValueError, match="every page once"):
        score_bundle(LABELS, [segment(first, last, "Letter", 0.9) for first, last in spans])


@pytest.mark.parametrize(
    ("right", "labelled", "sure_right", "sure", "expected"),
    [
        (145, 170, 114, 120, (True, True)),
        (144, 170, 113, 120, (False, False)),
        (170, 170, 0, 0, (True, False)),  # never sure is no pass
    ],
)
def test_the_bar(right, labelled, sure_right, sure, expected):
    assert passes({"right": right, "labelled": labelled, "sure_right": sure_right, "sure": sure}) == expected


@pytest.fixture
def bundles(tmp_path):
    def write(folder, files):
        folder.mkdir(exist_ok=True)
        sets = {"office": [{"name": "Receipt", "description": "A till receipt."}]}
        (folder / "labels.json").write_text(json.dumps({"category_sets": sets, "files": files}))

    joined = LABELS | {"documents": [document | {"from": "01-single.pdf"} for document in LABELS["documents"]]}
    write(tmp_path, {"first.pdf": LABELS, "01-single.pdf": LABELS})
    write(tmp_path / "joined", {"joined.pdf": joined})
    write(tmp_path / "real", {"later-1.pdf": LABELS | {"half": "tuning"}, "later-2.pdf": LABELS | {"half": "checking"}})
    write(tmp_path / "gate", {"new.pdf": LABELS | {"half": "checking"}})
    write(tmp_path / "fresh", {"newer.pdf": LABELS})
    return tmp_path


def test_halves_share_no_bundle_and_leave_out_the_single_files(bundles):
    assert set(load_half(bundles, "tuning")) == {"joined.pdf", "later-1.pdf"}
    assert set(load_half(bundles, "checking")) == {"first.pdf", "later-2.pdf"}
    assert set(load_half(bundles, "gate")) == {"new.pdf"}
    assert set(load_half(bundles, "fresh")) == {"newer.pdf"}
    later = load_half(bundles, "checking")["later-2.pdf"]
    assert later["path"] == bundles / "real" / "later-2.pdf"
    assert later["categories"] == [{"name": "Receipt", "description": "A till receipt."}]


def test_report_adds_up_the_half(bundles, tmp_path, capsys):
    (tmp_path / "first.json").write_text(json.dumps({"segments": answer(LABELS)}))
    (tmp_path / "later-2.json").write_text(json.dumps({"segments": [segment(1, 10, "Letter", 0.5)]}))
    main(["--half", "checking", "--results", str(tmp_path), "--bundles", str(bundles)])
    out = capsys.readouterr().out
    assert "documents right, bar 85%: 5 of 10 (50.0%): MISS" in out
    assert "right among those scoring 0.90 or more, bar 95%: 5 of 5 (100.0%): pass" in out
    assert "segments scoring 0.90 or more: 5 of 6 (83.3%)" in out


def test_a_missing_result_stops_the_run(bundles, tmp_path):
    with pytest.raises(FileNotFoundError):
        main(["--half", "checking", "--results", str(tmp_path), "--bundles", str(bundles)])
