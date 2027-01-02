# Spreadsheets: tables out of documents, then Excel files in

Status: **part one built 2027-01-02, not released. Part two not started.** Part one is tables out of PDFs and photos. Part
two is reading Excel and CSV uploads. Each part is released by itself.

**Goal:** when a parse finds a table, a Spreadsheet tab is there by itself, and Download on it gives an Excel file. A
document that is only text gets no tab.

**Tables stay Markdown.** The Markdown tab, the JSON and search keep today's rule: a table is Markdown, and HTML only when it
is too complex for Markdown. The spreadsheet is one more view of the same cells and replaces nothing.

## Where it stood before part one

Standard and Agentic already store every table's cells: row, column, merged cells and place on the page. Fast stores no
tables. No Excel file was written or read.

Measured on 236 saved Standard parses (3,918 pages, 1,883 tables):

| What | Result | What it means for the plan |
|---|---|---|
| Files without any table | 64 (27%) | No tab for these |
| Tables of one column | 43 | Left out: they are boxed texts and lists of contents |
| Sheets per file | median 2, nine in ten files 24 or fewer, most 247 | The list of sheets must scroll |
| Cells that are a number | 37,583 | All of them, as a number with a format, print back exactly as in the document |
| Cells with digits that are no single number | "2025-26", "126, 2015", dates, codes | Stay text |
| Cells starting with `=`, `+` or `@` | 28 | Must be written as text, or Excel would run them as formulas |
| Writing the 247-table file | 0.2 s | No job or queue needed: made when asked for |

Saved Agentic parses have cells on 510 of 519 tables, so the same code serves both modes.

## Which features get it

| Feature | Part one: Excel out | Part two: Excel in |
|---|---|---|
| **Parse** | Spreadsheet tab and Download | Yes |
| **Extract** | Excel download only. Its lists, such as invoice items, already show as tables on screen | Yes |
| **Notebooks** | No: a notebook answers questions | Later, see phase 6 |
| **Split** | No: it finds where documents begin, and has CSV | No: it reads pictures of pages |

## `has_table`

Yes, and it needs no setting. The parse result answers it: true when at least one table has two columns or more.

- **Worked out from the stored tables when the result is read.** It can't disagree with them, and results that exist today
  get it without a new parse.
- **In the JSON** as `job.has_table`: null until there is a result, always false in Fast mode.
- **In History** the row needs it without opening the result, so the parse also saves the number of tables with the job's
  statistics.

It is known only after the parse. Before that, no one can tell whether a PDF holds a table.

**A limit:** it repeats what the parse calls a table. A long report's list of contents is often read as one, so a
document that is nearly all text can still get the tab.

## Decisions to approve

| # | Question | Recommended |
|---|---|---|
| S1 | When does the tab show? | By itself when `has_table` is true. No switch. Hidden otherwise |
| S2 | What is in it? | Tables only. Text stays in the Markdown tab |
| S3 | One sheet per table or per page? | Per table, named after its page and heading: `p12 Cash flow statement` |
| S4 | A table that runs over several pages | One sheet, only when the next page opens with the same header row |
| S5 | Charts | Not included: numbers read from charts are on hold |
| S6 | Can cells be edited? | No, it is a view |
| S7 | Excel uploads: which files? | `.xlsx`, `.xlsm` (macros never run) and `.csv`. Old `.xls` is refused with a clear message |
| S8 | Hidden sheets, rows and columns | Skipped, and the page says how many. A switch includes them |
| S9 | Several tables on one sheet | Kept as one sheet. A switch splits them at empty rows and columns |
| S10 | Formulas | The results saved in the file. Calculating them again needs an extra tool: later, see phase 8 |
| S11 | Size limit for Excel uploads | 50,000 filled cells, about 11 MB of result |

# Part one: tables out

## Phase 1: tables to sheets

New folder `backend/lexer_studio/sheets/`, as classes:

- **`SheetBook`** (`book.py`) turns a parse result into sheets: names, rows, and for each row its block and page.
- **`NumberReader`** (`values.py`) decides number or text. A cell becomes a number only if its Excel format prints exactly
  what the document shows. Codes with a leading zero, more than 15 digits, dates and ranges stay text. `1.234` can be one and
  a bit or over a thousand, so the document's other numbers decide which mark it puts before decimals.
- **`SheetNames`** (`names.py`) gives names Excel accepts: 31 characters, none twice.
- **`ExcelFile`** (`excel.py`) writes the workbook with openpyxl (MIT, already installed by Docling; it becomes a direct
  dependency). Merged cells and header rows are kept. Text that looks like a formula is written as text.
