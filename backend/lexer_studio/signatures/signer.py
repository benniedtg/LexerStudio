"""Who signed: the name printed under or beside a signature, or the model's reading of the strokes when none is."""

import re

from lexer_studio.vlmparse.regions import Region

BELOW = 0.06  # how far under a signature its printed name may start, as a fraction of the page's height
OVERLAP = 0.3  # of the narrower of the two, for a name to stand under a signature

_NAME_LABEL = re.compile(r"^\W*(?:print(?:ed)?\s+)?name\b(?:\s*\([^)]*\))?\s*[:_]*\s*", re.IGNORECASE)
# A date, or a label for one: what follows a signature on its line.
DATE = re.compile(r"\bdated?\b|\b\d{1,4}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{1,4}\b", re.IGNORECASE)
# The label a signature follows ("By:", "Signature of Witness"), or that is printed under it ("Signature").
CUE = re.compile(
    r"\bsignature(?:\s+of\s+(?:the\s+)?\w+)?\b\s*[:_]*|\b(?:signed(?:\s+by)?|by|per)\s*[:_]+|^\W*x\s*[:_]+", re.IGNORECASE
)
_PARTICLES = frozenset("al bin da de del der di dos du el la le van von y".split())
# Capitalised words that stand where a name could, and aren't one: a person's role, a form's labels.
_ROLES = frozenset("""
    a acting administrator agent an and approver assistant associate attorney authorised authorized board borrower
    buyer by cashier chair chairman chairperson chief client commissioner contract contractor corporate counsel
    customer date dated department deputy director division employee employer executive financial for form general governor
    guardian head her his if in individual investment its judge landlord legal lender lessee lessor manager managing
    mayor member minister name notary of officer on operating originator owner partner patient per portfolio president
    principal printed receiver representative reviewer secretary seller senior signature signed signer sincerely state
    tenant the title to treasurer trustee under vendor vice whose witness yours
""".split())
_COMPANY = re.compile(
    r"\b(?:ag|association|bank|bhd|co|committee|company|corp|corporation|foundation|fund|gmbh|group|holdings?|inc|"
    r"incorporated|limited|llc|llp|lp|ltd|partners|plc|pty|trust|university)\b", re.IGNORECASE,
)


def name_in(text: str, least: int = 2) -> str | None:
    """The person's name that `text` starts with ("(Ann Lee - Finance) Reviewer" -> "Ann Lee"), of at least `least`
    words; None for a role, a company, an address or anything else."""
    text = _NAME_LABEL.sub("", text)
    if _COMPANY.search(text):
        return None
    words: list[str] = []
    for token in text.lstrip(" (*[").split():
        bare = token.strip("*()[],;:")
        letters = re.sub(r"[-'’]|\.$", "", bare)
        if words and letters in _PARTICLES:
            words.append(bare)
            continue
        if not letters.isalpha() or not letters[0].isupper() or _ROLES & set(bare.lower().rstrip(".").split("-")):
            break
        words.append(bare)
        if token[-1] in "),;:":
            break
    whole = sum(len(w.rstrip(".")) > 1 for w in words)
    return " ".join(words) if least <= len(words) <= 5 and whole else None


def _parts(name: str) -> set[str]:
    return {w for w in re.findall(r"\w+", name.lower()) if len(w) > 2}


class SignerLookup:
    """Names printed on one page, by where they stand."""

    def __init__(self, regions: list[Region]):
        self.regions = [r for r in regions if r.text and r.table is None]

    def find(self, box: tuple[float, float, float, float], after: list[str], read: str | None) -> tuple[str | None, bool]:
        """(the signer, whether to rely on it). box: the signature's left, top, width and height; after: the lines under
        it in the same block; read: the name the model read in the strokes. A printed name is relied on unless the
        model read another one."""
        printed = self.under(box, after) or self._beside(box)
        if printed is None:
            return read, False
        return printed, read is None or bool(_parts(printed) & _parts(read))

    def under(self, box, after: list[str]) -> str | None:
        """The name printed right under the box, on the block's own next lines or in another block."""
        left, top, width, height = box
        below = sorted(
            (r for r in self.regions
             if top + height / 2 <= r.box[1] <= top + height + BELOW
             and min(left + width, r.box[0] + r.box[2]) - max(left, r.box[0]) >= OVERLAP * min(width, r.box[2])),
            key=lambda r: r.box[1],
        )
        for line in [*after, *(line for r in below for line in r.text.splitlines())]:
            if name := name_in(line):
                return name
            if CUE.search(line):  # the next signature's line: what follows is its signer
                return None
        return None

    def _beside(self, box) -> str | None:
        left, top, width, height = box
        middle = top + height / 2
        level = [
            r for r in self.regions
            if r.box[1] <= middle <= r.box[1] + r.box[3] and (r.box[0] >= left + width or r.box[0] + r.box[2] <= left)
        ]
        level.sort(key=lambda r: max(r.box[0] - left - width, left - r.box[0] - r.box[2]))
        return next((name for r in level if not CUE.search(r.text) and (name := name_in(r.text))), None)
