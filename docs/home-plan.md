# Home plan: home page, sidebar and history

Status: approved and built 2026-12-28 on branch `studio/home`, not merged or deployed. D1-D16 are the user's choices from
an interview that day. C1-C11 are details Claude chose; the user approved the plan with them.

Studio opened on a list of documents, and work started from a "Create process" menu. After this:

1. Studio opens on Home: a greeting, one card per feature, and two page counts.
2. A sidebar on the left leads to Home, Parse, Extract, Notebooks and Split from every page.
3. Parse, Extract and Split each have a History page with every run, its expiry, its downloads and a menu.
4. The Documents list and the "Create process" menu are gone.

## 1. Decisions

| # | Decision |
|---|---|
| D1 | **Built on `main`**, live before sign-in. Branch `studio/home`. |
| D2 | **Sidebar:** the Lexer Studio mark on top, then Home, Parse, Extract, Notebooks, Split. A toggle shrinks it to icons only. |
| D3 | **Home:** the greeting, a "Parse a document" button beside it, and four cards that open their feature: Parse, Extract, Split, Notebooks, each with one sentence. |
| D4 | **Greeting:** "Good morning / afternoon / evening." without a name. The name joins once sign-in is merged. |
| D5 | **Two numbers only:** Pages parsed and Pages extracted, for this calendar month, each with a small line of pages per day. |
| D6 | **What counts:** the feature the user started. A 10-page file sent to Extract adds 10 to Pages extracted and nothing to Pages parsed. Pages of Split and Notebooks are in neither. |
| D7 | **Icons:** Parse a page being read, Extract a list of fields, Split scissors, Notebooks a notebook. All in the mint accent. |
| D8 | **Addresses:** Parse moves from `/process` to `/parse`. History is at `/parse/history`, `/extract/history` and `/split/history`. |
| D9 | **History** opens from a button on the feature's page, as a page of its own, headed "Every parse job in this project. Results are stored for 48 hours, then permanently deleted." (worded per feature). |
| D10 | **Columns:** name, date, status, job ID, expires ("in 36 h"), result, menu. |
| D11 | **A feature's history shows only what was started there.** The parse behind an extraction, a split or a notebook file is not in Parse history. |
| D12 | **One row per run.** Three extractions of one file are three rows. |
| D13 | **Result** is a Download menu with the formats the feature already has: Parse Markdown and JSON, Extract JSON, Split JSON and CSV. |
| D14 | **Menu:** Analysis and Delete permanently. Delete removes the whole document with every run made from it, and the confirmation says so. |
| D15 | **Analysis** opens as a side panel beside the table. All: status, job ID, times, model, errors. Extract adds fields found, missing and doubtful; Split adds documents found and pages with low confidence. |
| D16 | **A file uploaded but never started** is deleted 48 hours after its upload. |

Notebooks get no History: their page already lists them, and their files are kept until deleted.

### Details Claude chose

| # | Detail |
|---|---|
| C1 | The top bar goes. On a phone it stays as a thin bar with a button that opens the sidebar over the page. |
| C2 | The browser remembers whether the sidebar is open. It never closes by itself, also not on a result page. |
| C3 | Card sentences: "Turn any document into LLM-ready Markdown." "Get structured data out with your own schema." "Cut a long file into the documents inside it." "Chat with a folder of files and get cited answers." |
| C4 | `/process` links keep working: they lead to the same place under `/parse`. |
| C5 | The two numbers start at zero on the day this ships. Failed pages don't count. A copy of an identical file's result does, since the user got those pages. |
| C6 | A month and a day follow the visitor's time zone, not the server's. |
| C7 | A file waiting its turn in a batch is a row too, "Queued" with no job ID yet. When the parse behind an extraction fails, its Extract row says so. |
| C8 | All runs of one file share its expiry, which starts when its first parse finishes. An extraction made 40 hours later expires in 8. Files from before expiry existed say "Kept". |
| C9 | History is newest first, 50 rows at a time with "Load more". No search or filters. |
| C10 | After a deletion the user stays in the history they were in. "← Documents" links become "← Parse", "← Extract" or "← Split"; the start pages need none beside the sidebar. |
| C11 | Where a server has no Split, its card and its sidebar item are shown muted as "coming soon", as the menu does today. |

**What goes away:** the grid view with page thumbnails, and the keyboard shortcuts C, P, E and S. Both live only in the
Documents list and its menu.

## 2. Backend

New folder `backend/lexer_studio/history/`, one class per file. No file that the parse version hashes is touched
(`parse/`, `schema.py`), so this needs no new parse deploy.

### 2.1 Which feature a job belongs to