- **`ExtractionBook`** (`extraction.py`) does the same for Extract's values.
- **`Looks`** (`looks.py`) and **`PlainText`** (`plain.py`) came after the test on hard tables below. The first decides which
  side a column stands on and how far a label is set in, the second writes math in plain characters with pylatexenc (MIT,
  already installed by Docling). The tab and the Excel file both draw what these decide.

**Joining over pages.** The last block of one page and the first of the next are both tables, with the same number of
columns and the same header row, and the first does not end in a total. On the saved parses, 47 different pairs had the same
header: 46 are one table, read by eye, and the one that is not ends in a total. The rule was written on these files, so new
ones may do worse. Extract has its own, looser joining (`extract/tables.py`). It is right for finding list items but made 77
joins without a repeated header here, some of them a balance sheet with an income statement, so it is not used. A
continued table without its header stays a sheet of its own: one sheet too many, never a wrong one.

**Routes:** `GET /v1/parse_results/{id}/spreadsheet` gives the sheets as JSON for the tab, and
`GET /v1/parse_results/{id}/spreadsheet.xlsx` the file. `job.has_table` goes in `result.py`.

None of this is in the files that make up the parse version, so stored results stay valid and no Modal app is deployed.

**Check:** tests with made-up documents for each rule above. On the saved parses: `has_table` true for 171 files and false
for 65, every number prints back the same, the 46 pairs joined and the one left apart. The file opens in a real spreadsheet
app.

## Phase 2: the Spreadsheet tab

- Results shows Blocks, Markdown, **Spreadsheet** and `{ }`. The tab appears with the result, also on results made before
  the release.
- Sheets are chosen in a row that scrolls under the grid. The grid has A, B, C and 1, 2, 3 like a spreadsheet and shows all
  rows (the largest table in the saved parses has 415 cells), so part two can build on it.
- A click on a row shows its place on the page. A click on a table on the page opens its sheet.
- **Download** keeps following the open tab: on Spreadsheet it gives the `.xlsx`. History's Download list gets Excel for
  rows with a table.

**Check:** in Studio by eye: a PDF with tables, a photo of a receipt, a text-only contract (no tab), a Fast result (no tab),
a table over three pages, a file with more than 100 sheets.

## Phase 3: Extract's lists, and release

An Excel button beside Extract's fields, and Excel in History's Download list: one sheet with the fields, one per list,
using phase 1's classes. Then the full tests, the pull request, the deploy, and one PDF and one contract parsed on the live
site.

## As built

Checked on 332 saved parses, 236 Standard and 96 Agentic:

| Check | Result |
|---|---|
| Parses with a table | 171 of 236 Standard, 95 of 96 Agentic |
| Cells that became numbers | 48,827; every one prints back as in the document |
| Cells missing from the Excel files | 0 |
| Cells Excel would run as a formula | 0 |
| Tables joined over pages | 95 places, 56 of them different; all right, read by eye |
| Slowest file (247 sheets) | 0.7 s |

Different from the plan above as first written:

- **A table of one row counts.** It sometimes holds data, such as an invoice with a single line. Only tables of one column are
  left out.
- **Only rows marked as headers are dropped when pages are joined.** A test showed that a first line of data that is the same
  on both pages would have been lost.
- **The grid is new** (`web/components/SpreadsheetView.tsx`) rather than `TableGrid` in pages of 50 rows.

**Tables with tables inside.** 155 of the 1,839 Standard tables have a second header or a title row in the middle. Each stays
one sheet, laid out as the parse read it, and no cell is lost. What the parse read is the limit:

- **Clean ones are right.** Compared with the page: a repair estimate with its totals, and a ferry booking with four small
  tables inside.
- **Two tables under each other can come out as one sheet**, when the parse reads them as one table.
- **Dense forms and poor scans are wrong in Standard.** On a travel claim of five grids, amounts stand under the wrong
  headings. Three scanned forms came out as noise.
- **Agentic does better where there is a parse to compare.** Of five hard pages read in both modes, it kept two tables apart
  that Standard had mixed into nonsense, all 16 rows right. On one invoice it put amounts in one cell with their labels. The
  worst forms above have no Agentic parse yet.

## Hard tables from the internet

Tested 2027-01-02 on public tables, pages compared with their sheets by eye. The rules for the looks were written while reading
these pages, so new documents may still show faults that these don't:

- 188 pages in Standard: the whole table part of
  [olmOCR-bench](https://huggingface.co/datasets/allenai/olmOCR-bench) (ODC-BY). About 40 were looked at.
- 100 scanned tables in Agentic, from replies saved in an earlier trial. About 35 were looked at.

What was shown badly, and is fixed in both the tab and the Excel file:

| Before | Now |
|---|---|
| Math as its source, `$\Delta$8-THC`, `H^{1}` | As on the page: Δ8-THC, H¹. An unknown command stays as it was read |
| Columns of figures with a unit, a star or a decimal comma stood on the left, between others on the right | The whole column and its heading on the right. Codes such as `rs1052501` stay left |
| Sub-items on a level with their group | Set in as on the page, when the labels share clear left edges |
| Headings hard to tell from values | Shaded and bold, and centred over the columns they cover |
| Sheets named `Table (2)` | Named after the table's caption when one stands beside it |
| Long texts made a sheet several screens wide | Long texts wrap, so that most sheets fit one screen |
| Merged cells cut long texts, and the Mac's preview moved the cells beside them | Rows are high enough and cells stay in place |
| In 41 of 2,449 sheets a merged cell lay over others, which moved a row in the tab | It ends before the next cell |

**What is left is in the parse, not the sheet.** The data set has 1,020 questions, such as "what stands right of this
value?". The Excel files answer 833 right (82%). Asked of the parse's own cells, the same 187 fail, so the sheets lose nothing.

- **12 of the 188 pages got no sheet**, because Standard saw no table there: it took nine for a picture, two for plain text
  and one for a table of one column.
- Standard glues or shifts rows on some dense tables: two rows in one, a footnote inside the table, two columns as one. A
  calendar and two academic tables looked at are wrong in this way.
- Agentic made fewer such faults on the scans looked at, but those are other pages, so the two can't be compared by this.

# Part two: Excel files in

## Phase 4: read the file

`WorkbookReader` (`sheets/reader.py`) turns a workbook into the same parse result a PDF gives, so Markdown, JSON, Extract and
part one work on it unchanged. One sheet is one page. A page's size is its columns and rows, so each cell's place on the page
is its cell address. The sheet's name is the page's first heading.

It reads with openpyxl directly rather than through Docling's Excel reader. On a made-up workbook Docling's reader gave
`1200.5` for `$1,200.50`, `0.25` for `25%` and `2026-03-01 00:00:00` for a date, and put the title line into the table.
openpyxl gives the value with its format. CSV goes through Python's own reader.

- **No model is used.** Standard and Agentic give the same result for a spreadsheet, in seconds and without the GPU.
- **A formula without a saved result** (a file made by a program and never opened in Excel) shows an empty cell, and the page
  says how many there are.
- **Safety:** the unpacked size and the number of cells are checked before the file is read, links to other files are never
  followed, and a password-protected file gets the same message as a protected PDF. A CSV has no signature in its first
  bytes, so it is known by its file name and must be readable as text.

**Check:** a made-up workbook for each case above, every address and shown value right. 100,000 cells took openpyxl 0.7 s,
so the limit in S11 is for the browser, not the reader.

## Phase 5: upload and settings

- Parse and Extract accept the files in Standard and Agentic. In Fast the upload is refused: "Fast mode can't read
  spreadsheets. Choose Standard or Agentic."
- Configuration gets two switches, **Detect subtables** and **Include hidden sheets**, both off. They can be switched on only
  when a spreadsheet is loaded and the mode is not Fast.
- The result page has no page pictures for a spreadsheet: the left side shows the grid itself with A, B, C and 1, 2, 3, and
  draws only the rows in view.

The switches are saved with the parse settings in `schema.py`, and a spreadsheet's parse version covers the reader's code.
Both change the parse version of every mode once: an identical file is parsed again instead of copied, and the deploy
updates the Modal parse app by itself.

## Phase 6: the features around it

- **Extract** shows where a value came from as a cell address, `Sales!C5`, and skips its step that looks at page pictures.
- **Split** says it reads PDFs only.
- **Notebooks** take spreadsheets only after measuring how many search entries a large sheet makes, since each one costs GPU
  time.
- A sheet counts as one page in the Home page's numbers.

## Phase 7: release

Full tests, the pull request and the deploy, then a made-up workbook through Parse and Extract on the live site.

## Phase 8, only if wanted: calculate formulas

"Compute formula values" needs a calculation engine. One candidate has a fitting licence but is neither downloaded nor
tested. This phase starts with your approval of that download.

## Order and cost

Phases run in this order. Part one is released before part two starts. No phase needs a paid run:
the checks use saved parses and made-up files.

**Not in this plan:** turning plain text into a spreadsheet, editing cells, `.xls`, `.ods`, Numbers and Google Sheets files,
camera photo correction.
