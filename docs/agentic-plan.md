# Agentic mode: new name, signatures, and the gaps against Standard

Status: **approved 2027-01-01, built and measured on branch `agentic-mode`, 2027-01-02; not released yet.** Results:
[`docs/agentic-eval.md`](agentic-eval.md). Where the build differs from the plan, the phase says so under "As built".

**Goal:** Vision mode is renamed Agentic, says where a page is signed and by whom, and is at least as good as Standard on
every measure we keep. Standard is the baseline.

## Where it stands

| Measure | Standard | Agentic today | With this plan | Phase |
|---|---|---|---|---|
| Signatures shown as signatures (22 on 14 pages) | not measured | 0 | 22, trial | 2 |
| Words broken at a line end (129 digital pages) | 11 | 197 | 12, trial | 3 |
| Scanned tables (TEDS) | 66% | 75% | 83%, trial | 4 |
| Invoice items found | 92% | 81% | 97%, simulated | 5 |
| Headings that match a bookmark | 93% | 92% | 98% with bookmarks, level without | 6 |
| Values read from scans | 89% | 96% | no change | |
| Headers and footers | 82% | 95% | no change | |
| Tables in clean PDFs | 99.5% | 100% | no change | |

Standard has no signature block either. At most it marks a picture with the class "signature", and on two annual reports
it also left misread strokes in the text.

"Trial" means a rule run over model replies already saved, outside the app. "Simulated" means counted, not scored again.

**Not in this plan:** chart numbers (on hold), spreadsheets, camera photo correction.