`jobs.feature`: `parse | extract | split | notebook`, set where a job is queued. For extract and split jobs it is the kind.
A parse is queued in four places:

| Queued by | Feature |
|---|---|
| `POST /v1/documents` | `notebook` for a notebook's file, else `parse` |
| `POST /v1/documents/{id}/parse` | `notebook` for a notebook's file; `extract` or `split` when such a job is waiting for this document's first parse; else `parse` |
| A batch (`processes.py`) | The batch's kind |
| A notebook's settings change (`notebooks/notebook.py`) | `notebook` |

Rows from before are filled once by the same rules (`_BACKFILLS` in `db.py`).

### 2.2 Page counts

Table `page_counts`: `id, org_id, work (parse | extract), pages, created_at`. No file name and no document id, so it can
outlive the document. This matches what was decided for the credit history.

The row is written in the transaction that finishes the job (`jobs.publish` for a parse, `jobs.finish` for an extract), so
a job counts once however often it is retried. Only `succeeded` and `partial` jobs count.

### 2.3 Endpoints

| Endpoint | Gives |
|---|---|
| `GET /v1/history/{feature}?limit=50&cursor=` | Runs, newest first: the job, the file's id, name, pages and expiry, and the id of the run's result. `feature` is `parse`, `extract` or `split`. |
| `GET /v1/page-counts?tz=Australia/Sydney` | This month's total and pages per day, for parse and extract. An unknown time zone is a 422. |

A history page is the feature's jobs plus the batch files that have no job of that kind yet (C7). Documents being deleted
are left out, as everywhere.

### 2.4 Files that were never started

`deletion.expire_due` also requests deletion of a document that has `retention_hours`, no job, no turn to wait for in a
batch, and an upload older than that. It checks again under the document's lock, so pressing Start at the last moment wins. Files already
on the server fall under the rule too. Notebook files and files from before expiry have no `retention_hours` and stay.

## 3. Studio

| File | Change |
|---|---|
| `components/Sidebar.tsx` | New: links, toggle, phone version. Replaces `HeaderNav.tsx` in `app/layout.tsx`. |
| `components/features.tsx` | New: each feature's name, sentence and icon, for the sidebar and Home. |
| `components/HomeView.tsx` | New: greeting, cards, the two counts. `app/page.tsx` shows it. |
| `components/PageCount.tsx` | New: one number and its line, drawn as SVG; no chart library. |
| `components/HistoryView.tsx`, `lib/runs.ts` | New: the table, for all three features, and its downloads. |
| `app/{parse,extract,split}/history/page.tsx` | New. |
| `app/process/` | Moves to `app/parse/`, with a redirect in `next.config.ts`. |
| `components/AnalysisPanel.tsx` | Also describes an extract and a split job. |
| `components/ExtractPanel.tsx`, `SplitRun.tsx` | Open the run named in the address (`?run=`), else the newest as now. |
| `components/DocumentsView.tsx`, `CreateProcessMenu.tsx`, `HeaderNav.tsx` | Removed. |

A Parse row opens `/documents/{id}`, or that run's own result when the file was parsed again since. An Extract or Split row
opens `/extract` or `/split` with its document and run.

## 4. Phases

| Phase | Work | Done when |
|---|---|---|
| H1 | Backend: `feature`, page counts, the two endpoints, unstarted files | Tests: an extract batch is in Extract history only; a split's parse is in no Parse history; a retried job counts once; counts survive a deletion; another organization sees nothing; a file waiting in a batch is never deleted as unstarted; an upgraded database gets the same features as a new one |
| H2 | Sidebar, `/parse`, redirect | Every page reached by sidebar, open and closed, also at phone width; an old `/process?document=` link opens the same document |
| H3 | History pages, downloads, analysis, delete | In a browser against a local stack: run each feature, then check its row, every download, the panel and the deletion |
| H4 | Home; the Documents list removed | Both numbers match the database after a parse and an extract; `pnpm lint` and `pnpm build` pass |
| H5 | SPEC.md (§2, §6 to §8, open decision 6), README, screenshots | Read through by the user |

One pull request, at the end of H5. H3 comes before H4 so that no step leaves the files without a list.

## 5. When sign-in merges

Branch `accounts` changes some of the same places. Whichever merges second settles these:
- **`app/layout.tsx`:** its account menu and credits sit at the right end of the top bar, which is gone. They move to the
  foot of the sidebar.
- **Greeting:** `GET /v1/me` then names the user, and Home adds their first name.
- **`jobs.py`:** credits settle in the same two transactions that write `page_counts`. The tables stay separate: a
  workspace that isn't metered has no credit history, but its pages should still count.
