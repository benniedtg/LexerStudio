# Training the 4B on contracts (CUAD), for Extract and notebook chat

**Status: training approved 2026-12-29, up to 15 US dollars. This plan is waiting for the user's review.** Nothing is
trained yet and nothing has been spent.

The model that answers in Extract and in notebooks, Qwen3.5-4B, is general. CUAD is 510 US commercial contracts in
which lawyers marked 41 kinds of clause. We train a small add-on (a LoRA adapter) for the 4B on it, so that it finds
and quotes contract clauses better, and says more reliably when a clause is not there.

**What it will not do:**

- **Parsing does not change.** CUAD says where a clause is, not how a page reads.
- **It does not teach law.** It teaches finding clauses in US commercial contracts.
- **It does not fix search.** When a contract is too long for one prompt, search picks what the model sees. In a check
  of 200 contracts on 2026-12-29, with a stand-in for our embedding model, 153 were too long. For those, search
  brought a marked passage of the clause 79% of the time without a reranker, and would bring it 95% of the time with a
  perfect one. Training cannot find what the model is not shown.

## 1. Decisions

| # | Decision | From |
|---|---|---|
| D1 | **Qwen3.5-4B at the revision we serve** (`851bf6e8`), not the older Qwen3-4B, which cannot read images | User |
| D2 | **Extract and notebook chat.** Parsing is out | User |
| D3 | **At most 15 US dollars** for everything in §5 | User |
| D4 | **One adapter for both.** The live A10 has room for only one at a time (`docs/m6-finetune-plan.md`, §8) | Proposed |
| D5 | **Train on the engine's own prompts,** built by its own code, search included | Proposed |
| D6 | **Off by default.** Going live is a later step with its own yes | Proposed |
| D7 | Training code gets its own folder and is written as classes, `backend/tools/clause_training/` | User's rule |

**Where the adapter is used:** Extract's calls for single fields, and a notebook's short answers. Lists in Extract,
detailed notebook answers, follow-up rewriting, page summaries, figure descriptions and Split keep the untrained
model.

## 2. Data

CUAD v1, CC BY 4.0, by The Atticus Project. It needs a credit line wherever the adapter is described. Checked on
2026-12-29:

| Part | Contracts | Clause types present | Used for |
|---|---|---|---|
| Training | 344 | 4,707 of 14,104 | Examples |
| Validation | 40 | 487 of 1,640 | Choosing the version |
| Test, the official one | 102 | 1,244 of 4,182 | One final score |

- **24 contracts are left out.** 18 share 20% or more of their eight-word runs with a test contract, 6 with a
  validation one. Four of the 18 share half or more. Left in, they would make the scores look better than they are.
- **Two test titles differ from our file by a space.** Matched by title, both contracts would have ended up in
  training. Titles are therefore compared without outer spaces, and a test asserts 408 and 102.
- **The labels are consistent.** The lawyers' yes/no answers agree with the marked passages in 16,564 of 16,566 cases.
- **Some types are rare:** source code escrow (12 training contracts), price restrictions (13), unlimited licence
  (14). Expect little gain there. Scores are also given per type.

No file of the user's or of a customer is used for training.

The passages in the examples come from the engine's own search code, run on the Mac with a small stand-in embedding
model and no reranker. That costs nothing, and shows the model imperfect search results, as in real use.

### Extract examples: about 2,060

One example is one call of the engine: up to 8 fields, the contract lines, and the JSON reply with evidence first.

- Each training contract gives 6 calls that together ask for all 41 types, in a shuffled order.
- Field names and descriptions come in several wordings, so that the model learns the task and not 41 fixed names.
- Most clause fields are text: the value is the first marked passage, and the evidence is up to three marked passages
  of at most 200 characters. About a quarter are true/false fields. Dates, parties and governing law use their own
  types.
- **A field is filled only when the marked passage is among the lines shown.** Otherwise the right reply is no
  evidence and null, as the engine's instruction says, also for true/false fields.

### Notebook examples: about 3,000

One example is a question, the passages found for it, and the JSON reply: citations, answer, found.

- Questions are asked in plain words, several wordings for each type: "Can either side end this early?"
- Half the notebooks hold one contract. The other half hold two to four, and the question names the one it means,
  because similar contracts are easy to mix up.
- About 35% have no answer in the passages. In half of those, another contract in the notebook does have such a
  clause.
- **The label decides what is found and quoted; the untrained 4B words the answer** from the marked passage alone.
  That keeps its present style. An answer that contradicts the label or leaves out its date, name or place is dropped.

## 3. Training

The training loop of Split's adapters is reused (`split_train_app.py`, on the Mac, never committed), with one change:
the model learns the whole reply, not one letter.

| Setting | Value |
|---|---|
| Machine | One A100 40 GB on Modal, in an app of its own, `lexer-studio-clause-train` |
| Adapter | Rank 16, strength 32, language layers only |
| Run | One pass, about 5,060 examples, batches of 8, about 630 steps, learning rate 1e-4 |
| Kept | The adapter at one third, two thirds and the end; a checkpoint every 10 minutes, so an interrupted run carries on |

**One pass, not two.** Two passes would cost about 12 US dollars and leave nothing for measuring.

## 4. How we know it worked

The rules are fixed now, before any score is seen. The trained and the untrained model get the same prompts in the
same run.

- **Right, in Extract:** the clause is in the lines shown and the reply cites a line that holds it, or it is not there
  and the reply is null. F1 is over the clauses present. The engine's own check of each quote is reported too.
- **Right, in a notebook:** the answer holds the expected fact and a checked quote from the right contract, or the
  clause is not in the passages and the reply is "not found".

