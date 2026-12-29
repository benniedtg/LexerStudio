"""A page's text as pieces, read from the PDF's own characters."""

import ctypes
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from docling.utils.locks import pypdfium2_lock

from lexer_studio.fastmode.piece import Box, Piece


@dataclass
class Text:
    """The page's pieces that run in one direction, in the frame where they read left to right."""

    turn: int  # clockwise degrees from the page without /Rotate to that frame
    width: float
    height: float
    slanted: bool = False  # off the page's axes (a watermark): each piece stands alone
    pieces: list[Piece] = field(default_factory=list)

    @property
    def count(self) -> int:
        return sum(len(p.text) for p in self.pieces)


@dataclass
class PageText:
    """What one page prints. The first text runs in the page's reading direction; the others are printed sideways on
    it (a stamp in the margin, a turned table)."""

    number: int  # 1-indexed
    width: float  # points, turned upright
    height: float
    rotation: int  # the /Rotate that shows the page upright
    texts: list[Text]
    problem: str | None = None  # why the page has no text to use
    bookmarks: tuple[str, ...] = ()  # the titles of the PDF's bookmarks that lead here

    def shown(self, text: Text, box: Box) -> Box:
        """A box of `text`, on the page as shown."""
        return PageReader.turned(box, (self.rotation - text.turn) % 360, text.width, text.height)


