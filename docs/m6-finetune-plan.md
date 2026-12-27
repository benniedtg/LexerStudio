# M6 phase 3: fine-tuning the break and category questions

**Status: approved 2026-12-23** (both sources, up to 30 US dollars, parsing on four machines). F0 to F5 are done.
**Result on 2026-12-24: 120 of 147 (81.6%), under the 125 needed, after the third and last run.** That adapter is in
the engine (§7). **With a second one for the category question: 125 of 147 (85.0%), exactly the bar** (§8).
**F6 on 2026-12-25: missed.** The checking half gets 116 of 170 right (68.2%), and 86 of 101 among scores of 0.90 or
more (85.1%). Details in `docs/m6-eval.md`.

**Since 2026-12-25 the engine uses neither adapter.** The untrained 27B with page pictures does better
(`docs/m6-eval.md`).

## 1. Why, and what it can reach

Split gets 113 of 147 tuning documents right (76.9%) and needs 125 (85%). Prompts and page images are used up
(`docs/m6-eval.md`). Of the 34 misses, 21 have wrong pages and 13 have the right pages but the wrong category.

- With perfect breaks and today's category answers (about 90% right), 132 documents would be right.
- With perfect categories and today's breaks, 126.

So breaks come first: about 14 of the 21 have to be fixed. The main fault is 27 invented breaks, mostly inside long
documents. **Only the three break questions are trained. The category question stays on the untrained model.**

**This may not be enough.** In the one published case, a smaller model of the same family went from 0.28-0.45 to
0.75-0.93 document F1 (arXiv 2611.22382). That is a large gain, but not above our bar on every test set.

## 2. Training data

An example is one of the engine's three break questions with its one-letter answer. The answer comes from where one
file ends and the next begins, never from Lexer Studio's parser or model. The user's files are never trained on.

| Source | What it adds | Size to use | Licence |
|---|---|---|---|
| GovDocs1 PDF sample (`BEE-spoke-data/govdocs1-pdf-source`, `sample/`) | US government PDFs, median 10 pages: reports, notices, forms. Long documents are our main fault | Up to 5,000 files, at most 12 pages taken from each | Card: CC BY 4.0. The original collection calls the files freely redistributable "to the best of our knowledge" |
| TABME++ (`rootsautomation/TABMEpp`), training split only | Scanned business papers of 1-20 pages: letters, invoices, memos. Keeps the model good at short documents | About 6,000 pages | Card: MIT. The papers are from tobacco lawsuits, held by an archive under court agreements or fair use |

Left out: Amazon's DocSplit (CC BY-NC) and the two UCSF and web PDF collections marked "other".

- **Same input as in use.** The pages go through Lexer Studio's parser and `page_texts`, so the model trains on the text it
  will see.
- **Only pages the model is asked about.** Pages settled by the page-number rule are dropped.
- **Hard cases on purpose.** Inside a document: second pages, last pages, appendices, pages with little text. Between
  documents: two of the same kind or from the same office in a row, so that three invoices stay three.
- **About 20,000 examples,** half of them starts, plus 1,000 from other files for watching the training.
- **No overlap with the test files.** Training page texts are compared with every page of the user's bundles, and close
  matches are removed. Both sources could hold papers that are also in the user's trade or vehicle bundles.

**Safety.** The GovDocs1 authors left some malware in the collection. Its PDFs are opened only inside Modal, in a
container with no secrets, and never on the Mac or the VPS. Only plain page text comes back.

## 3. Training

A LoRA adapter for `Qwen/Qwen3.5-4B` (Apache 2.0) at the revision we serve. Rank 16, one pass over the data, on one A100
40 GB in a separate Modal app, `lexer-studio-split-train`. The adapter covers the language layers, including the
linear-attention ones, and not the vision part. At most three training runs, chosen by the tuning half.

**Serving.** In vLLM 0.32.0, the version we run, the model's class supports LoRA (`SupportsLoRA`, checked in its
source). A request picks the adapter by name, so answers, summaries and Extract keep the untrained model. How that
works with sleep mode, and whether it changes the untrained model's answers or speed, is F1 (results in §7).

## 4. Steps

