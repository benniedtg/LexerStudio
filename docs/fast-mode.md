# Fast mode: reading a PDF by rules alone

Parse mode `fast`, built 2026-12-29 in `backend/lexer_studio/fastmode/`. The other modes are `standard` (Docling, the
default) and `agentic` (`docs/m4-plan.md`, where it is called vision).

**Why:** a mode for plain text documents at high volume, at the lowest cost for each page. It gives the text and the page
laid out as printed (spatial text). No AI model runs, so it needs no GPU, and it cannot read what is only a picture.

## What it gives

- **Blocks**, in reading order, in the same `ParseResponse` as a parse: titles, headings with levels, paragraphs, list
  items, headers and footers, each with its box on the page. Chunking and search take it as it is.
- **Spatial text**, one text for each page: fixed-width, columns lined up, rows of a table on one line. It is
  `pages[].text` in the parse and `markdown.pages[].text` in the job's result. The other modes leave it out; everything
  else in the JSON and the Markdown has the same shape in every mode.
- `normalized.pdf` and `pages/<n>.webp`, like a parse.

A table is **not** a `Table` block: its rows are lines of a `Text` block, spaced so that the columns line up. Figures and
formulas give only the characters they print. Studio shows such rows in a fixed-width face; the downloaded Markdown
has them as plain lines, which another viewer may run together.

## How it reads a page

| Step | File | Rule |
|---|---|---|
| Characters to pieces | `reader.py` | pdfium gives each character and its box. A gap wider than 0.9 of the text's height ends a piece. Filled-in form fields are read too; text drawn twice is kept once; a slanted watermark stays apart |
| Which way is up | `reader.py` | the direction of most characters in long lines |
| Headers and footers | `margins.py` | near the top or bottom edge, set off from the text, and either a page number or the same words on at least three pages. A line that stands there once stays in the text |
| Columns | `layout.py` | an empty gutter with running text on both sides. A table's columns are not cut: their cells do not fill the width |
| Side-by-side boxes | `layout.py` | two boxes whose lines do not pair up into rows are read one after the other |
| Lines and rows | `piece.py` | pieces that overlap by height; two or more on a line make a table row |
| Paragraphs, headings, lists | `blocks.py` | line spacing, text size, bold, numbering, bullets, and the PDF's bookmarks. A numbered line ("5. Annual Quota.") is a heading when a section before or after it has a title in the same style, with text between them; otherwise it is a list item. A line that starts with a bullet is a list item in bold too. Word's own bullets come out of a PDF as private characters (`U+F0B7` and four more) or, on the second level, as the letter "o" set apart from its text. A clause in capitals that runs over its line is a paragraph. A single line with gaps under two line heights is justified text, not a table row |
| Spatial text | `grid.py` | position divided by the usual character width; pieces that share a left or right edge share a text column |

`parser.py` runs the steps. The shared-edge grid and the table guard on columns are ideas from
[LiteParse](https://github.com/run-llama/liteparse) (Apache-2.0) and its
[article on grid projection](https://www.llamaindex.ai/blog/how-liteparse-turns-pdfs-into-text-a-deep-dive-into-the-grid-projection-algorithm).
The code is our own; none of theirs is copied.

## Pages it cannot read

| Page | What happens |
|---|---|
| Scan or picture | the page gets the error `no_text` |
| Fonts that do not say which letters they show | the same, with its own message |
| Right-to-left script | the same, with its own message |

If some pages can be read, the result is `partial`. If none can, or the upload is a picture, the job fails with `no_text`,
and Studio offers to parse it in Standard mode.

## Results

Measured 2026-12-30 on a Mac, one process, against saved Docling results of the same PDFs. **Docling's reading is not the
truth**, so a difference can be either one's mistake.

| | 20 PDFs the rules were tuned on (766 pages) | PDFs not used to tune the columns and grid (322 pages) |
|---|---|---|
| Time for each page, reading only | 10.1 ms | 6.1 ms |
| Words that Docling has too | 99.4% | 99.3% |
| Neighbouring words in the same order | 98.3% | 99.4% |
| Docling's headings found / ours that Docling has | 74% / 80% | 83% / 89% |
| Docling's headers and footers found / ours that Docling has | 66% / 83% | 87% / 83% |
| Table cells kept apart on their row's line | 82% | 91% |
| Pages reported as unreadable | 0 | 14, all scans |

- Docling's paragraphs of 25 words or more found whole in one block: 74% of 3,062, on the first set.
- With the page pictures the whole parse took 21 to 50 ms a page on three of the documents. Drawing the pictures is most
  of that.
- The second set is not fully unseen: defects found in its invoices, letters and provider lists were fixed, so its
  numbers are a little kind.
- A page with 12,000 separate labels (a drawing or a map) took 2.4 s.

Run it again (free, no model):

```bash
cd backend && uv run python tools/eval_fast_mode.py PDF_DIR RESULT_DIR
```

## Known limits

- **Headings without a sign of their own** are missed: same size as the text, not bold, not numbered, no bookmark. A heading that
  runs on into its paragraph is read as text.
- **Bold short lines that are not headings** (a name in a letter, an author) are taken as headings.
- **Page headers of Acts** that change with each section are found less than half the time.
- **Dense figures** can make a page's spatial text wide: 5 of 808 pages were over 1.6 times their usual width.
- **Text printed on top of other text** stays mixed on one line, as it is on the page.

## Try it

```bash
cd backend && uv run python -m lexer_studio.fastmode FILE.pdf
```

`--page N` prints one page, `--markdown` prints the blocks instead of the spatial text.

## How it runs

- In the main worker, on its CPU. It never calls the GPU parse service, and figure summaries do not run after it.
- Its parse version covers `fastmode/`, so a change there does not end the reuse of other modes' results, but a change to
  `lexer_studio/parse/` or `schema.py` ends it for all of them.

**The old name.** Until 2026-12-29 `fast` was Docling's name. The first start on the new release renames it to `standard`
once in what is stored: documents, jobs, notebooks and batches (`db.py`, `_FAST_TO_STANDARD`). Results are kept as they
are, and an old one that says `fast` is shown as Standard. A client that sends `"mode": "fast"` now gets this reader.
An older release does not know `standard`: to go back, restore the backup that the deploy makes, or set the four back
to `fast` by hand first.
