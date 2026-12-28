# M6 plan: Split

Status: approved 2026-12-23. The user chose D1, D4 and D6-D13 and confirmed D2, D3 and D5 the same day. Phase 0 is
done: SPEC.md rev 4.3 holds the contract. The engine, the job, the API and the Studio page are built (2026-12-27). Split
is not live: that waits for a check on fresh bundles and the user's yes (§5).

A PDF often holds several documents: a run of invoices, then a contract, then certificates. Split finds where each one
starts and ends and which of the user's categories it belongs to.

1. The user uploads one PDF.
2. They write categories, each a name and a description in plain words.
3. They start the split and wait for the job.
4. They see each category with its pages, every page marked high or low confidence against a cutoff they set.

SPEC.md used to call Split "M5" and the review queue "M6". Notebooks were built in between, so from rev 4.3 notebooks
are M5, Split M6 and review M7.

## 0. What others do

Read on 2026-12-23 (sources at the end). "The reference vendor" is the one the other plans call that.

| | LlamaParse Split | The reference vendor | Extend | LandingAI | Nutrient |
|---|---|---|---|---|---|
| Result | One entry per document found | One entry per category, with all its pages | One entry per document | One entry per document | Page ranges only, no category |
| Three invoices in a row | 3 segments (1 with `segment_boundary: category`) | 1, unless a `partition_key` such as "account number" is set | 3; `identifierKey` helps | 3 when an identifier is set | 3 |
| Confidence | `high`, `medium`, `low` | `high`, `low` | `high`, `medium`, `low`, optional | None | 0-1, of the boundary only |
| Cutoff | None | None | None | None | `boundaryThreshold`, 0.8 by default; it moves the cuts |
| Unmatched pages | `include`, `forbid` or `omit` | Not returned | Go to a required `other` type | `uncategorized` | Not applicable |
| A page in two segments | Not mentioned | At a boundary, by default | Optional | Not mentioned | No |
| Slower, more careful mode | A better parse tier | "Deep" mode: an agent checks its own work | Two model tiers | None listed | None listed |

