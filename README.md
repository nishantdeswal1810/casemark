# Casemark

**Grounded case memos from messy legal documents.**

Casemark ingests the kind of documents a litigation team actually receives — clean PDFs, scanned
faxes, phone photos of exhibits, handwritten witness notes, DOCX contracts — and turns a selected
set of them into an editable **internal case memo** (Parties · Key Facts · Timeline · Issues ·
Risks · Recommendations), where **every factual sentence is cited back to a specific document page
and chunk**.

Then it does the part most RAG demos skip: when an operator edits the draft, Casemark diffs the
edit, classifies it, mines a reusable style rule from it, and applies that rule to the next memo.
The system gets measurably better at sounding like the person using it.

`Python · FastAPI · SQLite · ChromaDB · Next.js 15 · Tailwind · Gemini · Tesseract`

---

## Why I built this

Retrieval-augmented drafting is easy to demo and hard to trust. Three things usually break:

1. **The documents are worse than the demo corpus.** Real intake is scans, photos, and handwriting.
   A pipeline that assumes extractable PDF text silently produces confident garbage.
2. **"Cited" usually means "the model wrote a citation."** Nothing verifies the sentence is actually
   supported by the chunk it points at.
3. **Feedback goes nowhere.** The operator fixes the same phrasing every single time, and the
   system never learns.

Casemark is my attempt at all three in one working system: an OCR router that escalates per page
based on measured quality, a post-generation cite-check that re-grounds or strips unsupported
claims, and a feedback loop that turns edits into durable prompt-level rules with support counts.

---

## What's interesting in here

1. **Multi-format ingestion with auto-routed OCR fallback.** PDFs go through PyMuPDF first; pages
   with low text density or high noise are routed to Tesseract; pages where Tesseract is
   low-confidence or looks like handwriting escalate to **Gemini Vision**. Images and DOCX have
   their own paths. Per-page confidence is preserved end-to-end, so low-confidence chunks stay
   flagged all the way into the UI.
2. **Local-only storage.** SQLite (metadata, drafts, edits, playbook) + persistent ChromaDB
   (vectors) + an on-disk BM25 pickle (sparse). Nothing leaves the machine except LLM calls.
3. **Agentic RAG.** A **Gemini Pro planner** decomposes the memo into per-section sub-questions. An
   executor invokes tools (`hybrid_search`, `get_structured_field`, `get_document_metadata`) in a
   ReAct-style loop. Retrieval is hybrid: Chroma dense + BM25 sparse, RRF-fused, then re-ranked by a
   local cross-encoder. A `cite_check` pass verifies every factual sentence against retrieved chunks
   and either re-grounds or strips ungrounded claims.
4. **A feedback loop that actually closes.** Edits are section-diffed, classified
   (`tone | terminology | factual | structural | citation`), and mined into reusable playbook rules
   plus few-shot examples. Rules accumulate `support_count`; once past the threshold they auto-apply
   to future drafts. The UI shows you what it learned the moment you hit submit.
5. **Per-stage evaluation, not vibes.** `make eval` scores CER on ingestion, P/R/F1 on extraction,
   P@5/R@10/MRR/NDCG@10 on retrieval, groundedness and structure completeness on generation, and
   edit-distance trend plus rule-activation rate on the feedback loop. Results persist to
   `eval_runs` / `eval_metrics` and render in the metrics dashboard.
6. **A UI I'd actually want to use.** Upload page with SSE-driven stage pills; library with
   multi-select → "Create memo"; a draft workspace where citation pills scroll the evidence panel
   and highlight the source chunk; a submit-edits dialog with word-level diff and a "patterns
   learned" recap; a playbook page with toggleable rules; a metrics dashboard with stage latency,
   routing distribution, edit-distance trend, and per-run eval scorecards.

---

## Architecture

