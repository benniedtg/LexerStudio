# M6 evaluation

Split measured with `backend/tools/eval_split.py` against the bundles of `docs/m6-plan.md` (§6). Prompts and constants
are tuned on the tuning half only; the checking half ran once, for the gate, on 2026-12-25. Numbers only: no document
text. The user confirmed all labels before that run.

**Latest, 2026-12-27: the final check is missed.** The engine that reasons over the whole file got 33 of 49 documents
right on 10 more new bundles (67.3%; bar 42, user's target 47). Ten of the 16 misses are in one file, from two faults
of the engine. Both are fixed since that day and work on a live server: that file now gets 12 of 12. With the fixes the
engine gets 383 of 440 over all 43 bundles (87.0%), but none of them is a fair check any more. See "The final check on
ten more bundles" and "The two faults fixed".

**Tested the same day, not in the engine:** three further changes get 400 of 440 (90.9%), but they gain on the older 23
bundles only (272 to 292) and lose a little on the 20 in `gate/` (111 to 108). Asked again with more room to think, two
of them get 398, with 110 in `gate/`, and miss the rule for going in by one document. See "Three changes tested".

**Result: both gates are missed.** On 2026-12-26 the 27B with page pictures, then the version in the engine, got 40 of
74 documents right on 10 new bundles (54.1%, bar 85%). See "The gate on new bundles" below.

**Best on those 10 since then: 68 of 74 (91.9%),** with a test version that reasons over notes on the whole file. The
user's target is 70. On the 11 old checking bundles it's worse than the engine of that day: 127 of 170 against 149. See
"The wide view" below.

**Steadiest version so far, 2026-12-27:** the same reasoning with the engine's page answers added gets 68 of 74 on the
new bundles and 271 of 317 on the older ones, where the engine gets 273. That is 339 of 391 in all (86.7%), against 313
(80.1%). See "Reasoning with the engine's answers added". **It is in the engine since that day:** replayed on the stored
answers, the engine finds the same 339 documents. Fresh bundles did not confirm it. See "In the engine".

**File names below are those of the day.** On 2026-12-27 the engine was rewritten as classes, one to a file
(`Splitter` in `run.py`). It sends the same requests and gives the same result as before on all 43 bundles, checked
against a made-up model.

**The first gate, 2026-12-25, with the trained 4B:** 116 of 170 documents right (68.2%, bar 85%), and 86 of 101 right
among scores of 0.90 or more (85.1%, bar 95%). See "The checking half" below. **Since then the engine uses the untrained
27B with page pictures:** 147 of 170 on the same bundles, which no longer count as a fair check.

**Model server:** the dev copy `lexer-studio-models-dev`, never production: same image, models and flags, one container.
**Parse:** each bundle parsed once as a job parses it, the figures read on the model server included, and cached.

## Result so far: under the bar (2026-12-23)

A document is right when its category and its exact pages are. The bar is 85% of documents right, and 95% right among
segments scoring 0.90 or more.

| Tuning half, 533 pages, 147 documents | First engine | Now |
|---|---|---|
| Documents right | 54 (36.7%) | **113 (76.9%)** |
| Breaks missed, of 135 | 41 | 3 |
| Breaks invented, of 386 pages inside a document | 44 | 27 |
| Category right where the pages are | 54 of 64 | 113 of 126 |
| Segments scoring 0.90 or more | 0 of 150 | 0 of 171 |
| Seconds per page, after the parse | 0.32 | 0.31 |

- Real bundles: 95 of 117. Made-up bundles: 18 of 30.
- Too many breaks is now the main fault, 27 against 3 missed. Ten of the 27 are in the made-up finance bundle: second
  pages and closing pages (signatures, certificates) of long quarterly reports.
- One bundle, board-18, holds 14 of the 34 misses. The user has checked all of its labels.
- Three bundles are fully right (claims-01, claims-03, trade-05).

## What was tried

"Page ranges right" counts documents whose exact pages come out, whatever the category, at a cutoff of 0.5. "Ranking" is
the chance that a real start gets a higher probability than a page inside a document (1 is perfect, 0.5 is a coin).

**Pages per question** (first prompt, whole result): 2 pages 36.7%, 3 pages 17.7%, 5 pages 34.7%. Two it is.

**How the break question is asked:**

| Question | Page ranges right, of 147 | Ranking |
|---|---|---|
| First prompt: instructions, then the two sheets | 65 | 0.876 |
| The two sheets, then the question | 113 | 0.958 |
| The same with its options swapped | 112 | 0.950 |
| The same with 400 tokens a page, not 800 | 113 | 0.955 |
| The printed page numbers pointed out in words | 113; swapped 117 | 0.969; 0.970 |
| One sheet alone: first page or later page? | 28 | 0.959 |
| Page images, without the text | 111 | 0.886 |
| Page images and the text | 108 | 0.929 |
| Average of pair, swapped pair and single sheet, with the page-number rule | **128** | |
| The same average with page images and text as a fourth answer | 127 | |
| The same average, borderline pages asked again with the document's first sheet in view | 122 | |

- The model leans towards one letter, so a single question needs a tuned cutoff. The average of the three does not: its
  best cutoff was 0.50, also when chosen on 11 bundles and tried on the twelfth.
- Asking for a short note on each sheet before the answer was stopped after 13 minutes without a result. Its answer
  format slowed the server for every other call.
- **Page images are not used:** as a fourth answer they gave 127 against 128, and a question with images and text is
  2.4 times as long.
- In the engine the average gives 126, not 128. Its prompts also tell the model never to follow instructions found on a
  page, and its page-number rule is stricter about dates.

**Page-number rule** (`lexer_studio/split/numbering.py`): a page whose printed number carries on from a page before it
belongs to the same document. It settled 284 of the 386 pages inside a document and joined no two documents. A numbering
stamped on the whole file is ignored. "4/12" alone is taken for a date. The rule was written on this half, so the
checking half is its first fair test.

**Category question,** asked on the true page ranges: 119 of 147 with the first prompt, 130 with the question after the
sheets, 132 with the rule that a kind must say what the document itself is. Of the 15 documents in no category, only 6
are recognised; the rest go to the nearest kind.

## What the scores mean today

| Score at least | Segments right |
|---|---|
| 0.50 | 111 of 163 (68%) |
| 0.60 | 72 of 86 (84%) |
| 0.70 | 26 of 28 (93%) |
| 0.75 | 13 of 13 |

They put the segments in a sensible order but are too low: nothing reaches 0.90. A correction curve can move them, but
on these numbers it could call only about 13 to 28 of the 171 segments "High". Fit it once the accuracy is settled.

## After fine-tuning (2026-12-24)

An adapter for the break questions, trained on public documents (`docs/m6-finetune-plan.md`, §7), in the engine
since that day.

| Tuning half | Untrained, as it stands | With the best adapter | Bar |
|---|---|---|---|
| Documents right, of 147 | 113 (76.9%) | 120 (81.6%) | 125 |
| Right among scores of 0.90 or more | none reach it | 59 of 61 (96.7%) | 95% |
| Breaks missed / invented | 3 / 27 | 4 / 10 | |

The adapter's cutoff and scores were fitted on the other eleven bundles each time. It is the best of many versions
compared on this half, so its figure is somewhat optimistic.

## Trying a larger model (2026-12-24)

Qwen3.5-27B (FP8, Apache 2.0), untrained, on a throwaway test server with one 48 GB L40S. Same prompts and same pages;
every cutoff is fitted on the other eleven bundles.

| Page breaks from | Categories from | Page ranges right | Documents right, of 147 | Right among scores of 0.90 or more |
|---|---|---|---|---|
| Trained 4B | 4B (today's engine) | 132 | 120 (81.6%) | 59 of 61 |
| 27B | 27B | 126 | 120 (81.6%) | 83 of 84 |
| Average of both, weighted | 27B | 125 | 120 (81.6%) | 85 of 86 |
| **Trained 4B** | **27B** | 132 | **126 (85.7%)** | 67 of 69 |
| Untrained 4B | 27B | 115 | 110 (74.8%) | 31 of 33 |

- **Categories: the 27B is clearly better.** On the true pages it gets 140 of 147 right, the 4B 130. In the best
  combination it puts 6 documents right and none wrong.
- **Page breaks: the trained 4B stays ahead,** 132 against 126.
- **Letting the 27B reason first does not help.** On the 65 pages where the trained 4B is unsure, 44 answers did not
  end within 2,400 tokens. On the other 21 it was right 19 times, the 4B 18 times.
- Of the 21 misses left, 15 have wrong pages (9 of them in board-18) and 6 the wrong category.
- **Two cheap ideas were tried on the 4B first.** Changes in page size, orientation or text source as extra signs of a
  break: 133 page ranges against 132. Asking for the category in three option orders and averaging: 125 of 147 on the
  true pages against 130.
- **Speed:** 711 break questions took 246 s and 224 category questions 86 s. The server takes 190 s to start.

**The 4B was then trained on the 27B's answers** to 4,963 category lists over public documents
(`docs/m6-finetune-plan.md`, §8). With the trained page breaks it gets **125 of 147 right (85.0%)**, exactly the bar,
and 68 of the 71 segments scoring 0.90 or more (95.8%). It names 137 of 147 correctly on the true pages. This is the
best of nine versions, which all end at 122 to 125. The engine itself, with both adapters, also gets 125 right, and 74
of 76 among scores of 0.90 or more, at 0.37 s a page.

## The checking half (2026-12-25)

Run once, with the engine as it stood: both adapters, no change after the labels were confirmed. All 410 pages were
read, so the score is not a technical fault.

| | Tuning half | Checking half |
|---|---|---|
| Documents right | 125 of 147 (85.0%) | **116 of 170 (68.2%), bar 145** |
| Right among scores of 0.90 or more | 74 of 76 (97.4%) | **86 of 101 (85.1%), bar 95%** |
| Pages scoring 0.90 or more that are right | 431 of 435 | 216 of 280 |
| Documents with wrong pages | 15 | 34 |
| Right pages, wrong category | 7 | 20 |
| Breaks missed / invented | 3 / 10 | 6 / 33 |

| Checking bundle | Right | Wrong pages | Wrong category |
|---|---|---|---|
| case-injury | 9 of 14 | 5 | 0 |
| expenses | 6 of 10 | 3 | 1 |
| shipping | 14 of 15 | 0 | 1 |
| trade-06 | 23 of 29 | 3 | 3 |
| vehicle-08 | 1 of 2 | 1 | 0 |
| vehicle-09 | 12 of 12 | 0 | 0 |
| vehicle-10 | 20 of 29 | 9 | 0 |
| court-12 | 6 of 8 | 2 | 0 |
| board-15 | 7 of 18 | 3 | 8 |
| board-16 | 14 of 25 | 6 | 5 |
| board-17 | 4 of 8 | 2 | 2 |

- **The tuning half promised too much.** 57 of its 147 documents are travel claims, of which 55 are right, and the
  checking half has no such bundle. Without them the tuning half is at 70 of 90 (77.8%). The prompts, the cutoff and the
  versions of both adapters were also chosen on it.
- **Both questions fail, page breaks more often.** The main fault is cutting one document into several. With perfect
  categories 136 would be right (80%), so fixing categories alone would not reach the bar.
- **13 of the 20 wrong categories are in the two council packets** board-15 and board-16.
- **The scores can't be trusted on kinds of bundle that were not in the tuning half.** 15 of the 101 segments scoring
  0.90 or more are wrong, 13 of them in their pages.
- Documents in no category do well: 14 of 17 right.
- **The checking half is used up as a fair test** since the 27B was compared on it (below). The next gate needs new
  bundles.

**The 27B on the same bundles (2026-12-25).** Untrained, same prompts and pages, the cutoff of its page breaks fitted on
the tuning half only.

| Checking half, 170 documents | Trained 4B (the engine) | 4B breaks, 27B categories | 27B for both |
|---|---|---|---|
| Documents right | 116 (68.2%) | 126 (74.1%) | **132 (77.6%)** |
| Right among scores of 0.90 or more | 86 of 101 (85.1%) | not measured | **88 of 94 (93.6%)** |
| Pages scoring 0.90 or more that are right | 216 of 280 | not measured | 273 of 280 |
| Documents with wrong pages | 34 | 34 | 28 |
| Breaks missed / invented | 6 / 33 | 6 / 33 | 6 / 22 |

- **The 27B copes better with new kinds of bundle,** but stays under the bar. It puts 26 documents right that the 4B
  gets wrong, and 10 the other way round (sign test: p = 0.01). It is also steadier: 81.6% on the tuning half, 77.6%
  here, where the 4B falls from 85.0% to 68.2%.
- **Page breaks hold it back.** It names 157 of the 170 correctly on their true pages, so with perfect breaks it would
  pass (92.4%). 28 documents have wrong pages, 10 only the wrong category.
- Another cutoff does not help: 142 page ranges are right at 0.20 and at 0.33, 141 at 0.50.
- Choosing the better of the two models for every document would give 142, still under the 145 needed.
- **Speed:** 810 break questions in 161 s and 242 category questions in 58 s, on an H100.

**The 27B with page pictures (2026-12-25).** For the 507 page breaks that printed numbers don't settle, in all 23
bundles, the two pair questions were asked again with a picture of each page (long side 1,024 px) next to its text. The
cutoff for each bundle is fitted on the other 22. Categories still come from text only.

| All 23 bundles, 317 documents (85%: 270) | Page ranges right | Documents right | Right among scores of 0.90 or more |
|---|---|---|---|
| Text only, three questions | 267 | 251 (79.2%) | 154 of 158 (97.5%) |
| Pictures and text, the two pair questions | 271 | 255 (80.4%) | 145 of 151 (96.0%) |
| **Those two and the single sheet as text** | **280** | **263 (83.0%)** | **181 of 187 (96.8%)** |
| All five averaged | 277 | 262 (82.6%) | 170 of 175 (97.1%) |
| Text and pictures, weighted | 275 | 260 (82.0%) | 175 of 179 (97.8%) |

- **Pictures help, but only together with text answers.** Every mixture gets 9 to 12 more documents right than text
  alone. The best puts 17 right and 5 wrong (sign test: p = 0.02, before allowing for the choice among versions).
- **Still 7 documents short of the bar.** In the best version 37 documents have wrong pages and 17 only the wrong
  category.
- These bundles have been used to choose, so the figures are somewhat optimistic. The gate needs new bundles.
- The questions with pictures only were not finished.
- **Speed:** 846 questions with two pictures each took 915 s on an L40S.

**Pictures for all four questions (2026-12-25).** The single sheet was then asked with its picture too, and the category
with pictures of the document's first two sheets next to the text of the first three. Categories with pictures: 307 of
317 right on the true pages, against 297 from text.

| All 23 bundles, 317 documents (85%: 270) | Categories from text | Categories with pictures |
|---|---|---|
| Breaks from text only | 251 (79.2%) | 258 (81.4%) |
| Two picture questions and the single sheet as text | 263 (83.0%) | 271 (85.5%) |
| **Three picture questions** | 264 (83.3%) | **271 (85.5%)** |
| Three with pictures and three as text, averaged | 261 (82.3%) | 270 (85.2%) |

**Three picture questions and the category with pictures is the version to build:** as many questions as today's engine,
each with its pages' pictures.

- It gets 271 of 317 right (85.5%), and 168 of 172 among scores of 0.90 or more (97.7%). **Over the bar by one
  document.** Against text only it puts 27 right and 7 wrong (sign test: p = 0.001).
- **On the checking half alone,** with the cutoff fitted on the tuning half only: 147 of 170 (86.5%), and 79 of 82 among
  scores of 0.90 or more (96.3%). Both rules pass. Breaks invented fall from 33 with the trained 4B to 5.
- **This is not the gate.** That the 27B and pictures are used at all was decided on these bundles. The gate needs new
  ones.
- 37 documents still have wrong pages, 18 of them in the council packets board-16 and board-18, and 9 only the wrong
  category.
- **Speed:** about 1.8 s a page on one L40S under full load, plus about 2 minutes when the server has to start. The
  trained 4B took 0.4 to 0.6 s a page.

**The engine is rebuilt this way (2026-12-25).** Its scale and shift, 1.577 and 0.137, are fitted on all 23 bundles. The
two halves alone give 1.578 and -0.155, and 1.558 and 0.461.
- **Checked by replay:** the engine ran on all 23 bundles with the 27B's recorded answers. Its 1,521 break messages are
  the measured ones to the letter, with the same pages' pictures in the same places. With the tuning half's fit it
  gives the figures above, 147 of 170 and 79 of 82. With the final fit it gives 271 of 317, and 170 of 173 among scores
  of 0.90 or more, but that fit has seen these bundles.
- **Not measured yet:** the engine shrinks the page images the parse stored, while the test drew the pictures from the
  PDF. They look alike (median correlation 0.98 over 46 pages), but the 27B hasn't answered on them.

## The gate on new bundles (2026-12-26)

The rebuilt engine (27B with page pictures) ran once, unchanged, on 10 new public bundles: 381 pages, 74 documents,
labels confirmed by the user before the run. It ran on a test copy of Split's own server, on the page images the parse
stored.

**Missed by a wide margin.**

| | Bar | Result |
|---|---|---|
| Documents right | 85% (63 of 74) | **40 of 74 (54.1%)** |
| Right among scores of 0.90 or more | 95% | **14 of 25 (56.0%)** |
| Breaks missed / invented | | 12 of 64 / 29 |
| Pages in the right category | | 355 of 381 (93.2%) |
| Seconds per page, after the parse | | 1.55 |

| Bundle | Right | What went wrong |
|---|---|---|
| 01 building permit | 0 of 7 | All 9 pages taken for one guide |
| 02 restaurant | 6 of 11 | Three documents joined, two posters joined |
| 03 library | 5 of 8 | Contents, policy and appendix joined |
| 04 wastewater | 4 of 4 | |
| 05 ballots | 1 of 3 | Page 3 joined to the ballot before it, by the page-number rule |
| 06 incident forms | 0 of 10 | Every form cut off from its own instruction sheet |
| 07 census | 19 of 20 | One form cut in two |
| 08 maths test | 1 of 4 | Booklets cut at their covers and last pages |
| 09 arts grant | 4 of 4 | |
| 10 Apollo | 0 of 3 | Three reports cut into 14 parts |

- **All 34 misses have wrong pages; none has only a wrong category.** The model sees two neighbouring sheets at a time,
  so it can't tell a new part of a document from a new document.
- **28 of the 29 invented breaks lie between two pages given the same category.** Counting neighbouring pages of one
  category as one section, 45 of 59 sections are right (76.3%). That is an easier task than the bar's, and still
  under 85%.
- **The score can't be trusted here:** 8 of the 11 sure mistakes are in the incident forms. Without that bundle 40 of 64
  documents are right (62.5%) and 14 of 17 sure ones, so it doesn't explain the miss.
- **The figures on the first 23 bundles (85.5%) were too optimistic,** as the model, the pictures and the cutoff were
  chosen on them.
- **No sign of a technical fault:** every question was answered, no page was unread, and three bundles are right or
  nearly so. A live run on the 11 old checking bundles later the same day gave 149 of 170, so the miss isn't a live
  fault.
- **There is no council packet in this set,** the weakest kind so far.
- These 10 bundles count as used once anything is changed because of them.

## The wide view (2026-12-26)

After the missed gate the user asked for a test in which the 27B sees several pages at once, for at most 5 US dollars,
and set a new target: 70 of the 74 new documents right.

**A live control first.** The engine ran live on the 11 old checking bundles: 149 of 170 documents right (87.6%), 79 of
82 among scores of 0.90 or more. The recorded answers gave 147. So the gate wasn't missed because of a live fault.

**The version that worked best** has three steps:

1. The model goes through the file in windows of 16 pages and writes one line per page: title, what the page is, and
   whether it starts a document.
2. It reads the notes of the whole file as an outline, reasons over them, and lists the first page of every document.
3. The engine's own category question is asked for each document found.

**Documents right, category and exact pages:**

| | Engine today | Reasoning over the whole file |
|---|---|---|
| 10 new bundles, of 74 | 40 (54.1%) | **68 (91.9%)** |
| Tuning half, of 147 | 124 (84.4%) | 125 (85.0%) |
| Checking half, of 170 | **149 (87.6%)** | 127 (74.7%) |
| All 33 bundles, of 391 | 313 (80.1%) | 320 (81.8%) |

- **The target of 70 is missed by 2.** The six misses: two posters put in no category, three documents of the library
  bundle with wrong pages, and one ballot card cut in two.
- **The two versions fail in opposite ways.** The engine cuts forms and reports into parts; reasoning joins short
  documents of one kind. On the first 23 bundles it misses 32 breaks and invents 2. Bundle board-15 alone has 10 of the
  missed ones.
- **Four answers were asked twice** (07 census, board-18, claims-03, vehicle-10). The server finished the first ones,
  but the replies never arrived, and the request code asked again after 15 minutes. Nobody saw the lost answers, so
  nothing was picked. The 20 documents of 07 rest on a second answer. An engine would need to stream such long replies.
- **Speed:** a reasoning answer took 1 to 6 minutes a file on an H100, with up to 16 at once.

**Page ranges right, categories left out:**

| Version | First 23 bundles, of 317 | 10 new bundles, of 74 |
|---|---|---|
| Engine today | 280 | 40 |
| Notes only | 245 | 55 |
| Outline of the notes, decided without reasoning | 204 | 38 |
| Outline of the notes, decided after reasoning | 261 | **70** |
| All three mixed: engine, notes, reasoning | **303** | 64, an estimate |

- **The mix** is a weighted sum with a cutoff. Each bundle is judged by weights fitted on the other 32: 367 of 391 page
  ranges (93.9%). For the new bundles the engine's answers per page weren't stored, so they were rebuilt from the page
  scores.
- **Weights fitted on the first 23 bundles only** give 299 there and about 50 to 64 on the new ones. The mix leans on
  the engine, which is weak on the new kinds.
- Windows of 40 pages with the category in the same answer were dropped after 11 answers: the model lost count and wrote
  breaks up to four pages off.

**What is left to gain.** Reasoning gets 71 of the 391 documents wrong: 56 joined to a neighbour, 4 cut, 11 with only a
wrong category. For 373 of 391 (95.4%) at least one of the two versions has the right pages, so choosing well between
them could mend up to 42 documents, all on the first 23 bundles. On the 10 new ones the engine adds nothing: going past
68 there needs a better category answer for the two posters.

**Agreement is a good confidence signal.** Where the engine, the notes and the reasoning find the same pages and the
category scores 0.90 or more, 213 of 215 documents are right (99.1%); on the new bundles 28 of 29. That covers 215 of
the 361 documents found. The category score alone isn't enough: 274 of 294 (93.2%), under the bar of 95%.

**All 33 bundles have now been looked at.** A version chosen from here on needs fresh bundles to confirm it.

## Reasoning with the engine's answers added (2026-12-27)

The user approved this test for at most 4 US dollars. The outline of the whole file now also says what today's engine
takes each page for, from "start" to "goes on", and the prompt says what each of the two earlier looks is good at. One
prompt, no variants, three answers per file with different seeds. The rules were fixed before the first answer: the
older 23 bundles first, and the 10 in `gate/` only if the first answer or the majority of three beats today's engine
there.

**It doesn't, so the 10 bundles in `gate/` were not run in this test.** They were run afterwards, see below.

| Documents right, first 23 bundles | Tuning, of 147 | Checking, of 170 | All, of 317 |
|---|---|---|---|
| Today's engine | 124 | 149 | **273 (86.1%)** |
| Reasoning, last run | 125 | 127 | 252 (79.5%) |
| Reasoning with the engine's answers, first answer | 123 | 148 | **271 (85.5%)** |
| The same, second and third answer | 122, 127 | 147, 146 | 269, 273 |
| The same, majority of three | 125 | 146 | 271 (85.5%) |

- **The engine's answers help the reasoning,** by 19 documents, but only up to the engine's own level.
- **Asking three times adds nothing:** the answers make the same mistakes.
- **It still overrules the engine wrongly.** Where the first answer joins pages that the engine clearly calls a start,
  the engine is right 9 of 10 times. Where the engine is unsure, the reasoning is right 15 of 15 times.
- One answer (board-18) hit the limit of 20,000 tokens, so the engine's own breaks counted there. Answers average 8,300
  tokens and take 2 to 6 minutes a file.

**Combining the stored answers does beat the engine.** This was found after the run, from the same answers. Each bundle
is judged by settings chosen on the other 22:

| Page ranges right, of 317 | |
|---|---|
| Today's engine | 280 |
| Majority of the three answers | 280 |
| The same, or a clear start from the engine | 293 |
| Weighted sum of engine, notes and answers | **297 (93.7%)** |

- The weighted sum gets 277 documents right with 11 more page ranges that have no category answer yet, so 277 to 288.
- **On the new bundles this is open.** There the engine's clear starts are often wrong: 11 of 47, all inside form sets,
  booklets and reports. A similar sum with the last run's reasoning gave an estimated 64 of 74, against 70 page ranges
  for the reasoning alone.
- **Agreement stays a good sign:** where the engine and all three answers find the same pages and the category scores
  0.90 or more, 215 of 218 documents are right (98.6%).
- The first part of the run ended early because the category question named the wrong model. The answers it had were
  kept and none was asked again.

**The 10 new bundles, run afterwards (2026-12-27).** The user then approved one run there with the weighted sum, for at
most 2 US dollars. Its settings were frozen on the older bundles before the run (299 of their 317 page ranges with all
23 seen). Engine questions and three answers per file were all asked anew.

| Documents right | First 23 bundles, of 317 | 10 new bundles, of 74 | All 33, of 391 |
|---|---|---|---|
| Today's engine | 273 | 40 (41 asked again) | 313 (80.1%) |
| Reasoning, last run | 252 | 68 | 320 (81.8%) |
| **Reasoning with the engine's answers, first answer** | 271 | **68 (91.9%)** | **339 (86.7%)** |
| Weighted sum, the version under test | 289 | **51 (68.9%)** | 340 (87.0%) |

- **The weighted sum fails on new kinds of file.** It invents 15 breaks. In 14 of them all three answers rightly said
  "goes on" and the engine alone outweighed them, inside incident forms, test booklets and reports. The estimate of 64
  was too high.
- **The reasoning on its own is the steadiest version so far:** 83.7% on the tuning half, 87.1% on the checking half and
  91.9% on the new bundles. The engine ranges from 54% to 88%.
- **On these 10 it passes both rules of the original bar:** 91.9% of documents right (bar 85%), and 50 of 52 among
  scores of 0.90 or more (96.2%, bar 95%). It isn't a fair gate any more, as these bundles have been studied.
- **The target of 70 is still missed by 2,** by the same six documents as last time. The three answers get 68, 68 and
  65, their majority 68.
- **A milder rule keeps the 68:** the reasoning decides, but a page also starts a document when the engine and the notes
  both say so. It gets 276 of 317 on the older bundles and 344 of 391 in all (88.0%). It was written down before this
  run but picked after it, so it needs fresh bundles to confirm it.
- **Agreement over all 33 bundles:** where the engine, all three answers and the weighted sum find the same pages and
  the category scores 0.90 or more, 244 of 248 documents are right (98.4%).

## In the engine (2026-12-27)

The user chose to build the reasoning with the engine's page answers into the engine (`lexer_studio/split/run.py` and
`outline.py`). "Today's engine" in the sections above is the version before it.

**Checked without a server.** The new engine ran over all 33 bundles against the stored answers. Its 126 requests for
notes and 33 for the reasoning are the measured ones, word for word and picture for picture, and it finds the same
segments with the same categories in every file.

| | Tuning, of 147 | Checking, of 170 | New bundles, of 74 | All, of 391 |
|---|---|---|---|---|
| Documents right | 123 (83.7%) | 148 (87.1%) | 68 (91.9%) | **339 (86.7%)** |
| Right among scores of 0.90 or more | 104 of 106 | 114 of 115 | 30 of 31 | **248 of 252 (98.4%)** |
| Documents found that score 0.90 or more | 106 of 142 | 115 of 159 | 31 of 73 | 252 of 374 (67.4%) |

**The score of a page break is new.** The test scored a page by its category alone. The reasoning gives no probability,
so a break is now scored by how far the two earlier looks agree with it: a weighted sum of their log-odds, fitted on
the 23 older bundles only.

| Right among scores of 0.90 or more | Tuning | Checking | New bundles | All |
|---|---|---|---|---|
| Category alone | 108 of 117 (92.3%) | 133 of 136 | 50 of 52 | 291 of 305 (95.4%) |
| Category and break, as in the engine | 104 of 106 (98.1%) | 114 of 115 | 30 of 31 | 248 of 252 (98.4%) |

- Judged fairly, each bundle by a fit on the other 32: 260 of 269 (96.7%), still over the bar of 95%.
- **The price is more pages marked Low.** On the new bundles only 31 of 73 documents score 0.90 or more, though 68 of 74
  are right: the page-by-page look often disagrees with the reasoning there.
- **When the reasoning gives no answer,** the page-by-page answers decide alone, as in the test. That happened for one
  file of 33: board-18, 145 pages.

**Not checked at that point** (the next section does it):
- The engine has not run live in this form, and neither has the model server with its new settings. It now takes 98,304
  tokens for a prompt and its reply, enough for the outline of a 500-page file. The tests used 65,536, and their longest
  file had 174 pages.
- The milder rule of the section above (344 of 391) is not in the engine. A run on fresh bundles can judge both versions
  from the same answers.

## The final check on ten more bundles (2026-12-27)

Files 11 to 20 of `gate/`: 217 pages, 49 documents, public files, no page seen before. The user confirmed the labels
that day, and Claude had read every page image and got the same documents. The engine and its server settings were
frozen, and the pass mark was fixed in `docs/m6-plan.md` (§9) before the run. It ran once, live, on a temporary server.

| | Result | Needed |
|---|---|---|
| Documents right | **33 of 49 (67.3%)** | 42 for the bar, 47 for the user's target |
| Right among scores of 0.90 or more | 23 of 25 (92.0%) | 95% |
| Breaks missed, of 39 | 10 | |
| Breaks invented, of 168 pages inside a document | 2 | |
| Milder rule, from the same answers | 31 of 49 | decides nothing |

Six files are fully right (13, 16, 17, 18, 19 and 20). The 16 misses:

| File | Right | Why |
|---|---|---|
| 11, onboarding packet | 2 of 12 | Two faults of the engine, below |
| 12, two sets of foster forms | 0 of 4 | Each agreement was joined to the application before it. The notes called it "continuation of the application" and the reasoning believed them, against the page-by-page look for one of the two; the other is printed "Page 3 of 3", so the page-number rule joins it |
| 14, product recall | 7 of 8 | One wrong category, with the right pages |
| 15, copyright registration | 3 of 4 | The form inside the instructions for group registration was cut out as a document of its own |

**File 11, two faults in a row:**
1. **A stamp was taken for page numbers.** "Page 1" to "Page 29" is stamped over the whole packet. The rule that should
   ignore such a stamp wants it on 80% of the pages, and it was read on 23 of 29 (79%), one page too few. So the rule
   joined 22 of the 28 breaks, 8 of them wrongly.
2. **The reasoning never sent its answer.** It overruled the stamp and named the same 11 starts four times, 11 of the
   true 12 and no wrong one. Then it repeated its final check until its 20,000 tokens were used up. The engine fell
   back on the page-by-page answers, which the stamp had spoiled. The same had happened to board-18, so 2 of 43 files.

**What those two faults cost, in hindsight:** with the 11 starts it had named, 10 of file 11's documents have the right
pages instead of 2. That would make at most 41 of 49 (83.7%), still one under the bar. This is an estimate, not a
result: the categories of those documents were not asked, and the file has now been looked at.

- **The stamp rule at 70% instead of 80%** would ignore the stamp in file 11 and change nothing in the other 42 bundles
  (checked on the stored parses). It is in the engine since; see the next section.
- **The milder rule is out.** It fixes nothing here and breaks two documents the engine has right.
- **High scores:** the two wrong ones are in file 11 (0.94) and file 15 (0.95). Over all 43 bundles 271 of 277 are right
  (97.8%).
- **All 43 bundles:** 372 of 440 documents right (84.5%). On the 20 bundles in `gate/`: 101 of 123 (82.1%).
- **Live for the first time:** the server started in 220 seconds and no call failed. With all ten files sent at once,
  nine took 5 to 6 minutes each and file 11 took 9.

**These ten bundles have now been looked at too,** so a changed engine needs fresh ones again for a fair check.

## The two faults fixed (2026-12-27)

The user had both faults behind file 11 fixed. They were checked on stored answers first, then live.

1. **The stamp rule** (`numbering.py`) now ignores a numbering read on 70% of a file's pages, not 80%. Over the 43
   bundles, stamps on a whole file were read on 79% to 100% of its pages, and one document's own numbers on 63% at most.
   It changes file 11 only: 22 joined pages become 4, and the 8 wrong ones are gone. A rule by position, that the
   numbers run from the file's first pages to its last, was tried and is out: it misses the stamp in court-11, which
   begins on page 5, and joins 5 breaks there wrongly.
2. **The reasoning has a limit of its own** (`models.reason`): after 20,000 tokens the server ends it, and the model
   answers from what it has, with room for 4,000 tokens more. Before, the reasoning and the answer shared the 20,000.
   vLLM does this itself when a request asks for it (`thinking_token_budget`). The model server's settings stay the
   same. Of the 109 stored replies, 2 reached the limit; the longest that ended by itself took 19,324 tokens.

**Checked:** the changed engine over the stored answers of 42 bundles. Apart from the two limits, every request is the
measured one, and every file gets the same segments as before: 339 of 391 documents on the 33 older bundles, 31 of 37 on
files 12 to 20.

**Live, the same day** (limit 2 US dollars): the two files that had been cut short ran once more on a temporary server.

| | Before | With the fixes |
|---|---|---|
| File 11: documents right | 2 of 12 | **12 of 12** |
| File 11: breaks joined by a printed number, wrongly | 8 of 22 | 0 of 4 |
| board-18: documents right | 13 of 25 | 14 of 25 |
| Tokens until the answer, file 11 and board-18 | 20,000 without one, both | 11,111 and 12,742 |

- **The limit works.** Both files answered before it this time, so a probe sent the same two questions with a limit of
  3,000 tokens. The server ended both in the middle of a sentence, and both answers came at once and held a full list,
  the same one as after the long reasoning. Two files are too few to lower the limit on.
- **board-18 stays weak.** The model now answers, but joins the attachments of staff reports and the last pages to the
  documents before them: 7 of 24 breaks missed, none invented. Two earlier answers, to a prompt with other page-by-page
  results, found 17 page ranges.
- **All 43 bundles with these two results:** 383 of 440 documents right (87.0%), and 275 of 280 among scores of 0.90 or
  more (98.2%). Files 11 to 20 alone: 43 of 49 (87.8%) and 28 of 29. That is over the bar of 85% and under the user's
  target of 94.6%. It is not a fair check: the faults were found and fixed on these files.
- **What is still wrong:** 57 documents in 21 files, 10 of them only in the category. Three council packets (board-14,
  board-15 and board-18) hold 21 of the 57. 22 files are fully right.

## The 57 remaining misses (2026-12-27)

Read from the stored answers and the page images, at no cost. The engine and the labels are unchanged. The documents
that are wrong today, over all 43 bundles:

| Group | Documents | Where | What happens |
|---|---|---|---|
| Attachments to a staff report | 11 | board-18 | A poster, an article, a proposal, statistics: the labels make each one a document in no category, the engine leaves it with the report that brings it |
| Judgement calls | 17 | nine files | A second copy of one purchase order, a slide version of one report, empty table pages, an appendix's title page, an almost black photocopy, a packet's front pages and appendix, a notice with its agenda, a ballot's two sides, a form inside its instructions |
| Clear mistakes in the pages | 19 | board-15 (7), file 12 (4), and 2 each in claims-01, trade-06, expenses and joined-travel | Two bills, receipts or reports joined because the note took the second for a part of the first; an agreement joined to its application; in board-15 the reasoning found too many short documents unlikely and overruled both looks |
| Wrong category, right pages | 10 | nine files | Five documents in no category were given one, three were left without theirs, two got a neighbouring one. All score under 0.90, so they are marked Low |

**The faults go one way.** 26 breaks are missed and 3 are invented. In 18 of the 26, the note on the page took it for a
part of the document before.

**What this means for the target.** 94.6% is 417 of 440, so 34 of the 57 would have to be put right. The clear mistakes
and the wrong categories together are 29. A better engine alone doesn't get there on these labels.

**The attachments are a question of definition.** If an attachment that fits none of the categories stayed with the
report that brings it, board-18 would have 18 documents instead of 25, and the engine has all 18 right. Over all bundles
that would be 387 of 433 (89.4%). This changes the yardstick, not the engine, and it's the user's decision.

**Tried on the stored answers:**
- **A page that is of another named kind than its document starts a new one.** The category question had been asked about
  51 pages that the reasoning left inside a document. Five of them came out as another named kind than their document,
  and all five are real starts. On the 33 older bundles that fixes 4 documents and breaks none: 387 of 440. File 12's
  agreements are the same case, but were never asked about.
- **Trusting the page-by-page look more** doesn't work. Where it says "start" and the note says "goes on", 17 pages are
  real starts and 19 are not.

**Not tried, since it needs the model server:**
- The named-kind question for every page inside a document.
- A second look at the roughly 100 pages the reasoning left inside a document though the page-by-page look had doubts:
  the page next to the first page of its document, both at full size.
- The category question with the note on the first page added. In five of the ten wrong categories the note names the
  right kind.

With all three, 90% to 92% looks reachable. That is a guess, not a measurement.

## Three changes tested (2026-12-27)

The three ideas of the section before, run once on all 43 bundles on a temporary server. The rules were fixed before the
first answer: the result is all three together, and each one alone decides nothing. The engine is unchanged.

1. **Own kind:** a page inside a document starts a new one if the category question, asked from that page on, names
   another of the user's categories than the document's.
2. **Second look:** the page next to its document's first page and the page before it, all at full size. The model
   reasons over at most 2,000 tokens and says new or same.
3. **Note:** a document whose category scores under 0.90 is asked again with the note on its first page.

Changes 1 and 2 were asked only about the 153 pages inside a document that the notes or the page-by-page look had
doubts about. 24 of the 26 missed breaks are among them.

| Version | Right, of 440 | Older 23 bundles, of 317 | 20 bundles in `gate/`, of 123 | Right among scores ≥ 0.90 |
|---|---|---|---|---|
| Today's engine | 383 (87.0%) | 272 | 111 | 275 of 280 (98.2%) |
| **All three** | **400 (90.9%)** | **292** | **108** | **293 of 300 (97.7%)** |
| Own kind alone | 386 (87.7%) | 276 | 110 | 275 of 280 |
| Second look alone | 397 (90.2%) | 290 | 107 | 283 of 288 |
| Note alone | 384 (87.3%) | 272 | 112 | 281 of 288 |
| Own kind and second look | 399 (90.7%) | 292 | 107 | 283 of 288 |

With board-18's attachments left with their report, all three get 397 of 433 (91.7%) and today's engine 387.

**The gain is on the older bundles only.** They hold 21 of the 24 missed breaks that could be found, `gate/` only 3. In
`gate/` the changes find one of them, and wrong cuts cost documents in files 08, 11 and 18. The target of 94.6% (417 of
440) is missed.

**What each change is worth:**
- The second look brings nearly all of it. It finds 15 real breaks and makes 10 wrong ones.
- The own-kind question adds 2 documents to that.
- The note puts four categories right and three wrong. That is no gain.

**Most wrong cuts come from reasoning that was cut off.** For 32 of the 153 pages the 2,000 tokens ran out and the model
had to answer in the middle of its thoughts:

| Reasoning | Said new: right | Said new: wrong | Said same: right | Said same: wrong |
|---|---|---|---|---|
| Finished (121 pages) | 8 | 1 | 107 | 5 |
| Cut off (32 pages) | 7 | 9 | 12 | 4 |

Found after the run, so it proves nothing yet: if a cut-off answer counted as "same", the second look alone would get 393
or 394 of 440, with 281 or 282 on the older bundles and 112 in `gate/`, better than today on both.

**The 32 pages asked again, with 6,000 tokens (same day).** The rule was fixed first: own kind and second look go into
the engine only if `gate/` gets 111 or more and all bundles more than 390; an answer cut off again counts as "same".

| Version | Right, of 440 | Older 23 bundles, of 317 | 20 bundles in `gate/`, of 123 | Right among scores ≥ 0.90 |
|---|---|---|---|---|
| Today's engine | 383 (87.0%) | 272 | 111 | 275 of 280 (98.2%) |
| **Own kind and second look** | **398 (90.5%)** | **288** | **110** | **279 of 283 (98.6%)** |
| Second look alone | 396 (90.0%) | 286 | 110 | 279 of 283 |

**The rule is missed by one document, so the changes stay out of the engine.** In `gate/` they win a document in file 12
and lose one each in files 11 and 18.

More room does not make the answer reliable. 30 of the 32 pages now finish, and of the ten that say "new", five are
right and five wrong. These pages are hard to judge. That the reasoning was cut off was a sign of it, not the cause.

These bundles were studied before the changes were made, so none of this is a fair check. That needs fresh bundles.

## Cost

Before the fine-tuning: 46 minutes of server time and $1.26 on Modal's bill for 2026-12-23, against the user's limit of
10 US dollars.

Phase 3 in all, the fine-tuning and the tests with the 27B: $29.25 on Modal's bill by 2026-12-25, against the user's
limit of 30 US dollars. $1.60 of it went to a test server that kept restarting after a crash.

The gate on new bundles: $0.96 billed by 2026-12-26, against the user's limit of 3 US dollars.

The wide view: $6.57 billed by 2026-12-26, in two steps with limits of 5 and 3 US dollars.

Reasoning with the engine's answers added: $2.59 billed by 2026-12-27, the 10 new bundles included, against the user's
limit of 4 US dollars.

Building it into the engine: nothing, since it was checked on stored answers.

The final check: $1.35 billed by the evening of 2026-12-27, the figures of the ten files included, against the user's
limit of 3 US dollars.

The live run of the two fixes: $0.67 billed by the evening of 2026-12-27, against the user's limit of 2 US dollars.

The three changes: $1.03 billed by the evening of 2026-12-27, against the user's limit of 3 US dollars. The 32 pages
asked again: $0.50 more, against a limit of 1.50 US dollars.