What we take:
- one segment per document, and `uncategorized` as the name for the rest (LlamaParse, LandingAI);
- the user's categories and settings echoed in the response, so a result explains itself;
- a list of pages that could not be read (LandingAI's `failed_pages`).

**Their JSON.** LlamaParse returns a flat list in page order, `{category, pages, confidence_category}`, inside a job
object that also echoes every setting. The reference vendor returns one entry per category, `{name, pages, conf,
partitions}`. A category it did not find stays in the list with no pages. It also sends `section_mapping`, a legacy
field that repeats the same names and pages. Neither documents a CSV for split results.

Where Lexer Studio goes further: a numeric score for the whole segment, checked against real documents, so that a cutoff of
80 or 90% means something. None of the five has one.

### What research says about accuracy

- **Small untuned models are weak at this.** Qwen3.5-2B as released got 0.28-0.45 document F1 on three test sets. The
  same model fine-tuned got 0.75-0.93 (arXiv 2611.22382). Lexer Studio runs Qwen3.5-4B, untuned. This is the main risk, so
  accuracy is measured before any API or page is built.
- **Show the model few pages at a time.** Asking about several page breaks in one call saves calls, but accuracy falls
  as the window grows. On form-heavy files one hosted model fell from 0.97 at 2 pages to 0.80 at 5 and 0.62 at 10
  (arXiv 2609.22620). The best window depends on the model and the files, so it has to be measured.
- **Page images do not reliably beat text** (same paper).

## 1. Decisions

| # | Decision | From |
|---|---|---|
| D1 | **One segment per document.** Three invoices in a row are three segments. | User |
| D2 | **Every page is in exactly one segment, and a segment's pages are consecutive.** Shuffled or interleaved pages are out of scope. | User |
| D3 | **Categories:** 1-20 per split; name 1-60 characters, description 1-500, both required; 8,000 characters in total, so that five pages still fit the model's 8,192 tokens. Names are unique ignoring case, and `uncategorized` is reserved. | User |
| D4 | **Unmatched pages** come back as `uncategorized` segments. `allow_uncategorized: false` puts every page in one of the user's categories instead. There is no "leave them out" mode: missing pages look like a bug. | User |
| D5 | **Every page has its own confidence, and so does every segment:** a score from 0 to 1 and a `high`/`low` label. A segment's score is its weakest page's (§3). | User |
| D6 | **The minimum confidence is a slider in Studio.** It marks pages and changes nothing in the result; the API always returns the score. Same as Extract. | User |
| D7 | **One file per split**, on its own Studio page. Not a batch process. | User |
| D8 | **Results only.** No PDF or ZIP download, no extraction from a segment, no saving a segment as a document. | User |
| D9 | **No identifiers** (invoice number, patient ID). | User |
| D10 | **Test on the user's files.** 19 real bundles, and 30 single files joined into 4 made-up ones, in two halves: 147 documents for tuning, 170 for checking (§6). They stay outside the repository. Claude drafts the labels from the page images and the user checks every one. | User; the halves are Claude's proposal |
| D11 | **Bar to ship:** at least 85% of segments right, and at least 95% right among those scoring 0.90 or more. Right means the category and the exact pages. On 2026-12-24 the user lowered the first figure to 75%, found that too low the same day, and went back to 85%. | User |
| D12 | **If the model misses the bar** after prompt tuning and page images, fine-tune Qwen3.5-4B (phase 3). Done, and it missed the bar on the checking half. Since 2026-12-25 Split uses the untrained Qwen3.5-27B with page pictures, on a server of its own, and since 2026-12-27 it reasons over the whole file (§3). | User |
| D13 | **Results download as JSON and as CSV** from Studio, with nothing said twice in a file (§2, "Downloaded files"). The CSV has one row per page. High and low follow the fixed cut, not the slider. No CSV from the API. | User |

SPEC's outline also had one PDF per group and a ZIP. D8 moves them to later.

## 2. API and response format

### Endpoints

| Method | Path | |
|---|---|---|
| POST | `/v1/split` | `{document_id, categories, allow_uncategorized?}` → `202 {split, job, reused}`; `split` is the short form the list returns |
| GET | `/v1/splits/{split_id}` | The split job response below. Poll it until `status` is final |
| GET | `/v1/documents/{document_id}/splits` | The document's splits, newest first, cursor pagination, without segments |
| POST | `/v1/splits/{split_id}/moves` | A page moved by hand (added 2026-12-28): `{page, with_page}` puts it in the document that holds `with_page`, `{page, category}` makes it a new document. Returns the split job response. `409 not_finished` before there are segments |
| DELETE | `/v1/splits/{split_id}/moves` | Every page back where the split had it. Returns the same |

```json
{
  "document_id": "doc_...",
  "categories": [
    {"name": "Hotel receipt", "description": "A bill or folio from a hotel, with nights stayed and room charges"},
    {"name": "Flight ticket", "description": "An airline e-ticket or itinerary with flight numbers"},
    {"name": "Car rental", "description": "A rental agreement or invoice for a car, with pick-up and return dates"}
  ],
  "allow_uncategorized": true
}
```

- The file is uploaded as today (`POST /v1/documents`), which starts its parse. A split asked for during the parse is
  accepted and waits for the final result, as Extract does. Split never parses again.
- An identical request (same parse result, categories, setting, model and splitter version) returns the split already
  queued, running or succeeded, with `200` and `reused: true`. A failed one is run again.
- Errors: `400 invalid_categories`, listing each problem by position; `404 not_found`; `409 already_running` when the
  document is queued in a batch process; `422 invalid_request` for a malformed body;
  `503 model_server_unavailable` when no model server is configured.

### The split job response

Each fact stands in one place. A list of page numbers, a page count or a list of unread pages can all be read from
`segments`, so none of them has a field of its own.

```json
{
  "split_id": "spl_...",
  "document_id": "doc_...",
  "parse_result_id": "pr_...",
  "status": "succeeded",
  "error": null,
  "stale": false,
  "categories": [
    {"name": "Hotel receipt", "description": "A bill or folio from a hotel, ..."},
    {"name": "Flight ticket", "description": "An airline e-ticket or itinerary ..."},
    {"name": "Car rental", "description": "A rental agreement or invoice for a car, ..."}
  ],
  "allow_uncategorized": true,
  "segments": [
    {
      "category": "Hotel receipt",
      "confidence": "low",
      "score": 0.72,
      "pages": [
        {"page": 1, "confidence": "high", "score": 0.97, "weakest": "category"},
        {"page": 2, "confidence": "high", "score": 0.95, "weakest": "boundary"},
        {"page": 3, "confidence": "low", "score": 0.72, "weakest": "boundary"},
        {"page": 4, "confidence": "high", "score": 0.94, "weakest": "boundary"},
        {"page": 5, "confidence": "high", "score": 0.96, "weakest": "boundary"}
      ]
    },
    {
      "category": "Flight ticket",
      "confidence": "high",
      "score": 0.92,
      "pages": [
        {"page": 6, "confidence": "high", "score": 0.98, "weakest": "category"},
        {"page": 7, "confidence": "high", "score": 0.97, "weakest": "boundary"},
        {"page": 8, "confidence": "high", "score": 0.92, "weakest": "boundary"}
      ]
    },
    {
      "category": "Hotel receipt",
      "confidence": "high",
      "score": 0.93,
      "pages": [
        {"page": 9, "confidence": "high", "score": 0.93, "weakest": "boundary"},
        {"page": 10, "confidence": "high", "score": 0.95, "weakest": "category"}
      ]
    },
    {
      "category": "uncategorized",
      "confidence": "low",
      "score": 0.81,
      "pages": [
        {"page": 11, "confidence": "low", "score": 0.81, "weakest": "category"}
      ]
    }
  ],
  "model": "Qwen/Qwen3.5-27B-FP8@97f5941...",
  "splitter_version": 1,
  "usage": {"calls": 14, "prompt_tokens": 27300, "completion_tokens": 112},
  "created_at": "...",
  "finished_at": "...",
  "job": {"id": "job_...", "status": "succeeded", "stage": null, "eta_s": null}
}
```

(The numbers are made up, with a cut of 0.90. `job` is the usual job object, shortened here.)

**Envelope**

| Field | Type | Meaning |
|---|---|---|
| `split_id` | string | This split, prefixed `spl_` |
| `document_id` | string | The uploaded file |
| `parse_result_id` | string or null | The parse that was split. Null until the document's first parse finishes |
| `status` | string | See the next table |
| `error` | object or null | `{code, message}` when `status` is `failed` |
| `stale` | boolean | The document has been parsed again since, so page numbers may differ from the newest result |
| `categories`, `allow_uncategorized` | array, boolean | What was asked for, echoed |
| `segments` | array or null | One per document found, in page order. Null until the split succeeds |
| `model`, `splitter_version` | string, integer | What made the result. The version goes up when the prompts or the scoring change |
| `usage` | object or null | Model calls and tokens |
| `created_at`, `finished_at` | datetime | |
| `job` | object | The job behind it, as `GET /v1/jobs/{id}` returns it, with `stage` and `eta_s` while it runs |

**Status**

| `status` | Meaning | LlamaParse's word |
|---|---|---|
| `queued` | Waiting for the parse or a worker | `pending` |
| `running` | Being split, or waiting for Split's model server (`job.stage` is `starting`) | `processing` |
| `succeeded` | Done | `completed` |
| `partial` | Done, but some pages could not be read. Their `score` is null | None |
| `failed` | Nothing was produced: see `error` | `failed` |

There is no `cancelled`: Lexer Studio has no endpoint that cancels a job. Deleting the document stops its split and
removes it.

**Segment**

| Field | Type | Meaning |
|---|---|---|
| `category` | string | One of the names sent, or `uncategorized` |
| `confidence` | `high` or `low` | `low` when any of its pages is |
| `score` | number or null | Its lowest page's score. Null when none of its pages could be read |
| `pages` | array of objects | Its pages in order, consecutive unless pages were moved by hand: see the next table |

The segment's `confidence` and `score` can be worked out from its pages. They are there because a caller decides per
document whether to trust it. They are computed when the response is made, not stored.

**Page** (`segments[].pages[]`)

| Field | Type | Meaning |
|---|---|---|
| `page` | integer | Counted from 1. It matches page numbers in the parse result, its blocks and its page images |
| `original_page` | integer, usually absent | The page as numbered in the uploaded PDF, given only when it differs from `page`. That happens when the parser cut a two-page spread into two pages. **Use it, when present, to cut the original PDF** |
| `confidence` | `high` or `low` | The label, from a fixed cut chosen in phase 2. It does not follow the Studio slider |
| `score` | number 0-1, or null | How likely the page belongs in this segment, to two decimals. **This is what the slider compares.** Null when the parse could not read the page, which is then `low` |
| `weakest` | `boundary`, `category` or null | What was least certain: where the document starts or ends, or its category. Null when `score` is, and on a moved page |
| `moved` | `true`, usually absent | Placed by hand. The page is then `high` with a `score` of 1 |

Scores are rounded before they are compared with the cut or the slider, so a page shown as 90% is never low at 90%.

A category with no pages has no segment. Compare `categories` with `segments` to find it; Studio and the downloaded
JSON name it as not found.

### Downloaded files

Two buttons on the result page, JSON and CSV. Both hold the result only: no settings, model, token counts or job. They
are made in the browser from the response above, as Extract's download is, and named after the document:
`travel-claim-split.json` and `travel-claim-split.csv`.

**JSON**

```json
{
  "split_id": "spl_...",
  "filename": "travel-claim.pdf",
  "segments": [
    {
      "category": "Hotel receipt",
      "pages": [
        {"page": 1, "confidence": "high", "score": 0.97},
        {"page": 2, "confidence": "high", "score": 0.95},
        {"page": 3, "confidence": "low", "score": 0.72},
        {"page": 4, "confidence": "high", "score": 0.94},
        {"page": 5, "confidence": "high", "score": 0.96}
      ]
    },
    {
      "category": "Flight ticket",
      "pages": [
        {"page": 6, "confidence": "high", "score": 0.98},
        {"page": 7, "confidence": "high", "score": 0.97},
        {"page": 8, "confidence": "high", "score": 0.92}
      ]
    },
    {
      "category": "Hotel receipt",
      "pages": [
        {"page": 9, "confidence": "high", "score": 0.93},
        {"page": 10, "confidence": "high", "score": 0.95}
      ]
    },
    {
      "category": "uncategorized",
      "pages": [
        {"page": 11, "confidence": "low", "score": 0.81}
      ]
    }
  ],
  "not_found": ["Car rental"]
}
```

- **The same field names as the API's.** Only `filename` and `not_found` are added.
- **No segment score or `confidence`:** they would repeat the lowest page's.
- **`not_found`** lists the categories with no pages, and is `[]` when all were found.
- **One page per line,** so a long file can be read and compared.

**CSV**

```csv
page,category,document,confidence,score
1,Hotel receipt,1,high,0.97
2,Hotel receipt,1,high,0.95
3,Hotel receipt,1,low,0.72
4,Hotel receipt,1,high,0.94
5,Hotel receipt,1,high,0.96
6,Flight ticket,1,high,0.98
7,Flight ticket,1,high,0.97
8,Flight ticket,1,high,0.92
9,Hotel receipt,2,high,0.93
10,Hotel receipt,2,high,0.95
11,uncategorized,1,low,0.81
```

- **One row per page,** in page order.
- **`document`** counts the documents of a category, as the result page does: these are Hotel receipt 1 and 2. Without
  it, two receipts in a row would look like one.
- **Nothing that is the same on every row.** The document's name is the file's name, and page ranges can be read from
  the rows. A category that was not found has no rows; the JSON names it.
- **`original_page`** is added as a last column only when some page's number differs.
- **An unread page** is `low` with an empty `score`.
- **Opens cleanly in Excel:** UTF-8 with a byte order mark, so accented names show correctly, and values with commas or
  quotes are quoted. A category name starting with `=`, `+`, `-` or `@` gets a leading apostrophe, so it is not run as a
  formula.

### Uncategorized pages

- **`allow_uncategorized: true`** (default): pages that fit no category form `uncategorized` segments. They follow the
  same rule as the rest, so two unrelated letters in a row are two segments.
- **`allow_uncategorized: false`**: no `uncategorized` segment is returned. The model is still allowed to answer "none"
  internally. When it does, the segment gets the most likely category of that same answer, scored with the probability
  it had there. That is never above 0.5, so a forced guess always reads low. No second call is needed.

### Beta endpoint differences

Lexer Studio has one endpoint and no beta. Changes in behaviour show in `splitter_version`. For someone moving from
LlamaParse, whose beta and stable endpoints differ:

| | LlamaParse beta | LlamaParse stable | Lexer Studio |
|---|---|---|---|
| Path | `/api/v1/beta/split/jobs` | `/api/v1/split/jobs` | `/v1/split`, `/v1/splits/{id}` |
| Input | `document_input: {type: "file_id", value}` | `file_input`: a file or a parse job | `document_id`; the parse is always reused |
| Categories | `configuration.categories` | The same | `categories`, description required |
| Unmatched pages | `splitting_strategy.allow_uncategorized`: `include`, `forbid`, `omit`; not echoed | The same, echoed | `allow_uncategorized`: true or false, echoed |
| Result | `result.segments[]` | Identical to beta | `segments[]` |
| Confidence | `confidence_category`: 3 levels | The same | `confidence`: 2 levels, plus scores |
| Repeat protection | None | `transaction_id` | An identical request returns the same split |

### Feeding segments to Parse and Extract

- **Parse: works as soon as Split ships.** The document is already parsed, so nothing runs again. Read
  `GET /v1/parse_results/{parse_result_id}` and keep the blocks whose `bbox.page` is in the segment's `pages`.
- **Extract: later, by the user's choice.** `POST /v1/extract` reads the whole document today. The later change is a
  `pages` field on it, pinned to the split's parse result:

  ```json
  {"parse_result_id": "pr_...", "pages": [3, 4, 5], "schema": {}}
  ```

  It has to limit the document view, the search context and the list tables to those pages, and become part of the
  extraction's reuse identity. Callers would then pick a schema by `category` and run one extraction per segment.

## 3. How it works

1. **A short text for each page,** at most 800 tokens: running header and footer, the top of the page, and its last
   lines. Page headers, "Page 2 of 5" and letterheads are the best evidence of a new document. Extract's
   `document_view` drops headers that repeat across pages, so Split needs its own small function for this.
2. **Look at the pages twice,** both looks at the same time:
   - **Notes on windows of 16 pages** that overlap by 6 or more. The model writes one line per page: its title, what it
     is, and whether it starts a document. This look knows what the pages are, but often joins short documents of one
     kind.
   - **Page by page.** A page whose printed number carries on from a page before it belongs to the same document, and no
     question is asked. A numbering read on 70% of the file's pages or more counts as a stamp on the whole file and
     says nothing. For every other page after the first, the model answers three short questions: the page beside
     the one before it (same document or a new one?), the same with the two options swapped, and the page alone (a first
     page or a later one?). The average of the three counts, after a scale and a shift fitted on the labelled bundles.
     This look tells separate forms and invoices apart well, but often cuts a long document into parts.
3. **Decide with the whole file in view.** The model reads one line per page of the whole file: the note, what each look
   took the page for, and the page's first and last words. It reasons over them and lists the page on which each
   document starts. After 20,000 tokens the server ends the reasoning, and the model answers from what it has. When it
   gives no list, or the file is too long for it, the page-by-page answers decide alone, and a page starts a document
   from a probability of 1/3.
4. **Name each document.** One call per segment picks a category, from the text of its first three pages and the
   pictures of the first two. Categories are shown as single letters, so one token holds the answer and its probability
   can be read.
5. **Score.** The category answer is one token. Its probability is the letter's share among the letters offered. The
   reasoning gives no probability, so a break is scored by how far the two looks of point 2 agree with it.
   - A page's `score` is the lowest of the category answer and the decision that joined it to, or cut it from, the page
     before. A segment's last page also counts the decision that ended the segment. So an unsure category marks every
     page of the segment, and an unsure page marks only itself.
   - `weakest` names which of the two was lowest.
   - A segment's `score` is its lowest page's.
   - The weights of the two looks are fitted on the 23 older bundles. On the 10 new ones, 30 of the 31 segments scoring
     0.90 or more are right.

How each step was chosen and measured is in `docs/m6-eval.md`. Until 2026-12-26 the engine used the page-by-page look
alone.

**The model** is Qwen3.5-27B in FP8 (Apache 2.0), untrained, alone on an H100, in a Modal app of its own,
`lexer-studio-split`. The engine before ran on a GPU of 48 GB, which has not been tried with the reasoning. The 4B of
`lexer-studio-models` keeps answering, extracting and reading figures. Like that server, this one belongs to Lexer Studio and
logs no requests.

**Page pictures** are the page images the parse stored, shrunk to 1,024 pixels on the longer side, or 640 in the windows
of 16 pages. With the 4B in phase 2 they added nothing. With the 27B they are what passes the bar: 271 of 317 documents
right against 251 from text (`docs/m6-eval.md`).

**Time and money.** The reasoning took 2 to 7 minutes a file in the tests, more with the number of doubtful pages than
with the file's length. The page-by-page look took 1 to 6 minutes with 10 files at once. A file on its own has not been
timed. Two more minutes when the server has to start. The server costs about $4.90 an hour while it runs. The last test
cost $1.01 for 10 files, with three reasoning answers each but the notes kept from an earlier run. A single file that
wakes the server up costs more, an estimated $0.50 to $1, most of it for the start and for the reasoning running alone.

## 4. Studio

"Split" in the Create process menu opens `/split`. A document's own menu has "Run split" beside "Run extract". Both
appear only where the deployment has a server for Split (`split` in `GET /v1/me`); elsewhere the first stays marked
"coming soon", so the page can be merged before Split goes live.

**Form:** one PDF, the parse mode (as on the Extract form), the category rows (name, description, add, remove), and a
switch, "Show pages that match no category", on by default. Then "Run split".

**Added on 2026-12-28, on the user's request:** the categories are a table (name, description), with a JSON view of the
same list to copy or paste. "Browse templates" fills in one of six sets (`web/lib/split-templates.json`): shipping and
trade, legal, insurance, healthcare, finance and tax, receipts and expenses. It asks before it replaces typed
categories. A template is only text for the form: the API knows nothing of it. Some descriptions follow those of the
labelled bundles; none has been measured in this wording. The Configuration tab beside a result offers the same views
and templates.

**Result** (layout confirmed by the user on 2026-12-23): the document on the left, the categories on the right.

```
+----------------------+---------------------------------------------------+
| page 3               | Min. confidence ------o-- 90%    2 of 11 pages low |
| +------------------+ |---------------------------------------------------|
| |                  | | Hotel receipt       7 pages, 2 documents    1 low |
| |                  | | Document 1                        Document 2      |
| |  the uploaded    | | [p1]  [p2]  [p3]  [p4]  [p5]   |  [p9]  [p10]     |
| |  PDF             | | High  High  LOW   High  High   |  High  High      |
| |                  | | <==========scroll==========>                      |
| |                  | |---------------------------------------------------|
| +------------------+ | Flight ticket       3 pages, 1 document           |
| page 4               | [p6]  [p7]  [p8]                                  |
| +------------------+ | High  High  High                                  |
| |                  | |---------------------------------------------------|
| |                  | | Uncategorized       1 page                  1 low |
|                      | [p11]                                             |
|                      | LOW                                               |
|                      |---------------------------------------------------|
|                      | Car rental          No pages found                |
+----------------------+---------------------------------------------------+
```

- **One container per category,** in the order the user typed them, with Uncategorized last. A category with no pages
  stays visible and says so.
- **Pages in a row inside it,** as thumbnails, scrolling sideways when they don't fit. Each has its page number, High or
  Low, and its score. Clicking one scrolls the document to that page.
- **Documents of the same category** share the container, with a divider and a "Document 2" label between them. The
  labels appear only when there is more than one. Without them, two receipts in one container would look like one.
- **The confidence slider** sits above on a single line, smaller than Extract's. It uses Extract's default: 90%, or 80%
  when the average page score is under 90%. Pages at or above it read High, pages below it read Low in amber. Moving it
  re-runs nothing.
- **"Move pages"** (added 2026-12-28) lets a page be dragged onto another document, or anywhere else in a category to
  become a document of its own. A menu on each page does the same by keyboard or touch. Each move is saved when it is made and
  shows in the files. "Undo all moves" goes back to the model's split.
- **Hovering a score** says what was unsure: where the document starts or ends, or its category.
- **Download: JSON or CSV,** two small buttons beside the slider, once there is a result. A hint says that the files use
  the fixed cut, not the slider.
- **While it runs:** the usual stage and time left. The page can be closed and reopened at `/split?document=...`, which
  shows the newest split.
- **Configuration and Results** are two tabs (added 2026-12-28 at the user's request, in Parse and Extract too).
  Configuration holds the split's own categories, ready to look at or to change and run again. Going back and forth runs
  nothing and keeps what was typed, the slider and the move mode.

Thumbnails are the page images the viewer already loads, shrunk and fetched only when scrolled into view.

## 5. Phases

Work is on a new branch, `split`, from `main` at `5255ce4` or later. Each phase ends with tests and a result note here,
and the user commits it. Accuracy comes first: if the model can't do this, it is better to know before building on it.

**Changed on 2026-12-27:** phases 4 and 5 are built now, on the engine as it is: 383 of 440 documents right over all 43
bundles, which are no fair check any more. Going live (phase 6) waits for a check on about ten fresh bundles and the
user's yes. That check also tries the second look, which misses its rule by one document (`docs/m6-eval.md`, "Three
changes tested"). It only adds questions to the engine's own, so neither the API nor Studio depends on it.

**Changed on 2026-12-28:** the user chose to go live without that check, since a run that only measures the unchanged
engine improves nothing. No version of Split has read the ten bundles in `fresh/` (§6), so they can still judge a real
change. How well Split does on new files is therefore not known: 87% is the figure on bundles it was improved on.

| # | Phase | Done when |
|---|---|---|
| 0 | **Contract.** SPEC changes from §7 | Done 2026-12-23: SPEC.md rev 4.3 |
| 1 | **Test set and scorer.** Label the files, join the single ones into the tuning half (§6), `tools/eval_split.py` | The user has checked every label. The scorer gives 100% on the labels themselves and the expected figure on a made-up wrong answer. **2026-12-23: the scorer is done. The first 69 labels are final. Of the 248 added later, 214 wait for the user's check (90 tuning, 124 checking)** |
| 2 | **Engine and measurement.** `lexer_studio/split/`: page text, breaks, categories, scores. Try windows of 2, 3 and 5, then page images if needed, on the tuning half only. Then run the checking half once | Results in `docs/m6-eval.md`. **Gate: D11's bar on the checking half.** 2026-12-23: 76.9% on the tuning half (113 of 147, provisional labels) after prompt tuning and page images, so under the bar. The checking half has not run |
| 3 | **Fine-tuning, only if the gate fails** (D12). Needed: the tuning half can't reach the bar without it. Plan and results in `docs/m6-finetune-plan.md`. **2026-12-24: 120 of 147 after three runs for the page breaks, whose adapter is in the engine. With a second adapter for the category question, taught by a larger model: 125 of 147 (85.0%), exactly the bar. 2026-12-25: the checking half misses it, 116 of 170 (68.2%); the untrained 27B gets 132 (77.6%). Over all 23 bundles, 317 documents, the 27B gets 251 (79.2%) from text and 271 (85.5%) with page pictures for every question, 270 needed. The user chose that version, and the engine is rebuilt around it, without the adapters. 2026-12-26: it misses the gate on 10 new bundles, 40 of 74 (54.1%). The user's target is now 70 of the 74. The same day a test version that reasons over notes on the whole file gets 68, but on the old checking bundles 127 of 170 against the engine's 149 (`docs/m6-eval.md`, "The wide view"). It isn't in the engine. 2026-12-27: with the engine's page answers added it draws level on the 23 older bundles, 271 of 317 against 273, and gets 68 of 74 on the new ones: 339 of 391 in all, against the engine's 313. The same day the user had it built into the engine, checked on the stored answers of all 33 bundles without a server. On ten fresh bundles it then got 33 of 49 (67.3%), 42 needed, so the gate is missed again. Two faults behind 10 of the 16 misses are fixed since; the file they spoiled gets 12 of 12 live, and all 43 bundles together 383 of 440 (87.0%). A fair check needs fresh bundles. The user wants the accuracy settled before phases 4 to 6** | The same gate, on the same checking half |
| 4 | **Job and API.** `splits` table, `split` job, the three endpoints, deletion | API tests pass; a split on a local server matches the engine's own output. **Done 2026-12-27**, against a scripted model and a stand-in server. The first split through the job with the real model ran on 2026-12-28, in phase 6 |
| 5 | **Studio.** The form and the result page | Checked in the browser with a real bundle: slider, sideways scroll, click to page, two documents in one category, no pages found, failed, still running. Both files hold every page once and agree with the screen; the CSV opens in Excel with accented names intact. **Done 2026-12-27** with bundles of 10, 32 and 145 pages and a stand-in model server that answers from the labels. The CSV's bytes were checked (UTF-8 with a byte-order mark, quotes, accents), but it was not opened in Excel |
| 6 | **Deploy and check live** | One bundle split on the live server gives the same segments as locally, and the document's deletion removes its split. First: Split's own model server (`lexer_studio/gpu/split_app.py`) is deployed, with the user's own yes, and its URL set on the host. The live model server stays as it is. **Live since 2026-12-28.** `gate/` bundle 11 (29 pages) went through the live API: all 12 documents right, with the same pages and categories as on 2026-12-27 and scores within 0.03. It took 9 minutes: 3 for the parse, 3 for the model server's start, 3 for the split. The result page was checked in the browser. Not tried live yet: deleting the document |

**What phase 4 touches**
- `db.py`: `splits(id, org_id, document_id, parse_result_id, job_id, status, identity, categories jsonb,
  allow_uncategorized, segments jsonb, model, splitter_version, usage jsonb, error jsonb, created_at, finished_at)`.
  Segments hold page numbers and the user's own category names, no document text, so they stay in the row and need no
  result file.
- `jobs.py`: `split` waits for the final parse as `extract` does. It does not join `MODEL_BOUND_KINDS`: those jobs wait
  for the other features' model server, which Split doesn't use.
- `split/views.py`: the response models. They are not in `schema.py`, which is part of the parse version: a change there
  ends the reuse of every stored parse.
- `compose.yaml`: the second worker runs `--kinds index,extract,split`. Without `split` there, splits wait behind parses.
  `LEXER_STUDIO_SPLIT_URL` goes in the shared settings.
- **Waiting for the model:** the 27B sleeps when idle and takes about two minutes to start, answering 503 meanwhile. The
  job wakes it with a health check and waits up to 15 minutes in the same attempt, in the stage `starting`. The
  supervisor looks after `lexer-studio-models` only.
- `api.py`: besides the three endpoints, `GET /v1/me` says whether Split has a server, and a document's `last_process`
  can be `split`, so the documents list opens it on its split.
- `processes.py`: a document with a split running counts as busy.
- `deletion.py`: `PURGERS` gains the split rows. Categories are the user's words, so they go with the document (48 h
  after its first parse, like everything else) and never appear in logs.

**Phase 3** has its own plan, `docs/m6-finetune-plan.md`: two LoRA adapters, one for the break questions and one for
the category question, trained on public documents and served beside the untrained model that answers and extraction
keep using. The user's bundles are never trained on. The user approved the data and a limit of 30 US dollars on
2026-12-23, and the category training for up to 12 of them on 2026-12-24. Together they get 125 of 147 tuning documents
right (85.0%), but only 116 of 170 checking documents (68.2%). The engine no longer uses them.

## 6. Measuring

- **Right** means the same category and exactly the same pages as the label.
- **Reported:** segments right out of those labelled (the 85%); right among those scoring 0.90 or more (the 95%); how
  many reach 0.90, since a model that is never sure would pass the second test for free; page breaks missed and
  invented; seconds per page. Also the share of High pages that are right, since Studio shows pages: a page is right
  when its category and its break from the page before are.
- **Two halves, never mixed in one figure.**
  - Tuning: 533 pages and 147 documents. 8 real bundles hold 117 of them, 11 in no category. 4 made-up bundles hold the
    other 30, joined by theme. Each file is used once, and each made-up bundle has one misfiled document that fits none
    of its categories.
  - Checking: 11 real bundles, 410 pages and 170 documents, 17 of them in no category. Run once, for the gate.
  - Both halves are used up since the 27B was chosen on them. The gate now runs on 10 other bundles, 381 pages and 74
    documents (§9, item 4), reported on their own.
  - No document is in both halves, and files from the same office stay on one side.
  - The tuning half has one printed back and no blank page. The checking half has 13 backs and two blank pages, so
    tuning can't show how well those are handled.
- **Left out of the labels:** two of the user's bundles, and parts of five others, where the pages don't settle where
  one document ends, or where one repeated form would fill the figure.
- **Always as counts, not only percentages.** With 170 documents in the checking half, 145 right pass the 85% test and
  144 fail it. If 120 segments score 0.90 or more, 6 mistakes pass the 95% test and 7 fail it. The figure is a guide,
  not proof.
- **Labels never come from Lexer Studio's own parser or model.** They are made from the page images.
- **Bundles are parsed as a job parses them,** the figures read on the model server included. Without that step, 5 of
  the 166 tuning pages parsed first had no text at all, though none is blank: the parser took each for one picture.

## 7. SPEC changes (made in rev 4.3)

- §1: Notebooks become M5, Split M6 and review M7. Split's outcome reads "The documents inside one PDF: category, pages
  and a checked confidence for each". PDF and ZIP export move to "not in v1".
- §2: the user flow drops "export split groups".
- §3: Split's own server, which the job wakes itself, and the second worker takes `split` jobs (reworded 2026-12-27).
- §5: the "M5 — Split" outline is replaced by §§1-3 of this plan, shortened.
- §7: `/split` and `/splits/{id}` as in §2, plus `/documents/{id}/splits`. The two export routes go. Added 2026-12-27:
  `split` in `/me`, and the stages of a split job.
- §8: `splits` as in phase 4; `jobs.kind` adds `split`.

## 8. Not in this milestone

Extracting from a segment (designed in §2), PDF and ZIP download, CSV from the API, identifiers, several files at once,
saved category sets, free-text splitting rules, a page in two segments, shuffled pages, webhooks.

## 9. Needed from the user

1. **The categories you would really type** for each kind of bundle. The files arrived on 2026-12-23 without them.
   Claude suggested a first set, which was then revised in the label file. The 16 bundles labelled later that day have
   Claude's own categories, not yet checked.
2. **Nothing confidential among them.** Claude drafts the labels from the page images, which go to Anthropic, a hosted
   service (the user's choice, 2026-12-23). Lexer Studio itself sends documents only to its own model servers. A
   confidential bundle is left out, redacted, or labelled by the user.
3. **A check of every drafted label** before anything is measured. The first 69 are final (2026-12-23). Of the 248 added
   later that day, the user has checked board-18 and agreed with the 11 open questions. They confirmed the rest on
   2026-12-25.
4. **About 10 new bundles for the gate,** of other kinds than the first 23, with one or two council packets among them.
   The 27B and its page pictures were chosen on the first 23, so those can't show how well it does on files it has not
   been tried on. Their labels are drafted and checked the same way.
   Added on 2026-12-25 as `gate/`, with labels supplied in the folder: 10 public files and 381 pages. Claude compared
   every label with the page images and doubted two places: the two sides of a ballot card, labelled as two documents,
   and a form set numbered 1 to 5 of 5, labelled as five. The user had both joined and confirmed the rest the same day.
   That leaves 74 documents, 4 in no category, so 63 must be right. There is no council packet among them, so this gate
   says nothing new about that kind. It was scored once, on 2026-12-26, with `tools/eval_split.py --half gate`: 40 of
   74, so missed (`docs/m6-eval.md`). The same day a test version was scored on them too, 68 of 74, and its misses
   were looked at, so they no longer count as a fair check. The next gate needs fresh bundles again.
   **Ten more were added to `gate/` on 2026-12-27,** files 11 to 20, with labels supplied: 217 pages, 49 documents, all
   public, no page seen before. Claude read every page image and got the same 49 documents. The user confirmed the
   supplied labels the same day. Fixed before the run: the engine stays as it is; only files 11 to 20 count; 47 of 49
   must be right for the user's target (70 of 74, 94.6%) and 42 for the 85% bar; among scores of 0.90 or more, 95%. The
   milder rule (`docs/m6-eval.md`) is scored from the same answers but does not decide the gate. The set has no council
   packet and no document outside the categories, so it says nothing new about those.
   **Scored once, the same day: 33 of 49, so missed,** and 23 of 25 among scores of 0.90 or more. Ten of the 16 misses
   are in file 11, from two faults of the engine (`docs/m6-eval.md`, "The final check on ten more bundles"). Both were
   fixed the same day, and live that file now gets 12 of 12 instead of 2. These files have now been looked at as well,
   so a fair check of the changed engine needs fresh bundles.
5. **About ten fresh bundles before going live** (asked 2026-12-27), with one or two council packets among them, the
   weakest kind so far.
   **Added on 2026-12-28 as `fresh/`:** 473 pages and 128 documents, 5 of them in no category, all from public files.
   Five are meeting packets of public boards (62 documents). The others are a permit appeal, two site files, a contract
   award and a set of support letters (66 documents). The user had no more files, so Claude searched for these and the
   user approved the download. Claude drafted the labels from the page images, not from the parser or the model, and the
   user confirmed all of them the same day. In these labels an attachment with a title of its own is a document of its
   own.
   **Not run:** on 2026-12-28 the user launched without this check (§5). For a later run on them, this was fixed:
   - The engine is the one of the live release, unchanged, and it runs once on each file.
   - It passes with 109 of the 128 documents right (85%), and 95% right among scores of 0.90 or more. The user's own
     target is 122 (94.6%).
   - The meeting packets and the other files are also reported apart, which decides nothing.
   - The second look and the own-kind question (`docs/m6-eval.md`, "Three changes tested") are tried on top of the same
     answers, with 2,000 tokens of reasoning, and an answer that is cut off counts as "same". They go into the engine
     only if they get 3 or more documents more than the engine alone, and 95% right among scores of 0.90 or more. If only
     they reach the bar, that is no pass, and the user decides.

## Sources

- LlamaParse Split: https://developers.llamaindex.ai/llamaparse/split/ (overview, getting started, response format) and
  the API reference, stable and beta: https://developers.llamaindex.ai/reference/resources/split/
- Extend: https://docs.extend.ai/splitting/response-format.md, https://docs.extend.ai/splitting/configuration.md
- LandingAI: https://docs.landing.ai/dpt3/split-response.md
- Nutrient: https://www.nutrient.io/guides/dws-data-extraction/split.md
- The reference vendor's split docs: overview, configuration, "deep" mode, Studio page.
- Page window sizes: "Splitting Documents at Lower Cost", https://arxiv.org/abs/2609.22620
- Small models and fine-tuning: "RICoT", https://arxiv.org/abs/2611.22382
- DocSplit benchmark, https://arxiv.org/abs/2602.15958. The paper is CC BY-NC-SA; the data's own licence was not
  checked. Not used.