| # | Step | Go on when |
|---|---|---|
| F0 | Ask the break questions without the list of kinds, on the tuning half | Known whether the list helps. If it doesn't, training needs no categories |
| F1 | Serve any small adapter on the dev model server | It loads after sleep and snapshot, and 200 fixed prompts to the untrained model give the same answers at the same speed |
| F2 | Build the data in Modal: parse, make the examples, remove overlaps | Counts as in §2; 50 examples read by eye; no overlap left |
| F3 | A 200-step trial | The speed is measured and the full run fits the spending limit |
| F4 | Train, then measure on the tuning half; up to three runs | At least 125 of 147 right |
| F5 | Fit the score curve on the tuning half | At least 95% right among segments scoring 0.90 or more, and enough of them to be useful |
| F6 | Run the checking half **once** | D11's bar: 145 of 170 right, and 95% among those scoring 0.90 or more |

F0 and F1 come first because they cost little and could end the plan early.

**If three runs stay under 125,** stop and bring the numbers to the user. The choices then are a lower bar, with
doubtful pages marked for checking, or a larger model.

**Before F6 the user checks the labels still open:** 124 in the checking half and 90 in the tuning half.

## 5. Cost

Estimates, not measurements. F3 replaces the training figure before the full run.

| Part | Basis | US dollars |
|---|---|---|
| F0, F1, measuring | The first tuning session cost $1.26 for 46 minutes | 2-4 |
| F2, parsing about 15,000 pages | About 0.5 s a page (a guess; scans are slower), one A10 container | 4-8 |
| F3-F4, up to three runs | A100 40 GB at $2.19 an hour plus CPU and memory, about 1-2 hours a run (a guess) | 9-18 |
| **Total** | | **15-30** |

A guard adds up the running time of these apps and stops them at the limit, as in the first tuning session.

## 6. What the user decides

1. **Data:** both sources (proposed), or GovDocs1 only. GovDocs1 alone has clearer rights, but few invoices, receipts or
   letters, so the model could get worse at short documents.
2. **Spending limit:** 30 US dollars for all of phase 3 (proposed).

Deploying the adapter to the live model server is a later step (phase 6) with its own yes.

## 7. Results so far

**F0, the list of kinds: keep it.** Right page ranges on the tuning half, out of 147, from the untrained model:

| Prompt | Right | Breaks missed | Breaks invented |
|---|---|---|---|
| With the list | 125 | 4 | 25 |
| Without it | 116 | 11 | 22 |

So the training prompts carry a list too. In 20% of them it is left out, and in 15% the document's own kind is missing
from it, because a user's list is not always complete.

**F1, the adapter on a test server: works.** The server, on an A10, loaded a small adapter, went to sleep and answered
after waking. On 200 fixed break questions:

- the untrained model gave the same letter 200 of 200 times with adapters switched on, in 16.7 s against 15.6 s;
- the adapter gave the same letter as in the training code 200 of 200 times.

Not checked yet: a new machine waking from the saved snapshot.

Longer written answers from the untrained model were the same 35 of 60 times against the other server. On one server,
asked twice, they were the same 45 of 60 times, so most of the difference is not from the adapters. Before the live
server gets an adapter, the Extract and answer checks have to be run with adapters on.

**F2, the data.** 1,300 GovDocs1 files and 2,200 TABME++ documents, parsed in 19 minutes on four machines: 15,722 pages.
Left out: 65 files that failed to parse (mostly excerpts cut from longer documents), 260 with too little text, 228
unreadable scans, and 1 document that resembled a page of the user's.

- **A giveaway was found and removed.** The lawsuit papers carry stamps whose numbers run on inside a document. That
  told the model the answer on 1,461 of 3,511 page pairs, and the user's files have no such stamps. Now 15 pairs are
  left. In some stacks one running number is stamped across all documents, so that such a number proves nothing.
- The list of kinds in a prompt was written by our own model. The answers never are: they come from where files end.
- 25,364 examples, 40% of them starts, and 1,002 from 135 other files for watching the training.

**F3, the trial: the speed fits, the result failed.** 2,250 tokens a second with everything counted, 21 GB. One pass
over all examples would take about 3 hours, so a run is 700 steps (11,200 examples): about 85 minutes, so that three fit
the limit.

| After 200 steps | Untrained | Trial |
|---|---|---|
| Questions right on the public pages kept aside, of 1,002 | 617 | 919 |
| Page ranges right on the tuning half, of 147 | 125 | 33 |
| Breaks missed / invented there | 4 / 25 | 78 / 0 |

The trial learned "same subject, same document". In its training stacks a new document shared 9% of its words with the
page before it (median), and pages inside a document 30%. In the user's files a new document shares 21-39%: the same
firm, trip or case. **The pages kept aside came from the same stacks, so they hid the fault. Only the tuning half
showed it.**

**Run 1** had the same fault in its data and was stopped at about step 200 of 700.

