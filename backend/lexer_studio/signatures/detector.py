"""Finds the signatures on a page. The document VLM has no label for one: it writes the strokes down as text ("By: Frank
L. S") or boxes them as a picture. Here the figure classifier the parser ships looks at the page image: at each small
picture, and at each short line that is not print: the PDF's own text does not have it or, on a scan, the OCR and the
model read it differently, or it is only a name or has a signature's label."""

import io
import re
import threading
from dataclasses import dataclass, replace

from PIL import Image

from lexer_studio.signatures.signer import CUE, DATE, SignerLookup, name_in
from lexer_studio.vlmparse import tables
from lexer_studio.vlmparse.agree import agreement
from lexer_studio.vlmparse.regions import Region
from lexer_studio.vlmparse.words import Word

PICTURES = frozenset({"image", "header_image", "footer_image", "seal"})
NOT_SIGNED = frozenset({"table", "chart", "display_formula", "inline_formula", "number"})
# How sure the classifier must be (docs/agentic-eval.md): of strokes alone; of a name read after a signature's label, or
# a picture right over a printed name; and when the model read no name at all, so that a blank line with a handwritten
# date beside it is not called signed.
ALONE, LABELLED, UNREAD = 0.6, 0.1, 0.9
PICTURE_SIZE = (0.6, 0.2)  # of the page: a larger picture is no signature
LINE_CHARS, LINE_HEIGHT = 80, 0.1  # a longer or taller line is no signature's
WINDOW = 3.0  # a line is looked at in windows this many times as wide as it is high, each half over the one before
SAME = 0.8  # how alike a line and a row of words must be to be the same line
PRINT = 0.95  # how alike the OCR's and the model's readings of a scanned line must be for it to be print
LABEL_CHARS = 40  # a longer text with "signature" in it is a sentence, not a label
NEAR = (0.1, 0.03)  # how far from a signature's label its strokes may stand, across and down, as fractions of the page
BATCH = 16

_lock = threading.Lock()  # pages are read at the same time; the classifier already uses the CPU's threads


@dataclass
class _Candidate:
    region: int  # its place in the page's regions
    line: int | None  # which of the region's lines, None for a picture
    box: tuple[float, float, float, float]  # left, top, right, bottom


@dataclass
class _SignedLine:
    """A line with a signature, in the words before it, the name the model read in the strokes, and the words after."""

    before: str
    read: str | None
    after: str
    labelled: bool

    @classmethod
    def of(cls, text: str) -> "_SignedLine":
        cue = next(reversed(list(CUE.finditer(text))), None)
        start = cue.end() if cue else 0
        date = DATE.search(text, start)
        end = date.start() if date else len(text)
        read = name_in(text[start:end], least=1)
        if read:
            return cls(text[:start], read, text[end:], cue is not None)
        if cue and (read := name_in(text[:cue.start()], least=1)):  # the label stands under the signature, or after it
            return cls("", read, text[cue.start():], True)
        return cls(text[:start], None, text[start:], cue is not None)

    def text(self, signer: str | None) -> str:
        mark = f"[Signature: {signer}]" if signer else "[Signature]"
        return " ".join(part for part in (self.before.strip(), mark, self.after.strip()) if part)


