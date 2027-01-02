# Agentic mode: evaluation

Measured 2027-01-01 and 2027-01-02 for [`docs/agentic-plan.md`](agentic-plan.md). Numbers only: no document text, and no
signer's name.

**How.** Most scores replay OvisOCR3's saved replies through the code of this branch, so they cost nothing and compare
the same model answers before and after: 393 pages read for an earlier comparison (100 scanned and 30 clean tables, 129
pages of papers and laws, photos, forms and charts), and the signed pages below. Standard's numbers are its saved parses
of the same documents.

## Agentic against Standard

| Measure | Standard | Agentic before | Agentic now |
|---|---:|---:|---:|
| Scanned tables (TEDS, the 50 both read) | 0.659 | 0.737 | **0.836** |
| All 100 scanned tables | not run | 0.754 | **0.827** |
| Tables in clean PDFs (TEDS, 30) | 0.995 | 1.000 | **1.000** |
| Bookmarked headings found (374) | 347 | 345 | **363** |
| Headings that are not a bookmark | 304 | 225 | **235** |
| Words broken at a line end (129 digital pages) | 11 | 197 | **12**, see below |
| Running headers and footers typed as such | 0.815 | 0.951 | **0.951** |
| Running text typed as a heading | 54 | 27 | **30** |
| Invoice items found (Tier B dev) | 0.92 | 0.81 | **0.97**, replayed |
| Values read from scans (26) | 0.846 | 0.962 | not run again |
| Signatures shown as signatures | 0 | 0 | see the next section |

- **Headings.** 363 uses the PDF's bookmarks, which are also how headings are scored, so that part is circular. With
  the font rules alone, and the bookmarks hidden, it is 347: level with Standard, with fewer headings that are no
  bookmark.
- **Broken words.** The 12 left are words printed with a hyphen ("pre-trained"); none is broken by a line end.
- **Invoice items.** The gain is one invoice whose items are printed as five tables without headers. The rule was
  replayed on the saved runs of both modes: it added that invoice's 6 missing items and nothing on the other 150
  documents.
- **Values read from scans.** This needs the extraction model's GPU. The changes since can only add structure (a table
  that was one paragraph is a table now), so the run was not repeated.

## Signatures

A page counts as found when a `Signature` block stands where the signature is. The rules were set on the first two rows.
The other two were scored once with the rules frozen, and only then used to improve them.

| Pages | Signatures | Found, first score | Found now | False |
|---|---:|---:|---:|---:|
| 7 signed originals, a scanned copy of each, and repeated readings (39 readings) | 55 | | 55 | 0 |
| Forms used to set the limits (22 scanned pages) | 16 | | 15 | 0 |
| Forms kept aside (17 scanned pages) | 8 | **5** | 7 | 0 |
| Pages never seen, 2027-01-02 (29 pages) | 18 | **14** | 16 | 0 |

**The plan asked for 90% on pages kept aside. The first scores are 5 of 8 and 14 of 18, 73% together: the target was
not met.** With the causes fixed it is 23 of 26 (88%), but those pages have now been used. Real use will land between the
two.

| | |
|---|---|
| False signatures on 393 other pages | 2: a printed line with its top cut off, a handwritten note on a receipt |
| The same pages with the signature erased, blank line left | 0 of 74 called signed |
| Typed `/s/ Name` | stays text, digital and scanned |
| Names taken from the printed line | all right on the 7 originals and on the pages never seen |
| Time | 0.28 s a page on average on a Mac's CPU; nothing on 41 of 59 ordinary pages; 3.6 s on the slowest |

**What it misses:**

- **Signatures inside a table.** When the model writes a whole form as one table, the strokes stay the text of a cell.
  Both forms still missed are of this kind.
- **Pages the model does not finish.** On one travel voucher it repeated empty rows until it ran out of room. Such a
  page is read by Standard, which has no signatures. It also happened on 3 of the 393 pages.
- **Typed signatures in a script font.** They are in the PDF's own text, so they stay text.
- **A block with two signatures** shows one.
- **A name read only from the strokes** is a guess, and its block is marked low confidence.

The app says that a page is signed and whose name is printed there. It does not check that a signature is genuine.

## List items, checkboxes and key-values

Added 2027-01-02. OvisOCR3 has 24 categories and none of these three, so Agentic mode gave them as Text. The type now
comes from the text of a region the model calls "text" (`lexer_studio/vlmparse/kinds.py`): a bullet, number or letter
at its start, a checkbox in it, or a label and its value on every line. An entry of a bibliography is a list item, as in
Standard mode. A region of several items becomes a block for each. The bullet itself is left out, as Markdown writes its
own, and the private characters of Word's bullets are known.

| Printed bullets typed List Item (423, 26 documents) | |
|---|---:|
| Standard | 406 |
| Agentic before | 0 |
| Agentic now | 389 |

- A bullet here is a symbol in the PDF's text layer, so 8 of the 423 are symbols inside a sentence and no list item.
- **How.** These documents' raw replies were not kept: the rule was applied to the text of their saved parses. The
  counts below are a full replay of saved replies.
- **Still missed:** 20 bullets in the framed boxes of one Act, which the model writes as a table of one column.
  Elsewhere such tables are receipts and address boxes, so they stay tables.
- **Wrong:** a footnote that starts with "*" and that the model calls text is a list item.

| Blocks on the 393 replayed pages | Before | Now |
|---|---:|---:|
| Text | 2,658 | 1,947 |
| List Item | 0 | 490 |
| Checkbox | 0 | 116 |
| Key Value | 0 | 105 |

All other types, the number of blocks and every letter and digit are unchanged. No resume or cover letter is in any set.

## Known gaps against Standard

- **Author lists in papers:** 52% of the values found against 66%.
- **One generated invoice** loses its quantity and price columns.
- **Chart numbers:** on hold.

## Checks

- Backend tests: 3,258 pass, run in two halves; the tests of the files changed after that were run again.
- Studio: type check, lint and production build pass.
- By eye in Studio, with the model's saved replies: the court filing's page 17 shows its four signatures with the printed
  names, and a scanned statement and a scanned form show theirs. The live model has not read them through this code yet.

## Cost

$0.16 for the two runs of the dev app since the plan was approved, of the $1.50 it allowed. Each run stopped its server
from the script.
