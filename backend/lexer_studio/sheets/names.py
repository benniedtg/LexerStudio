"""Names a spreadsheet program accepts."""

import re


class SheetNames:
    """Gives each sheet of one workbook a name of its own."""

    MAX = 31  # characters
    _REFUSED = re.compile(r"[\[\]:*?/\\\x00-\x1f]+")

    def __init__(self):
        # In lower case: two names that differ only in case are one to Excel, which keeps "History" for itself.
        self._taken = {"history"}

    def add(self, wanted: str) -> str:
        """`wanted` without the characters Excel refuses, cut to its length; with a number when it is taken."""
        name = " ".join(self._REFUSED.sub(" ", wanted).split()).strip("'")[:self.MAX].strip(" '") or "Sheet"
        unique, n = name, 1
        while unique.lower() in self._taken:
            n += 1
            unique = f"{name[:self.MAX - len(f' ({n})')].rstrip()} ({n})"
        self._taken.add(unique.lower())
        return unique