```
┌──────────┐    ┌─────────────┐    ┌───────────────┐    ┌───────────────┐
│ Upload   │───▶│ Ingestion   │───▶│ Chunking +    │───▶│ Retrieval     │
│ (Next.js)│SSE │ Router      │    │ Index (Chroma │    │ (vec+BM25+    │
└──────────┘    │ PDF→Tess→   │    │ + BM25)       │    │ RRF+rerank)   │
                │ Vision      │    └───────────────┘    └──────┬────────┘
                └─────────────┘                                │
                                                               ▼
                                  ┌─────────────────────────────────────┐
                                  │ Agentic Drafter                     │
                                  │  Planner (Gemini Pro)               │
                                  │  ├─ Executor (tools, ReAct-style)   │
                                  │  ├─ Section drafter (Gemini)        │
                                  │  └─ cite_check → grounded markdown  │
                                  └────────────┬────────────────────────┘
                                               ▼
                                  ┌────────────────────────┐
                                  │ Operator edits draft   │
                                  └────────────┬───────────┘
                                               ▼
                                  ┌───────────────────────────────────┐
                                  │ Feedback loop                     │
                                  │  ├─ Section diff (rapidfuzz)      │
                                  │  ├─ Classify edit type (Gemini)   │
                                  │  ├─ Mine rules + few-shots        │
                                  │  └─ Playbook upsert (support++)   │
                                  └────────────┬──────────────────────┘
                                               ▼
                                       Next draft prompt
                                       injects STYLE RULES
                                       + nearest few-shots
```

### The OCR routing decision

The part I'd point at first. Every page is measured before it's trusted:

```
PDF page ──▶ PyMuPDF text
             │
             ├─ text density ≥ threshold and non-alpha ratio ≤ threshold ──▶ accept (pdf_text)
             │
             └─ else ──▶ render at 400 DPI ──▶ preprocess ──▶ Tesseract
                          │
                          ├─ mean confidence ≥ OCR_LOW_CONF ──▶ accept (tesseract)
                          │
                          └─ else / looks handwritten ──▶ Gemini Vision (gemini_vision)
```

The chosen route and its confidence ride along with every chunk, which is what makes
"this claim came from a low-confidence handwritten page" expressible in the UI instead of invisible.

### Models

| Role | Model | Why |
|---|---|---|
| Planner, drafter, vision OCR, LLM-judge | `gemini-pro-latest` | Rolling alias to Google's newest Pro release |
| Edit classifier, cite_check, chunk glosses | `gemini-flash-latest` | Rolling alias to Google's newest Flash release |
| Embeddings | `gemini-embedding-001` (768d) | Auto-falls back to local `BAAI/bge-small-en-v1.5` (384d, fastembed) on quota or 404 |
| Reranker | `Xenova/ms-marco-MiniLM-L-6-v2` (fastembed cross-encoder) | Local cross-encoder; transparently falls back to a Gemini Flash LLM-judge if the model can't load |

---

## Quick start

### Prerequisites
- Python 3.11+
- Node 20+
- `tesseract` on PATH (`brew install tesseract` on macOS, `apt-get install tesseract-ocr` on Debian/Ubuntu)
- A Google AI Studio API key — https://aistudio.google.com/app/apikey

### 1. Backend
```bash
cd backend
cp .env.example .env             # paste your GEMINI_API_KEY
uv sync                          # or: pip install -e ".[dev]"
make seed                        # generates 8 synthetic legal docs + ground truth, runs full ingest
make dev                         # FastAPI on :8000
```

### 2. Frontend
```bash
cd frontend
cp .env.example .env.local       # set NEXT_PUBLIC_API_BASE if different
npm install --legacy-peer-deps
npm run dev                      # http://localhost:3000
```

### 3. Docker
```bash
GEMINI_API_KEY=... docker compose up --build
```

---

## Try it in two minutes

After `make seed && make dev`:

1. Open `http://localhost:3000/library`, multi-select 3–5 documents, click **Create memo**.
2. The draft renders all six sections with inline citations. Every citation pill (`p3·a1b2c3`) is
   clickable — the evidence panel scrolls to and highlights the exact source chunk.
3. Edit the **Risks** section — change a phrase like "the other party" → "Counterparty", add a
   bullet — and hit **⌘↵**. The dialog shows a word-level diff, then a **patterns learned** recap.
4. Click **Create memo** again on a different document set. The new draft's "Style rules applied"
   banner shows the rule you just taught it being used, and that rule's `support_count` on
   `/playbook` has incremented.

That fourth step is the whole point of the project.

<!-- Screenshots go here. Suggested set, dropped into docs/screenshots/:
     upload.png (SSE stage pills mid-ingest) · draft.png (memo + evidence panel with a citation
     highlighted) · edits.png (word-level diff + patterns learned) · metrics.png (eval scorecards).
     Then reference them as: ![Draft workspace](docs/screenshots/draft.png) -->

---

## Sample corpus

`make seed` generates 8 synthetic legal documents, deliberately engineered to exercise every
routing branch:

| # | File | Path exercised |
|---|---|---|
| 1 | `nda.docx` | DOCX loader |
| 2 | `complaint.pdf` | Clean PDF text |
| 3 | `settlement.pdf` | Clean PDF text (monetary extraction) |
| 4 | `notice_letter.pdf` | Rendered-image PDF + noise → **Tesseract** |
| 5 | `service_contract.pdf` | Clean PDF text (multi-party) |
| 6 | `exhibit_photo.png` | Image with overlay caption |
| 7 | `witness_handwritten.png` | Handwriting font → **Gemini Vision fallback** |
| 8 | `affidavit_lowres.pdf` | Low-resolution scan → low-confidence flags propagate |

Ground truth (parties, dates, amounts, doc_type, and 10 query→relevant-snippet pairs) lives in
[`backend/data/eval_set/ground_truth.json`](backend/data/eval_set/ground_truth.json). A sample memo
produced by the pipeline lands in
[`backend/data/samples/example_memo.md`](backend/data/samples/example_memo.md) after seeding.

---

## Evaluation

`make eval` runs all five stage evaluators against the ground-truth set and persists results to
`eval_runs` / `eval_metrics`. The metrics page renders the same data.

| Stage | Metric | What it measures | Where |
|---|---|---|---|
| Ingestion | Mean CER | Character error rate vs ground-truth transcript | [`ingestion_eval.py`](backend/app/evaluation/ingestion_eval.py) |
| Ingestion | Method distribution | Pages per route (pdf_text / tesseract / gemini_vision) | dashboard |
| Extraction | F1 per field | Precision/recall on parties, dates, amounts; accuracy on doc_type | [`extraction_eval.py`](backend/app/evaluation/extraction_eval.py) |
| Retrieval | P@5, R@10, MRR, NDCG@10 | Labelled retrieval quality over a 10-query set | [`retrieval_eval.py`](backend/app/evaluation/retrieval_eval.py) |
| Generation | Groundedness | `cite_check`-derived ratio of supported claims | [`generation_eval.py`](backend/app/evaluation/generation_eval.py) |
| Generation | Structure completeness | All 6 sections present | [`generation_eval.py`](backend/app/evaluation/generation_eval.py) |
| Generation | Citation density | Avg citations per section | [`generation_eval.py`](backend/app/evaluation/generation_eval.py) |
| Feedback | Edit distance trend | Rolling Levenshtein/length per submission | [`feedback_eval.py`](backend/app/evaluation/feedback_eval.py) |
| Feedback | Rule activation rate | Fraction of active rules used in a recent draft | [`feedback_eval.py`](backend/app/evaluation/feedback_eval.py) |

**Typical numbers on a fresh seed pass** (they vary run to run — the structured extractor isn't
deterministic):

| | |
|---|---|
| CER, clean docs | ≤ 0.05 |
| CER, Tesseract pages | ≤ 0.15 |
| CER, handwritten page | ≤ 0.25 |
| Extraction F1 (parties / dates / amounts) | ≥ 0.75 |
| Retrieval P@5 | ≈ 0.55–0.70 |
| Groundedness | > 0.85 |

---

## Design decisions & tradeoffs

- **Local-only DB.** SQLite + persistent ChromaDB, by design — the whole thing runs on a laptop with
  no infrastructure. For a real deployment I'd swap SQLite for Postgres and Chroma for pgvector or
  Qdrant; the abstractions in [`db/base.py`](backend/app/db/base.py) and
  [`retrieval/vector_store.py`](backend/app/retrieval/vector_store.py) make either a one-file change.
- **Single-tenant, no auth.** Adding an `X-API-Key` check or session middleware in
  [`app/deps.py`](backend/app/deps.py) is the minimal next step.
- **In-process background tasks.** Ingestion runs on FastAPI `BackgroundTasks`. Multi-user would
  want Celery/RQ + Redis, but pulling that in would break the "clone it and it runs" property that
  makes this easy to evaluate.
- **Synthetic samples.** Real scanned legal documents are either paywalled or full of PII. The seed
  script generates 8 synthetic docs spanning every routing branch with ground truth embedded in the
  eval set. Drop real documents into `backend/data/samples/` to evaluate on your own corpus.
- **Sentence-level cite-check.** Factual sentences are verified one at a time, so a sentence
  carrying two claims is checked as a single unit. Decomposing into atomic claims before verifying
  would be more rigorous; it's the clearest next upgrade to groundedness.