**Known gaps with no fix yet:** author lists in arXiv papers (52% against Standard's 66%), and one generated invoice that
loses its quantity and price columns.

## Decisions (approved 2027-01-01)

| | Question | Decision |
|---|---|---|
| D1 | How does a signature appear? | A block type of its own, `Signature`, with the text `[Signature: Name]` |
| D2 | Where does the name come from? | The name printed under or beside the signature, which is exact. Only when none is printed: the model's reading of the handwriting, marked low confidence. Neither: `[Signature]` |
| D3 | Is a typed `/s/ Name` a signature? | No. It stays text, as printed |
| D4 | Does the API still take `"vision"`? | Yes, read as `"agentic"`, so scripts that send it keep working. Every answer says `"agentic"` |
| D5 | One release or several? | One. Phases 2 to 5 change code that needs the Modal apps and the VPS deployed together |
| D6 | More signed pages to test on? | About 40 images (roughly 20 MB) from `getomni-ai/ocr-benchmark` on Hugging Face (MIT). See phase 2 |

The app says that a signature is there and whose name is printed with it. It does not check that the signature is genuine.

## Phase 1: rename Vision to Agentic

Same method as the December rename of `fast` to `standard`.

- **Value:** `ParseMode` becomes `fast | standard | agentic`. `ParseConfig`, `Processing` and the job's result read a stored
  `"vision"` as `"agentic"`, so results already saved still open.
- **Database, at start-up:** `documents.parsing`, `jobs.mode`, `notebooks.config` and `processes.settings`, next to
  `_FAST_TO_STANDARD` in `db.py`. The older `jobs.mode` backfill writes the new name too.
- **API:** the error code `vision_unavailable` becomes `agentic_unavailable`. A notebook filter on `file.mode` takes both
  names.
- **Studio:** label "Agentic", with the hint "A vision model reads every page and its text is checked against the page.
  Slower; best for scans, signatures and complex tables."
- **Also:** `eta.py`, `worker.py`, `jobs.py`, `parse/version.py`, `fastmode/parser.py`, the tools, tests, README, SPEC and the
  docs that explain today's modes. Dated reports keep the old name.
- **Stays:** the folder `vlmparse/`, the Modal app `lexer-studio-vlmparse`, the `VLM_PARSER_*` settings, and "vision model" where
  it means the kind of model.

**Check:** a test database holding old `"vision"` rows starts up and gives `agentic` everywhere; an old stored result opens; an
upload that sends `"vision"` is accepted; a search for `vision` finds only the uses listed under "Stays" and old reports.

**Side effect:** an upload retried after the release with the same idempotency key and `"vision"` gets a conflict, because the
settings are part of the key's fingerprint. Uploads expire after 48 hours, so this is accepted.

## Phase 2: signatures

**What goes wrong today.** The model has no "signature" label. On a court filing with four signatures it wrote the strokes
down as ordinary text, some of them cut short in the middle of a name. On letters and reports it returned an empty picture.

**What decides that something is a signature:**

| Case | Rule |
|---|---|
| The model boxed a picture | The figure classifier we already ship says "signature" with a score of 0.6 or more |
| Text after "By:", "Signed:" or "Signature:" in a digital PDF | The model reads a name there, but the PDF's own text has only the blank line |
| The same on a scan | The classifier scores the strip after the "By:", padded with white to 2:1 |

No new model, no GPU and no download for users: the classifier is in the backend image and takes about 14 ms for each
crop on a CPU (measured on a Mac).

**Trial result:** 22 of 22 signatures found, and no false ones on 13 pages without any, 2 of them the court page with its
signatures removed. The pages are 7 signed originals and a scanned copy of each.

**Weak spot:** the scan rule was tuned on that one court page, and one of its four signatures passed by a hair (0.11 against
a limit of 0.10). The limit cannot be trusted until it is tested on other people's forms. This is what D6 is for: petition
forms, proxy votes and delivery notes, half to set the limit and half kept aside to score it.

**Build:**

- New folder `backend/lexer_studio/signatures/`, written as classes: a detector (the rules above) and a signer lookup (D2).
- `vlmparse/pipeline.py` calls it after a page is read. A signature inside a larger block is split off, so the name and the
  role below it stay text.
- `schema.py`: the block type `Signature` and its `signer`. `result.py`: an item of type `signature`. A signature gets no
  picture description.
- Search, chat and extraction read `[Signature: Name]` as text, so "who signed this?" can be answered with a cited page.
- Studio: shown on the page and in the Markdown tab, in the amber used for filled-in values.

**As built.** The rules changed on other people's forms:

- Small pictures need a score of 0.6. A picture right over a printed name needs 0.1: that name is evidence, as a label is.
- Every short line that is not print is looked at, not only one with a label. Print is what the PDF's own text has or, on
  a scan, what the OCR and the model read alike. A line that is only a name, or has a label, is always looked at.
- After a label, a line with a name needs 0.1, and a line where the model read no name needs 0.9.
- The classifier sees only the strip after the label, in overlapping windows three times as wide as high.
- A signature inside a table stays the text of its cell, and a block holds one signature at most.

**Check:** page 17 of the court filing gives four signatures with the right printed names; on the pages kept aside, at least
90% found and at most 1 false signature in 50 pages; blank signature lines are never called signed.

## Phase 3: broken words and filled-in lines

- **Broken words.** A word split over two lines keeps its hyphen ("mo-tion") although the model read it whole. In
  `Reader._against_text_layer`, drop a hyphen that ends a printed line when the model's text has the word without it.
  `words.join_lines` itself stays as it is.
- **Filled-in lines.** Page 17 shows `Dated: $\underline{\text{February 18, 2026}}$`. Underlined plain text loses its
  formula marks; real formulas are untouched.
- **Stray marks.** The page number "- 17 -" leaves a text block "- -". Leftover text with no letter or digit is dropped.

**Check:** 15 or fewer broken words on the 129 pages; no formula changed on the 12 arXiv papers; the word comparison with the
PDFs' own text is no worse.

## Phase 4: scanned tables with missing cells

The model sometimes leaves a cell out of a row. Our reader then rejects the whole table and its text becomes one
paragraph. In `vlmparse/tables.py`, fill a short row with empty cells. Standard's reader (`_table_data`) stays strict.

**Check:** 80% or more on the saved scanned tables; clean tables stay at 100%; no figure becomes a table.

## Phase 5: invoice items split over several tables

One invoice prints its items as five tables without headers, and the extraction step used three of them. In
`extract/lists.py`, when a table without a header is used, a neighbouring table without a header also gets its columns, if
the width is the same and numbers stand in the same columns.

This changes extraction for every mode. In the saved runs of both modes it added exactly the 6 missing items and nothing
else.

**Check:** run extraction again on the invoices with the dev model server. Keep the rule only if the items found rise and no
wrong item appears in either mode.

**As built.** No paid run was needed: the saved runs hold the model's choice of tables, so the rule was replayed on all of
them. It added the 6 missing items and nothing on the other 150 documents.

## Phase 6: headings

A heading the model called plain text becomes a heading when Fast mode's font rules say so, or when the PDF's own
bookmarks name it. Scans have neither, so nothing changes for them.

The 98% is partly circular: bookmarks are also how we score headings. Without them the rules reach Standard's level (347 of
374), not more.

**As built.** A heading set on the line its text starts on ("2.1. Data. We use ...") is split off when a bookmark names it.

**Check:** 347 or more with font rules alone, and no more false headings than Standard.

## Phase 7: compare and release

1. Score Agentic against Standard on every row of the first table. Any row where it is behind is fixed or listed as a
   known gap. Results go to `docs/agentic-eval.md`.
2. Full backend tests and the Studio build, then page 17 and a scanned form by eye in Studio.
3. Merge, deploy the Modal apps from the merged commit, then use the deploy button on `main`. The release renames stored
   "vision" to "agentic" in `documents`, `jobs`, `notebooks` and `processes`. The release before it refuses the new
   name, so a rollback needs those renamed back.
4. Parse page 17 on the live site.

## Order and cost

Phases run in the order above, each in its own commit. Phase 1 comes first because the others add files and tests that use
the new name.

Most checks run on saved model replies and cost nothing. Two need the GPU: reading the new signed pages (phase 2) and the
invoice extraction (phase 5). Estimate: under $1.50 together, from the roughly $3 left of the $5 budget. Each run can change what is
built, and each shuts its server down by itself.