| Check | Passes when |
|---|---|
| **Extract,** test contracts | F1 at least 0.05 higher, the 95% interval above zero, precision at most 0.02 lower |
| **Notebook,** questions on test contracts | At least 5 points more right, the 95% interval above zero, "not found" at most 2 points lower |
| **No harm in Extract,** the 89 generated documents (Tier A) | Fields covered at most 1 point lower, no more wrong values marked high |
| **No harm in notebooks,** 90 general questions and 29 conversations | At most one more wrong than the untrained model |

Intervals are made by resampling whole contracts, since clauses of one contract are not independent.

- Each feature passes or fails alone. If only one passes, only that one may use the adapter.
- The validation contracts choose the version: one third, two thirds or the end, at full or half strength. Split's
  best adapter for page breaks was an early one at a quarter of its strength.
- **The test contracts are scored once.**

**What this cannot show:** CUAD is plain text of US filings, not parsed PDFs, and not the user's contracts. Split's
adapter got 85.0% on the files it was tuned on and 68.2% on others. So real contracts decide about going live (§7).

## 5. Steps and cost

| # | Step | Go on when | US dollars |
|---|---|---|---|
| T0 | Build the examples and the scorer, on the Mac | Counts as in §2; prompts equal the engine's own, character for character; a perfect reply scores 1 and an empty one scores as expected; 50 examples read by eye | 0 |
| T1 | Score the untrained model on the validation contracts | **Below 0.90 in at least one of the two.** A feature already at 0.90 or more is not trained; if both are, we stop | 0.50 |
| T2 | Let the untrained 4B word the notebook answers | At least 2,500 of 3,000 kept; 50 read by eye | 0.50 |
| T3 | A trial of 100 steps | The loss falls; the measured speed fits the budget; the adapter answers 20 prompts in vLLM as in training | 1.00 |
| T4 | The full run | It ends, and nothing in the log looks wrong | 6.20-8.00 |
| T5 | Score the versions on the validation contracts, then the best one on the test contracts, once | §4, rows 1 and 2 | 1.50 |
| T6 | The no-harm checks, on a temporary copy of the model server with the adapter loaded | §4, rows 3 and 4; answers and Extract at most 10% slower | 1.50 |
| | **Total** | | **11.20-13.00** |

These are estimates. T4 is 19.1 million tokens at the 2,250 tokens a second Split's training reached, about 2.4 hours
at 2.64 US dollars an hour (GPU, CPU and memory). Writing whole replies may be slower, which T3 measures. If T3 shows
that the full run does not fit, the set is made smaller before T4, not the limit larger.

**There is no money for a second full run.** If the first fails §4, we stop and the user gets the numbers.

**Safety for the money and the live service:**

- A guard script adds up the running time and Modal's own bill, and stops these apps at 14 US dollars.
- Each server fetches its results and shuts itself down. None waits for a person.
- Everything runs in apps of its own. The live model server is not touched or redeployed.

## 6. Code

In `backend/tools/clause_training/`, one class to a file:

| File | Holds |
|---|---|
| `contracts.py` | `Contracts`: reads CUAD, the split, the near-copies, the contract as Lexer Studio lines |
| `extract_examples.py` | `ExtractExamples`: fields, wordings, the engine's prompt and the right reply |
| `notebook_examples.py` | `NotebookExamples`: questions, notebooks of one to four contracts, passages, the right reply |
| `score.py` | `Scorer`: §4's numbers and intervals, per type as well |
| `app.py` | The Modal app: training, and answering a set of prompts with and without the adapter |
| `guard.py` | `Guard`: the spending limit |

Tests go in `backend/tests/test_clause_training.py`: the split, the near-copies, replies that pass the engine's own
reader and quote check, and the scorer. The examples and results stay in `~/datasets/cuad`, outside the public repo.

**Engine changes, only if §4 passes, in a pull request of their own:**

| File | Change |
|---|---|
| `lexer_studio/config.py` | `clause_adapter`, empty by default: the untrained model, exactly as today |
| `lexer_studio/extract/run.py` | Single-field calls name the adapter when it is set |
| `lexer_studio/extract/identity.py` | The adapter joins `model_id()`, so that a stored result of the other model is not reused |
| `lexer_studio/retrieval/answer.py`, `notebooks/chat.py` | A notebook's short answer names the adapter when it is set |
| `lexer_studio/gpu/models_app.py` | Loads the adapter from a Modal volume (`--enable-lora`, one adapter at most) |

## 7. Needed from the user

1. **A yes to this plan,** above all to §4's rules and to one pass without a second try.
2. **Before going live: 5 to 10 real contracts,** Australian ones if possible, that may be read by Claude, a hosted
   service. Claude drafts the expected answers and the user checks them. They are used for measuring only.
3. **A separate yes to go live.** The model server on Modal and the VPS have to be updated from the same commit.

## 8. Not in this plan

- **Reading whole long contracts instead of searching them.** It would take 5,000-token parts, a median of 3 and at
  most 22 for each set of fields. It attacks the search limit above and could be the better next step if T1 shows that
  the untrained model already reads well.
- Publishing the adapter, a legal chat of its own, other legal datasets, training the 27B.

## Sources

- CUAD: https://arxiv.org/abs/2103.06268, data and licence: https://huggingface.co/datasets/theatticusproject/cuad
- The official split: https://huggingface.co/datasets/theatticusproject/cuad-qa
- A 4B model trained on CUAD by others, F1 0.90 by its own report:
  https://huggingface.co/Ihteshamstar/qwen3-4b-cuad-extractor
- Untrained models on CUAD, Qwen3-4B at 0.41 by a stricter measure: https://arxiv.org/abs/2508.03080
- Our own adapters for Split and what went wrong with them: `docs/m6-finetune-plan.md`