class PageReader:
    """Reads pages through pdfium: two calls for each character (what it is, where it is). The slower questions, its
    font and angle, are asked only where a piece starts and ends."""

    # Gaps, as fractions of the character's height. A space is printed or left out by the PDF; without one, a gap this
    # wide still parts two words. pdfium also adds spaces of its own, some inside words: those need a visible gap.
    WORD_GAP, ADDED_SPACE_GAP = 0.2, 0.04
    PIECE_GAP = 0.9
    KERNING = 0.5  # how far a character may reach back over the one before it
    SLANT = 10  # degrees off the page's axes from which text is not laid out in lines (a watermark)
    LINE_CHARS = 20  # the page's direction is that of its lines this long: short labels do not turn it
    MIN_CHARS = 20  # fewer characters than this on a page that is mostly a picture: a scan with a stamp
    PICTURE_SHARE = 0.5
    BROKEN_SHARE = 0.1  # of the characters

    BOLD = re.compile(r"bold|black|heavy|semib|demi|medi(?!um)|^(?:[A-Z]{6}\+)?(?:cmbx|sfbx|cmssbx)", re.I)
    ITALIC = re.compile(r"ital|obli|cmti|sfti", re.I)
    CODES = re.compile(r"/G\d+|GLYPH<|\(cid:\d+\)")  # glyph numbers written out, where the font names no letters

    NO_TEXT = "The page has no text to read: it is a scan or a picture."
    BROKEN = "The page's text cannot be read: its fonts do not say which letters they show."
    RIGHT_TO_LEFT = "The page is in a script that runs right to left, whose order cannot be read from positions."

    def __init__(self, pdf: pdfium.PdfDocument):
        self.pdf = pdf
        self._rect, self._flags = pdfium_c.FS_RECTF(), ctypes.c_int()
        self._name = ctypes.create_string_buffer(128)
        self._fonts: dict[bytes, tuple[bool, bool]] = {}
        self._bookmarks = self._outline()

    @staticmethod
    def turned(box: Box, turn: int, width: float, height: float) -> Box:
        """A box on a width x height page, on that page turned clockwise by `turn` degrees."""
        l, t, r, b = box  # noqa: E741
        if turn == 90:
            return height - b, l, height - t, r
        if turn == 180:
            return width - r, height - b, width - l, height - t
        if turn == 270:
            return t, width - r, b, width - l
        return box

    def read(self, number: int) -> PageText:
        """Page `number` (1-indexed). Filled-in form fields become part of the page first: pdfium's text leaves them
        out otherwise."""
        with pypdfium2_lock:  # pdfium is not thread-safe
            page = self.pdf[number - 1]
            if pdfium_c.FPDFPage_Flatten(page, pdfium_c.FLAT_NORMALDISPLAY) == pdfium_c.FLATTEN_SUCCESS:
                page.close()
                page = self.pdf[number - 1]
            # Not get_cropbox(): it says Letter for a page that inherits its boxes from the page tree.
            x0, y0, x1, y1 = page.get_bbox()
            width, height = x1 - x0, y1 - y0
            textpage = page.get_textpage()
            texts = self._texts(textpage.raw, x0, y1, width, height)
            textpage.close()
            straight = [text for text in texts if not text.slanted]
            rotation = self._direction(straight) if straight else page.get_rotation()
            problem = self._problem(texts, page, width * height)
            page.close()
        texts.sort(key=lambda text: (text.slanted, text.turn != rotation))
        across = rotation in (90, 270)
        return PageText(
            number, height if across else width, width if across else height, rotation, [] if problem else texts, problem,
            tuple(self._bookmarks.get(number, ())),
        )

    def _outline(self) -> dict[int, list[str]]:
        """The bookmarks' titles, by the page they lead to."""
        found: dict[int, list[str]] = {}
        with pypdfium2_lock:
            for bookmark in self.pdf.get_toc():
                index = dest.get_index() if (dest := bookmark.get_dest()) else None
                if index is not None:
                    found.setdefault(index + 1, []).append(bookmark.get_title())
        return found

    def _texts(self, raw, x0: float, y1: float, width: float, height: float) -> list[Text]:
        """The page's characters as pieces, by direction."""
        unicode_of, box_of = pdfium_c.FPDFText_GetUnicode, pdfium_c.FPDFText_GetLooseCharBox
        generated, rect, ref = pdfium_c.FPDFText_IsGenerated, self._rect, ctypes.byref(self._rect)
        texts: dict[int, Text] = {}
        slanted = Text(0, width, height, slanted=True)
        cur: Piece | None = None  # the piece being read, how far its page is turned, and its last character
        turn, tilted, count, end = 0, False, 0, 0
        ends: list[tuple[Piece, int]] = []
        space, code_before, box_before = None, 0, None  # space: "printed", "added" (by pdfium) or None
        for i in range(pdfium_c.FPDFText_CountChars(raw)):
            code = unicode_of(raw, i)
            if code in (32, 160, 9):
                if space != "printed":
                    space = "added" if generated(raw, i) == 1 else "printed"
                continue
            hyphen = code in (0x02, 0xFFFE)  # how pdfium marks a hyphen that ends a line
            if not hyphen and (code < 32 or 0xD800 <= code <= 0xDFFF):
                continue
            box_of(raw, i, ref)
            l, t, r, b = rect.left - x0, y1 - rect.top, rect.right - x0, y1 - rect.bottom  # noqa: E741
            # pdfium's text ignores the crop box: another page's characters, on a spread cut in two (parse/ingest.py)
            if not (0 <= (l + r) / 2 <= width and 0 <= (t + b) / 2 <= height):
                continue
            character = "-" if hyphen else chr(code)
            if cur is not None and box_before is not None:
                same = (l, t, r, b) == box_before
                if same and (code != code_before or character in "ft"):  # the next letter of a ligature ("fi", "ff")
                    cur.text += character
                    code_before = code
                    continue
                if code == code_before and abs(l - box_before[0]) < 1 and abs(t - box_before[1]) < 1:
                    continue  # drawn twice to look bold
            box_before, code_before = (l, t, r, b), code
            if cur is not None and not tilted:
                if turn:
                    l, t, r, b = self.turned(box_before, turn, width, height)  # noqa: E741
                h = b - t
                gap = l - cur.r
                if (
                    -self.KERNING * h <= gap <= self.PIECE_GAP * h
                    and min(cur.b, b) - max(cur.t, t) >= 0.5 * min(cur.b - cur.t, h)
                ):
                    if (
                        gap > self.WORD_GAP * h
                        or (space == "printed" and gap > -0.1 * h)
                        or (space == "added" and gap > self.ADDED_SPACE_GAP * h)
                    ):
                        cur.text += " "
                    cur.text += character
                    cur.r = max(cur.r, r)
                    if h > cur.b - cur.t:
                        cur.t, cur.b = t, b
                    cur.size += h
                    count, end, space = count + 1, i, None
                    continue
            angle = math.degrees(pdfium_c.FPDFText_GetCharAngle(raw, i))
            tilt = abs(angle - round(angle / 90) * 90) > self.SLANT
            if tilt and tilted:
                cur.text += (" " if space else "") + character
                l, t, r, b = box_before  # noqa: E741
                cur.l, cur.t, cur.r, cur.b = min(cur.l, l), min(cur.t, t), max(cur.r, r), max(cur.b, b)
                space = None
                continue
            if cur is not None and not tilted:
                cur.size /= count
                ends.append((cur, end))
            # pdfium measures a character's angle the other way round from /Rotate (parse/ingest.read_pages)
            tilted, turn = tilt, 0 if tilt else (360 - round(angle / 90) * 90) % 360
            l, t, r, b = self.turned(box_before, turn, width, height)  # noqa: E741
            cur = Piece(character, l, t, r, b, b - t, *self._style(raw, i))
            count, end, space = 1, i, None
            if tilted:
                slanted.pieces.append(cur)
                continue
            if turn not in texts:
                across = turn in (90, 270)
                texts[turn] = Text(turn, height if across else width, width if across else height)
            texts[turn].pieces.append(cur)
        if cur is not None and not tilted:
            cur.size /= count
            ends.append((cur, end))
        for piece, last in ends:  # bold only if its last letter is too: a paragraph can open with bold words
            if (piece.bold or piece.italic) and len(piece.text) > 1:
                bold, italic = self._style(raw, last)
                piece.bold, piece.italic = piece.bold and bold, piece.italic and italic
        for text in texts.values():
            text.pieces = self._once(text.pieces)
        return [*texts.values(), *([slanted] if slanted.pieces else [])]

    def _style(self, raw, i: int) -> tuple[bool, bool]:
        """Whether the character is bold, and italic: by its font's name (TeX fonts set no flag) or flags."""
        pdfium_c.FPDFText_GetFontInfo(raw, i, self._name, len(self._name), ctypes.byref(self._flags))
        name = self._name.value
        if name not in self._fonts:
            text = name.decode("utf-8", "ignore")
            self._fonts[name] = bool(self.BOLD.search(text)), bool(self.ITALIC.search(text))
        bold, italic = self._fonts[name]
        return bold or bool(self._flags.value & 1 << 18), italic or bool(self._flags.value & 1 << 6)

    @staticmethod
    def _once(pieces: list[Piece]) -> list[Piece]:
        """The pieces without those printed again over themselves (a drawn-twice bold, a shadow)."""
        kept, at = [], {}
        for p in pieces:
            places = at.setdefault(p.text, [])
            if not any(abs(p.l - l) < 1 and abs(p.t - t) < 1 for l, t in places):  # noqa: E741
                places.append((p.l, p.t))
                kept.append(p)
        return kept

    def _direction(self, texts: list[Text]) -> int:
        """The turn that shows the page upright: that of most characters in long lines, or of most characters."""
        long = Counter({
            text.turn: sum(len(p.text) for p in text.pieces if len(p.text) >= self.LINE_CHARS) for text in texts
        })
        turn, count = long.most_common(1)[0]
        return turn if count else max(texts, key=lambda text: text.count).turn

    def _problem(self, texts: list[Text], page: pdfium.PdfPage, area: float) -> str | None:
        written = "".join(p.text for text in texts for p in text.pieces)
        if len(written) < self.MIN_CHARS:
            pictures = [
                (right - left) * (top - bottom)
                for o in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=3)
                for left, bottom, right, top in [o.get_bounds()]
            ]
            drawn = pictures or next(page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_PATH], max_depth=3), None)
            if max(pictures, default=0) >= self.PICTURE_SHARE * area or (not written and drawn):
                return self.NO_TEXT
            return None  # a blank page, or a short one
        codes = sum(len(m) for m in self.CODES.findall(written))
        broken = sum(c == "\ufffd" or unicodedata.category(c) in ("Co", "Cn", "Cc") for c in written)
        if codes + broken >= self.BROKEN_SHARE * len(written):
            return self.BROKEN
        letters = [unicodedata.bidirectional(c) for c in written if c.isalpha()]
        if letters and sum(d in ("R", "AL") for d in letters) > len(letters) / 2:
            return self.RIGHT_TO_LEFT
        return None