def _corners(box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    left, top, width, height = box
    return left, top, left + width, top + height


def _near(a, b) -> bool:
    """Two boxes (corners) no farther apart than NEAR."""
    return max(a[0], b[0]) - min(a[2], b[2]) <= NEAR[0] and max(a[1], b[1]) - min(a[3], b[3]) <= NEAR[1]


class SignatureDetector:
    def __init__(self, png: bytes, words: list[Word], digital: bool):
        """words: the page's text layer, or a scan's OCR; digital: whether they are the text layer's, which never holds
        what was written by hand."""
        self.png, self.words, self.digital = png, words, digital

    def mark(self, regions: list[Region]) -> list[Region]:
        """The regions, each signature as a region of its own (kind "signature", with its `signer`); what else its
        block held stays text, in place."""
        labels = [_corners(r.box) for r in regions if len(r.text) <= LABEL_CHARS and CUE.search(r.text)]
        lines = {n: self._lines(r) for n, r in enumerate(regions) if r.kind not in PICTURES | NOT_SIGNED}
        candidates = [c for n, r in enumerate(regions) for c in self._candidates(n, r, lines.get(n, []))]
        if not candidates:
            return regions
        signed: dict[int, tuple[_Candidate, float]] = {}  # the first signed line of each region: one block, one signer
        printed = SignerLookup(regions)
        for candidate, score in zip(candidates, self._scores(candidates)):
            if score >= self._least(candidate, regions, lines, labels, printed):
                signed.setdefault(candidate.region, (candidate, score))
        regions, second = self._joined(regions, signed, lines)
        names = SignerLookup([r for n, r in enumerate(regions) if n not in signed])
        out: list[Region] = []
        for n, region in enumerate(regions):
            if n in signed:
                out += self._split(region, lines.get(n, []), *signed[n], names)
            elif n not in second:
                out.append(region)
        return [replace(r, order=n) for n, r in enumerate(out)]

    @staticmethod
    def _least(candidate: _Candidate, regions: list[Region], lines: dict, labels: list, printed: SignerLookup) -> float:
        """How sure the classifier must be that the candidate is a signature."""
        if candidate.line is None:  # not a logo or a stamp: a company's name can stand under those
            picture = regions[candidate.region]
            return LABELLED if picture.kind == "image" and printed.under(picture.box, []) else ALONE
        line = _SignedLine.of(lines[candidate.region][candidate.line][0])
        if line.labelled:
            return LABELLED if line.read else UNREAD
        return LABELLED if line.read and any(_near(label, candidate.box) for label in labels) else ALONE

    @staticmethod
    def _joined(regions: list[Region], signed: dict, lines: dict) -> tuple[list[Region], set[int]]:
        """A name signed over two lines ("Michael", "Smith" right under it) as one signature in the first one's place:
        the regions, and which of them went into another."""
        regions, second = list(regions), set()
        words = {n: r for n, r in enumerate(regions) if n in signed and len(lines.get(n, [])) == 1 and name_in(r.text, 1) == r.text}
        for n, first in words.items():
            left, top, right, bottom = _corners(first.box)
            for m, under in words.items():
                a, b, c, d = _corners(under.box)
                if " " in first.text + under.text or not top < b <= bottom + NEAR[1] / 3 or min(right, c) <= max(left, a):
                    continue
                box, text = (min(left, a), top, max(right, c), d), f"{first.text} {under.text}"
                regions[n] = replace(first, box=(box[0], top, box[2] - box[0], d - top), text=text)
                lines[n], signed[n] = [(text, top, d, False)], (_Candidate(n, 0, box), signed[n][1])
                del signed[m]
                second.add(m)
                return regions, second  # one such name on a page
        return regions, second

    def _lines(self, region: Region) -> list[tuple[str, float, float, bool]]:
        """The region's lines as (text, top, bottom, printed): a line's place is that of the row of words it was read
        from, or an even share of the block; printed: the PDF's own text has it or, on a scan, the OCR reads the same
        and it is neither a name nor has a signature's label."""
        texts = [t.strip() for t in tables.plain_marks(region.text).splitlines() if t.strip()]
        left, top, width, height = region.box
        rows: dict[tuple[int, int], list[Word]] = {}
        for w in self.words:
            if left <= (w.box[0] + w.box[2]) / 2 <= left + width and top <= (w.box[1] + w.box[3]) / 2 <= top + height:
                rows.setdefault((w.group, w.line), []).append(w)
        left_over = list(rows.values())
        found, alike = [], []
        for text in texts:
            row, like = next(
                ((r, a) for r in left_over if (a := agreement(" ".join(w.text for w in r), text)) >= SAME), (None, 0.0)
            )
            if row is not None:
                left_over = left_over[left_over.index(row) + 1:]
            found.append(row)
            alike.append(like)
        tops = [top]
        for k, row in enumerate(found[1:], 1):
            tops.append(max(tops[-1], min(w.box[1] for w in row) if row else top + height * k / len(texts)))
        out = []
        for k, text in enumerate(texts):
            bottom = tops[k + 1] if k + 1 < len(texts) else top + height
            printed = alike[k] > 0 if self.digital else (
                alike[k] >= PRINT and not CUE.search(text) and name_in(text, least=1) != text
            )
            out.append((text, tops[k], bottom, printed))
        return out

    def _candidates(self, n: int, region: Region, lines) -> list[_Candidate]:
        left, top, width, height = region.box
        if region.kind in PICTURES:
            if width >= PICTURE_SIZE[0] or height >= PICTURE_SIZE[1]:
                return []
            dx, dy = 0.15 * width, 0.15 * height
            return [_Candidate(n, None, (left - dx, top - dy, left + width + dx, top + height + dy))]
        return [
            _Candidate(n, k, (self._after_label(text, (left, start, left + width, end)), start, left + width, end))
            for k, (text, start, end, printed) in enumerate(lines)
            if not printed and len(text) <= LINE_CHARS and 0 < end - start <= LINE_HEIGHT
            and re.search(r"[^\W\d_]", DATE.sub("", text))  # letters, and not only a date's
        ]

    def _after_label(self, text: str, box) -> float:
        """Where the strokes of a line start: after its label, when that is printed first ("By:" with a rule under the
        blank looks like a signature to the classifier), else where the line does."""
        label = _SignedLine.of(text).before.split()
        if not label:
            return box[0]
        last = label[-1].rstrip("_").lower()
        ends = [
            w.box[0] + (w.box[2] - w.box[0]) * len(last) / len(w.text)  # the word may hold the rule too: "By:______"
            for w in self.words
            if w.text.lower().startswith(last) and not w.text[len(last):].strip("_:")
            and box[0] <= (w.box[0] + w.box[2]) / 2 <= box[2] and box[1] <= (w.box[1] + w.box[3]) / 2 <= box[3]
        ]
        return max(ends, default=box[0])

    def _scores(self, candidates: list[_Candidate]) -> list[float]:
        """Each candidate's highest "signature" score over its windows."""
        page = Image.open(io.BytesIO(self.png)).convert("RGB")
        crops, owner = [], []
        for n, candidate in enumerate(candidates):
            for box in [candidate.box] if candidate.line is None else self._windows(candidate.box, page.size):
                crops.append(self._crop(page, box))
                owner.append(n)
        best = [0.0] * len(candidates)
        for n, score in zip(owner, self._classify(crops)):
            best[n] = max(best[n], score)
        return best

    @staticmethod
    def _windows(box, size: tuple[int, int]) -> list[tuple[float, float, float, float]]:
        left, top, right, bottom = box
        wide = WINDOW * (bottom - top) * size[1] / size[0]
        if right - left <= 1.5 * wide:
            return [box]
        steps = int((right - left - wide) / (wide / 2)) + 1
        starts = [left + k * wide / 2 for k in range(steps)] + [right - wide]
        return [(x, top, x + wide, bottom) for x in starts]

    @staticmethod
    def _crop(page: Image.Image, box) -> Image.Image:
        """The box of the page, on white at least half as high as it is wide and no higher: the classifier's pictures
        are squarer than a signature's line."""
        width, height = page.size
        x, y = int(max(0.0, box[0]) * width), int(max(0.0, box[1]) * height)
        part = page.crop((x, y, max(int(min(1.0, box[2]) * width), x + 4), max(int(min(1.0, box[3]) * height), y + 4)))
        w, h = max(part.width, 2 * part.height), max(part.height, part.width // 2)
        out = Image.new("RGB", (w, h), "white")
        out.paste(part, ((w - part.width) // 2, (h - part.height) // 2))
        return out

    @staticmethod
    def _classify(crops: list[Image.Image]) -> list[float]:
        from docling.models.inference_engines.image_classification.base import ImageClassificationEngineInput

        from lexer_studio.parse.figure_classifier import _classifier

        scores = []
        with _lock:
            model = _classifier()
            for k in range(0, len(crops), BATCH):
                batch = [ImageClassificationEngineInput(image=crop) for crop in crops[k:k + BATCH]]
                for out in model.engine.predict_batch(batch):
                    scores.append(next(
                        (float(s) for i, s in zip(out.label_ids, out.scores) if model._classes[i] == "signature"), 0.0
                    ))
        return scores

    @staticmethod
    def _split(region: Region, lines, candidate: _Candidate, score: float, names: SignerLookup) -> list[Region]:
        left, top, width, height = region.box
        if candidate.line is None:
            line, box, k = _SignedLine("", None, "", False), region.box, 0
        else:
            k = candidate.line
            line, box = _SignedLine.of(lines[k][0]), (left, lines[k][1], width, lines[k][2] - lines[k][1])
        signer, sure = names.find(box, [text for text, *_ in lines[k + 1:]], line.read)

        def rest(part) -> list[Region]:
            if not part:
                return []
            within = (left, part[0][1], width, part[-1][2] - part[0][1])
            return [replace(region, box=within, text="\n".join(text for text, *_ in part))]

        return [
            *rest(lines[:k]),
            replace(region, box=box, kind="signature", text=line.text(signer), signer=signer, sure=sure, score=score, level=None),
            *rest(lines[k + 1:] if candidate.line is not None else []),
        ]