- **Reranking degrades instead of failing.** The default is a local fastembed cross-encoder
  (`Xenova/ms-marco-MiniLM-L-6-v2`). If the model can't load — offline first run, for instance —
  [`rerank.py`](backend/app/retrieval/rerank.py) transparently switches to a Gemini Flash
  LLM-as-judge reranker, and if that also fails it returns RRF order rather than erroring. Same
  pattern for embeddings: Gemini first, local `bge-small` on quota exhaustion.
- **Playbook rules are scoped and gated.** Each rule carries a `{draft_type, section, doc_type}`
  scope and applies only when the scope matches and confidence ≥ 0.5
  (`sigmoid(support_count − min_support)`, min support 2). This is what stops a single idiosyncratic
  edit from permanently polluting every future prompt. Both thresholds are tunable in `.env`.
- **Few-shots retrieved by similarity, not recency.** When a section has more than `k` historical
  edits, the `k` most similar to the current draft context win. Concentrates the prompt on the most
  relevant prior corrections rather than just the newest ones.

---

## Code tour

If you have five minutes, in this order:

| What | Where |
|---|---|
| The OCR decision tree — how messy documents get routed | [`ingestion/router.py`](backend/app/ingestion/router.py) + [`ingestion/quality.py`](backend/app/ingestion/quality.py) |
| Hybrid retrieval — dense + sparse + RRF + rerank | [`retrieval/hybrid.py`](backend/app/retrieval/hybrid.py) + [`agents/executor.py`](backend/app/agents/executor.py) |
| How drafts stay grounded | [`generation/postprocess.py`](backend/app/generation/postprocess.py) + [`agents/cite_check.py`](backend/app/agents/cite_check.py) |
| How edits become durable behaviour | [`feedback/miner.py`](backend/app/feedback/miner.py) + [`feedback/apply.py`](backend/app/feedback/apply.py) |
| How every stage gets scored | [`evaluation/runner.py`](backend/app/evaluation/runner.py) |
| The operator-facing workflow | [`app/draft/[id]/page.tsx`](frontend/src/app/draft/[id]/page.tsx) + [`EditSubmitDialog.tsx`](frontend/src/components/draft/EditSubmitDialog.tsx) |

### Repository layout

```
casemark/
├── backend/                         FastAPI + agentic pipeline
│   ├── app/
│   │   ├── ingestion/router.py      OCR decision tree
│   │   ├── retrieval/hybrid.py      vector + BM25 + RRF + rerank
│   │   ├── agents/{planner,executor,cite_check,tools}.py
│   │   ├── generation/{drafter,postprocess,citations}.py
│   │   ├── feedback/{differ,classifier,miner,playbook,apply}.py
│   │   ├── evaluation/{ingestion,extraction,retrieval,generation,feedback}_eval.py + runner.py
│   │   ├── api/{documents,drafts,playbook,metrics,eval}.py
│   │   ├── db/{base,models}.py
│   │   ├── llm/{gemini,embeddings,registry}.py
│   │   └── scripts/seed_samples.py
│   ├── data/{samples,eval_set,chroma,bm25,uploads}/
│   ├── tests/
│   └── Dockerfile · Makefile · pyproject.toml · .env.example
├── frontend/                        Next.js 15 App Router + Tailwind
│   └── src/
│       ├── app/{upload,library,docs/[id],draft/[id],playbook,metrics}/page.tsx
│       ├── components/{ui,upload,draft}/
│       └── lib/api.ts · hooks/useIngestStatus.ts
├── docker-compose.yml
└── README.md
```

### Make targets

| Target | Effect |
|---|---|
| `make install` | `uv sync` (falls back to `pip install -e ".[dev]"`) |
| `make dev` | FastAPI on :8000 |
| `make seed` | Write 8 synthetic samples + ground truth, ingest all of them |
| `make eval` | Run the full eval suite, persist + print a table |
| `make test` | `pytest -q` |
| `make fmt` | `ruff format` + `ruff check --fix` |
| `make clean` | Wipe local index + uploads + SQLite |

---

## What I'd build next

- **Claim-level cite-check** instead of sentence-level — decompose multi-claim sentences before
  verifying. Biggest available groundedness win.
- **Rule decay.** `support_count` only goes up today. Rules that stop being reinforced should lose
  confidence over time so the playbook tracks how the operator writes *now*.
- **Conflict detection across documents.** When two sources disagree on a date or an amount, the
  memo should surface the conflict rather than silently picking the better-retrieved chunk.
- **A held-out corpus.** The eval set is synthetic and authored alongside the pipeline. Real
  documents with independently-authored ground truth would make the numbers mean considerably more.

---

## License

MIT — see [LICENSE](LICENSE).
