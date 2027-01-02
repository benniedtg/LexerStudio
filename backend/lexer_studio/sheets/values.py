"""Printed numbers as spreadsheet numbers."""

import re
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Number:
    value: int | float
    format: str  # an Excel number format that prints the value exactly as the document does


class NumberReader:
    """Reads the numbers among one document's table cells.

    A cell is a number only when a number format can print it back as it stands; everything else stays text: dates, ranges,
    codes with leading zeros, more digits than a spreadsheet keeps. "1.234" is one and a bit in one document and over a
    thousand in another, so the document's other numbers say which mark it puts before decimals.
    """

    MAX_DIGITS = 15  # a spreadsheet changes the digits after these to zeros
    _NUMBER = re.compile(
        r"(?P<before>[$€£¥]?\s?\(?[-−–]?[$€£¥]?)"
        r"(?P<whole>[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.(?P<decimals>[0-9]+))?"
        r"(?P<after>\s?%?\)?%?)"
    )
    # Decimals that can't be a group of thousands: any count but three, or after a lone zero.
    _DECIMALS = (
        r"\D{{0,4}}(?:(?:[0-9]{{1,3}}(?:{group}[0-9]{{3}})+|[0-9]+){mark}(?:[0-9]{{1,2}}|[0-9]{{4,}})|0{mark}[0-9]+)"
        r"\D{{0,3}}"
    )
    _POINT = re.compile(_DECIMALS.format(group=",", mark=r"\."))
    _COMMA = re.compile(_DECIMALS.format(group=r"\.", mark=","))
    _THOUSANDS = re.compile(r"[1-9][0-9]{0,2}\.[0-9]{3}")  # or three decimals

    def __init__(self, texts: Iterable[str]):
        points = commas = 0
        for text in texts:
            points += self._POINT.fullmatch(text.strip()) is not None
            commas += self._COMMA.fullmatch(text.strip()) is not None
        self._decimal_comma = commas > points
        self._decimal_point = points > commas

    def read(self, text: str) -> Number | None:
        found = self._NUMBER.fullmatch(text.strip())
        if found is None:
            return None
        before, whole, decimals, after = found["before"], found["whole"], found["decimals"], found["after"]
        printed = whole if decimals is None else f"{whole}.{decimals}"
        digits = whole.replace(",", "") + (decimals or "")
        if (
            (before.count("(") != after.count(")"))
            or (len(whole) > 1 and whole[0] == "0")
            or len(digits) > self.MAX_DIGITS
            or sum(c in "$€£¥" for c in before) > 1
            or after.count("%") > 1
            or (self._decimal_comma and not printed.isdigit())
            or (not self._decimal_point and self._THOUSANDS.fullmatch(printed))
        ):
            return None
        size = float(f"{whole.replace(',', '')}.{decimals}") if decimals else int(whole.replace(",", ""))
        if "%" in after:
            size = round(size / 100, len(decimals or "") + 2)
        shape = ("#,##0" if "," in whole else "0") + ("." + "0" * len(decimals) if decimals else "")
        shown = self._literal(before) + shape + self._literal(after)
        if size and re.search(r"[(−–-]", before):
            above_zero = shape + ("%" if "%" in after else "")
            return Number(-size, f"{above_zero};{shown}")
        return Number(size, shown)

    @staticmethod
    def _literal(text: str) -> str:
        """The characters around a number, quoted in the format, but for the percent sign, which has a meaning there."""
        return "".join("%" if part == "%" else f'"{part}"' for part in re.split(r"(%)", text) if part)
