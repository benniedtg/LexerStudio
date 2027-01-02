"""A cell's text in plain characters: a spreadsheet typesets no math."""

import re
import unicodedata

from pylatexenc.latex2text import LatexNodes2Text, MacroTextSpec, get_default_latex_context_db


class PlainText:
    """Writes the math in a text with the characters the page shows: "\\(H^{1}\\)" is "H¹", "$\\Delta$8-THC" is "Δ8-THC".

    Standard puts math between \\( and \\), the model of Agentic between dollar signs, which a table of prices has too: what
    stands between two of those is math only with a mark or a command of LaTeX in it, and only when every command is known.
    """

    _MATH = re.compile(r"(?P<space> ?)(?:\\\((?P<sure>.+?)\\\)|\$(?P<perhaps>[^$\n]{1,300})\$)")
    _LATEX = re.compile(r"\\|\^|_")
    _PRICE = re.compile(r"\s*[0-9][0-9,.]*\s+[A-Za-z]{2,}")  # "$14,600 married, $29,200 joint"
    _BREAK = re.compile(r"(?<![\"'`])\\n")  # the model at times writes a line break as these two characters
    _SIZE = re.compile(r"\\(?:left|right|[bB]igg?[lr]?)(?![A-Za-z])\.?")  # how large a bracket is drawn
    _SPACED = re.compile(r"(\\[A-Za-z]+)\s+(?![\s{\\])")
    _LETTERS = re.compile("[\U0001D400-\U0001D7FF]")  # math's own bold and script letters, which few fonts have
    _DOUBLE = re.compile(r"\{\{([^{}]*)\}\}")
    _SCRIPT = re.compile(r"\s*(?P<mark>[\^_])\s*(?:\{(?P<group>[^{}]*)\}|(?P<one>\\[A-Za-z]+|[^\\{}\s]))")
    _FOOTNOTE = re.compile(r"(?:[*#\s,]|\\(?:#|\*|ast|star|dagger|ddagger|S|P)(?![A-Za-z]))+")
    _HIGH = str.maketrans("0123456789+-−=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿ")
    _LOW = str.maketrans("0123456789+-−=()", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎")

    def __init__(self):
        known = get_default_latex_context_db()
        known.add_context_category("sheets", prepend=True, macros=[
            MacroTextSpec("frac", simplify_repl=self._fraction),
            MacroTextSpec("triangle", "△"), MacroTextSpec("checkmark", "✓"), MacroTextSpec("boldsymbol", ""),
            MacroTextSpec("circ", "°"), MacroTextSpec("deg", "deg"), MacroTextSpec("bf", ""), MacroTextSpec("rm", ""), MacroTextSpec("it", ""),
        ])
        known.set_unknown_macro_spec(MacroTextSpec("", simplify_repl=self._unknown))
        self._latex = LatexNodes2Text(latex_context=known, math_mode="text", strict_latex_spaces=False)

    def read(self, text: str) -> str:
        if "\\" not in text and "$" not in text:
            return text
        return self._BREAK.sub("\n", self._MATH.sub(self._math, text))

    def _math(self, found: re.Match) -> str:
        sure, perhaps = found["sure"], found["perhaps"]
        if sure is None and (not self._LATEX.search(perhaps) or self._PRICE.match(perhaps)):
            return found[0]
        latex = self._SIZE.sub("", sure if sure is not None else perhaps)
        while self._DOUBLE.search(latex):
            latex = self._DOUBLE.sub(r"{\1}", latex)
        try:
            plain = self._latex.latex_to_text(self._SPACED.sub(r"\1{} ", self._SCRIPT.sub(self._script, latex))).strip()
        except LookupError:  # a command it does not know: the text as the parse has it
            return found[0] if sure is None else found["space"] + sure.strip()
        space = "" if latex.lstrip().startswith("^") and not plain[:1].isalnum() else found["space"]  # "EBITDA $^{*}$"
        return space + self._LETTERS.sub(lambda letter: unicodedata.normalize("NFKC", letter[0]), plain)

    def _script(self, found: re.Match) -> str:
        raised, inner = found["mark"] == "^", (found["group"] if found["group"] is not None else found["one"]).strip()
        if raised and (inner.startswith(r"\circ") or self._FOOTNOTE.fullmatch(inner)):
            return inner
        if raised and inner.startswith(r"\pm"):
            return f" {inner}"  # a tolerance printed small beside its value
        small = inner.translate(self._HIGH if raised else self._LOW)
        if inner and not set(small) & set(inner):
            return small
        # Nothing before it: a note's mark ("$^{a}$").
        return inner if raised and found.start() == 0 else f"{found['mark']}{{{inner}}}"

    @staticmethod
    def _fraction(node, l2tobj) -> str:
        above, below = (l2tobj.nodelist_to_text([part]).strip() for part in node.nodeargd.argnlist)
        return "/".join(f"({part})" if re.search(r"[\s+−=-]", part) else part for part in (above, below))

    @staticmethod
    def _unknown(node, l2tobj) -> str:
        raise LookupError(node.macroname)
