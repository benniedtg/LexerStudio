"""The rules of splitting that both prompts about the whole file begin with (M6 plan, §3). The wording belongs to the
measured results (docs/m6-eval.md, "Reasoning with the engine's answers added"): a change to it needs a new
measurement."""

from collections.abc import Sequence

from lexer_studio.split.result import Category

RULES = """A stack of scanned paper was saved as one PDF. It holds several separate documents, one after another. \
Say where each document starts.

These belong to one document:
- All parts of one report, plan, booklet, test, policy, agreement, ordinance or court paper: its cover, contents, \
preface, chapters, sections, blank pages, tables, figures, signature pages, and the exhibits it calls its own. A new \
chapter or section title does not start a new document.
- A form with its back side, its continuation pages, and the instructions for filling in that form, before or after it.
- A letter or e-mail with its following pages.

These start a new document:
- Every form, letter, invoice, receipt, work order, drawing, poster, certificate, memo, resolution, ballot or \
statement of its own, even if it is the same kind as the one before, comes from the same office, concerns the same \
case, has the same header or footer, or the page numbers run on through the whole stack.
- An enclosure that makes sense on its own: a receipt, invoice, letter or report sent with a complaint; the \
resolution, ordinance, agreement or bid list that a memo introduces; a court's decision or another body's code \
attached to a filing or policy.
- The cover, introduction and contents of the whole stack are one document. The first real document after them is a \
new one.

The person who wants the file split named these kinds of document. They show how finely to split: where a kind names a \
whole report, booklet or plan, all its parts belong to it; where a kind names a single {single}
{kinds}"""


class SplitRules:
    """The rules with the user's kinds of document filled in. PageNotes and Outline build their prompts on it."""

    SINGLE = ""  # how the rule about kinds ends; each prompt was measured with its own ending

    def __init__(self, categories: Sequence[Category]):
        self.categories = categories

    def rules(self) -> str:
        return RULES.format(single=self.SINGLE, kinds="\n".join(f"- {c.line}" for c in self.categories))