**The data was rebuilt** (29,862 examples, 49% starts). New neighbours in the stacks, with the answer still known from
how the stack is made:

- *Siblings* (38% of the starts): a document followed by itself with other numbers and dates, like three invoices in a
  row from one firm. Which of the two is the changed one is random, so a changed page says nothing about the answer.
- *Same case* (31%): two different documents, with the names and reference numbers of one written into the other.
- The rest are the nearest document by its words, or any other document.

**Run 2** (this set, stopped at step 400 of 700) got 69 documents right at step 200 and 67 at step 400. It missed breaks
where one running number is stamped on a whole council packet, and between papers of one case.

**The data was changed once more** (29,812 examples, 48% starts): stamps across a whole stack, more of the same case in
neighbouring documents, and no openers from inside a document that could pass for a new one.

**Run 3, the last:** 1,000 steps in 117 minutes. On the public pages kept aside it went from 628 to 918 of 1,002.

| Tuning half, cutoff 0.5, full strength | Untrained | Step 200 | Step 400 | Step 1,000 |
|---|---|---|---|---|
| Documents right, of 147 | 113 | 104 | 59 | 57 |
| Breaks missed / invented | 3 / 27 | 14 / 10 | 52 / 1 | 52 / 2 |

- **The judgement got better while the plain score fell.** Ranking real starts above other pages (1 is perfect) went from
  0.949 untrained to 0.971 at step 400, but all answers slid towards "same document". So the adapter needs a fitted
  cutoff.
- **A weaker adapter is better.** At a quarter of its strength, step 400 ranks at 0.979 and step 1,000 at 0.980. This
  costs nothing when serving.

**F5, cutoff and scores.** The three answers are averaged, then a scale and a shift are fitted. Each bundle is scored
with values fitted on the other eleven. A page starts a document from a probability of 1/3, because a missed break
spoils two documents and an invented one spoils one.

| Version | Page ranges right | Documents right, of 147 | Right among scores of 0.90 or more |
|---|---|---|---|
| **Step 400, quarter strength** | 132 | **120 (81.6%)** | **59 of 61 (96.7%)** |
| Step 400, quarter strength, own weight for the single sheet | 129 | 118 | 68 of 71 (95.8%) |
| Step 1,000, quarter strength | 130 | 117 | 63 of 64 (98.4%) |
| Step 1,000, half strength, averaged with the untrained model | 133 | 118 | 60 of 64 (93.8%) |
| Untrained, fitted the same way | 115 | 103 | 33 of 39 (84.6%) |

- Against the untrained engine as it stands, the best version puts 10 documents right and 3 wrong. With so few
  changes, part of the gain can be chance (sign test: p = 0.09).
- It is the best of many versions compared on the same 147 documents, so 120 is somewhat optimistic.
- **The scores now mean something.** Untrained, no segment reached 0.90. Now 61 of 153 do (40%), and 96.7% of them are
  right. Of the 33 wrong segments, 31 score below 0.90.
- Of the 27 misses, 15 have wrong pages and 12 the wrong category. Board-18 holds 15 of the 27; without it, 110 of 122
  are right (90.2%).
- More steps, other strengths and blends all end at 117 to 120. More of the same training is not expected to help.
- 90 labels of this half are still unchecked. 5 of the 27 misses are in the bundles that hold them.

**In the engine** (`lexer_studio/split/run.py`): step 400 at quarter strength (`r3-400-a8`), which the model server holds
under the name `split-breaks`. Its scale (1.806) and shift (2.185) are fitted on all twelve bundles; with any one bundle
left out, the cut moves only between -1.40 and -1.79. The engine itself gets 119 of 147 right and 64 of 65 among scores
of 0.90 or more. It has seen these bundles while fitting, so this run checks the code and is not a new measurement.

**Serving:** a machine that Modal restarted came back from its saved snapshot with the adapters loaded, which closes the
open point of F1. The Extract and answer checks with adapters on are still to be run before the live server gets one.

**Cost:** $15.54 on Modal's bill up to here, of 30.

## 8. The category question

**Approved 2026-12-24: train the 4B's category question on a larger model's answers, for up to 12 US dollars.** Of the
27 misses in §7, 12 are a wrong category. Qwen3.5-27B, untrained, names 140 of the 147 tuning documents correctly on
their true pages, the 4B 130 (docs/m6-eval.md). The 4B gets a second adapter, so the page breaks stay as they are.

**The data.** Only the public documents of §2, never the user's bundles.

