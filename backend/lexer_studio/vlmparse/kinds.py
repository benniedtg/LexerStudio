"""What a region the model calls plain text is. The models' categories have no list item, checkbox or key-value, which
Standard mode's layout model has, so the text itself tells: how it starts and what it holds."""

import re
from dataclasses import replace

from lexer_studio.fastmode.piece import Line
from lexer_studio.parse.adapter import _has_box, _labelled_value
from lexer_studio.schema import BlockType
from lexer_studio.vlmparse.regions import Region
from lexer_studio.vlmparse.words import Word


class TextKind:
    """The block type of a region of the category "text"."""

    # A name with a number is a section's, a note's or a figure's, not a value's: "Note 2A: Taxation revenue".
    NUMBERED_NAME = re.compile(
        r"\b(?i:note|part|chapter|division|section|schedule|appendix|annex|article|step|table|figure|chart|box)"
        r"\s+(?:\d|[A-Z](?:$|[\d.-]))[\w.-]*$"
    )

    @classmethod
    def of(cls, text: str, bulleted: bool) -> BlockType:
        if _has_box(text):
            return "Checkbox"
        if bulleted or ListText.NUMBER.match(text):
            return "List Item"
        return "Key Value" if cls._is_key_value(text) else "Text"

    @classmethod
    def _is_key_value(cls, text: str) -> bool:
        """Every line a label and its value. A formula after a colon is not one."""
        if ":" not in text or "\\" in text:
            return False
        return all(_labelled_value(line) and not cls._is_prose(line) for line in text.splitlines())

    @classmethod
    def _is_prose(cls, line: str) -> bool:
        """A title, or a sentence: "Note: see section 46 for the report.", but not "Company: Acme Inc."."""
        label, _, value = line.partition(":")
        if "," in label or cls.NUMBERED_NAME.search(label.strip()):
            return True
        return line[-1] in ".,;:?!" and re.search(r"\b[a-z]{2,}\b", value or line) is not None


class ListText:
    """The list markers in a region's text."""

    # The last five symbols are the private characters Word's own bullets have in a PDF's text layer (Symbol and
    # Wingdings); its second-level bullet is the letter "o". A dash before a number alone is no bullet: "- 12 -".
    BULLET = re.compile(r"[•●○▪■◦‣\uf0b7\uf0a7\uf0d8\uf0fc\uf076]\s*(?=.*[^\W_])|[∙·➢✓❖*–—o-]\s+(?=.*[^\W\d_])")
    NUMBER = re.compile(rf"{Line.NUMBER.pattern}|\(\d{{1,3}}[A-Z]{{1,2}}\)\s")  # and an Act's inserted "(4A)"

    @classmethod
    def unmarked(cls, text: str) -> tuple[bool, str]:
        """(whether the text starts with a bullet, the text without it). Markdown writes its own bullet; a number or
        letter stays, as it is what the text is cited by."""
        found = cls.BULLET.match(text)
        return (True, text[found.end():]) if found else (False, text)

    @classmethod
    def split(cls, region: Region, words: list[Word]) -> list[Region]:
        """A region holding several list items as one region each, the lines before the first item apart. `words`: the
        page's words inside the region, which say where each item is; without them the region stays whole."""
        parts: list[list[str]] = []
        items = 0
        for line in (line for line in region.text.splitlines() if line.strip()):
            marked = bool(cls.BULLET.match(line.strip()) or cls.NUMBER.match(line.strip()))
            items += marked
            if marked or not parts:
                parts.append([line])
            else:
                parts[-1].append(line)
        if items < 2 or not words:
            return [region]
        printed: dict[tuple[int, int], list[Word]] = {}
        for word in words:
            printed.setdefault((word.group, word.line), []).append(word)
        # Each printed line belongs to the item whose share of the characters its middle falls in.
        lengths = [cls._length(" ".join(part)) for part in parts]
        scale = sum(lengths) / max(sum(cls._length(w.text) for w in words), 1)
        rows: list[list[Word]] = [[] for _ in parts]
        read = 0.0
        for _, line in sorted(printed.items()):
            length = scale * sum(cls._length(w.text) for w in line)
            middle, read = read + length / 2, read + length
            rows[next((k for k in range(len(parts)) if middle <= sum(lengths[:k + 1])), -1)] += line
        if not all(rows):
            return [region]
        return [replace(region, text="\n".join(part), box=cls._around(row)) for part, row in zip(parts, rows)]

    @staticmethod
    def _length(text: str) -> int:
        return sum(c.isalnum() for c in text)

    @staticmethod
    def _around(words: list[Word]) -> tuple[float, float, float, float]:
        left, top = min(w.box[0] for w in words), min(w.box[1] for w in words)
        return left, top, max(w.box[2] for w in words) - left, max(w.box[3] for w in words) - top