1. The 27B writes for each document what kind it is, and three kinds it could be mistaken for. Documents it describes as
   unreadable scans or fragments are left out: 2,926 remain.
2. Each document gets lists of 2 to 12 categories. About 60% hold its own kind, the others leave it out, because the 4B
   often forces a document into the nearest category instead of saying that none fits.
3. The 27B answers each list with the engine's own prompt, in two orders. A list is kept if both answers are the same
   and each has a probability of at least 0.6.

| Lists answered | 5,932 |
|---|---|
| Left out: the two orders disagree | 498 |
| Left out: an answer below 0.6 | 471 |
| Kept | 4,963 |

A sample of the kept lists was read by eye and the answers were sensible. 581 of them do not follow from how the list
was built, mostly because another category in the list also fits. There the 27B's answer is used. The labels are a
model's answers, so some are wrong; the user's labels are used only for measuring.

Training: 7,938 examples (30% where no category fits), and 294 lists from documents kept aside.

**The run:** 496 steps in 72 minutes, one pass. On the lists kept aside the 4B went from 271 to 289 of 294 answers equal
to the 27B's.

**The tuning half,** with the trained page breaks of §7 and their cutoff fitted on the other eleven bundles:

| Categories from | Documents right, of 147 | Category right on the true pages | "None fits" recognised, of 15 | Right among scores of 0.90 or more |
|---|---|---|---|---|
| Untrained 4B | 120 (81.6%) | 130 | 5 | 59 of 61 (96.7%) |
| **Step 200, full strength** | **125 (85.0%)** | **137** | **11** | **68 of 71 (95.8%)** |
| Step 200, half strength | 124 | 136 | 8 | 69 of 72 (95.8%) |
| Step 200, quarter strength | 122 | 132 | 5 | 68 of 72 (94.4%) |
| Step 400, full strength | 123 | 135 | 9 | 72 of 76 (94.7%) |
| Step 400, half strength | 124 | 136 | 8 | 69 of 72 (95.8%) |
| Step 400, quarter strength | 123 | 134 | 5 | 69 of 73 (94.5%) |
| Step 496, full strength | 123 | 135 | 9 | 72 of 77 (93.5%) |
| Step 496, half strength | 124 | 136 | 8 | 69 of 73 (94.5%) |
| Step 496, quarter strength | 123 | 134 | 5 | 69 of 73 (94.5%) |
| Untrained 27B | 126 (85.7%) | 140 | 9 | 67 of 69 (97.1%) |

- **Step 200 at full strength is on the bar, with nothing to spare.** It puts 7 documents right and 2 wrong against the
  untrained 4B (sign test: p = 0.18).
- It is the best of nine versions on the same 147 documents, and all nine end at 122 to 125, so 125 is
  optimistic. The checking half gave 116 of 170 (68.2%).
- **More steps and other strengths change nothing.** With today's page breaks, perfect categories would give 132. Most
  of what is left are page breaks.

**In the engine** (`lexer_studio/split/run.py`): step 200 at full strength (`k1-200`), which the model server holds under
the name `split-categories`. The engine itself passes the tuning half: 125 of 147 right, and 74 of 76 among scores of
0.90 or more (97.4%), at 0.37 s a page. The cutoff of the page breaks was fitted on these bundles, so this checks the
code and is not a new measurement. Board-18 holds 13 of the 22 misses; without it, 113 of 122 are right (92.6%).

**Serving both adapters:** the A10 has no room for both at once. With `--max-loras 2` the server did not start (0.33 GiB
left for the text being read, 0.35 needed). With `--max-loras 1 --max-cpu-loras 2` it does, and the engine run above
used that: a split asks all its break questions first and then all its category questions, so the adapters rarely change
places. Even so it leaves room for only 1.2 requests of full length at a time. What that does to Extract and answers has
to be measured before the live server gets the adapters.

**Cost:** $8.26 on Modal's bill for this step, of 12, and $24.99 for all of phase 3, of 30.

## Sources

- Fine-tuning a small model for this task: https://arxiv.org/abs/2611.22382
- GovDocs1: https://digitalcorpora.org/corpora/file-corpora/files/ and
  https://huggingface.co/datasets/BEE-spoke-data/govdocs1-pdf-source
- TABME++: https://huggingface.co/datasets/rootsautomation/TABMEpp and https://arxiv.org/abs/2408.11981
- The archive's terms: https://idl.ucsf.edu/help/copyright
- LoRA in vLLM: https://docs.vllm.ai/en/v0.32.0/features/lora/
