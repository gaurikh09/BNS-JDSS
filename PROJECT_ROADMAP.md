# BNS-JDSS Project Roadmap
## Bharatiya Nyaya Sanhita Judicial Decision Support System

> **Disclaimer:** This is an educational research prototype. All AI-generated outputs are
> decision-support material for qualified human review only. Nothing in this system
> constitutes a legally binding judgment or official legal advice.

---

## Vision

Build a modular, AI-powered application that follows the workflow of an Indian criminal case
under the new criminal law framework (BNS / BNSS / BSA, 2023). The system analyses
prosecution and defence submissions, manages evidence and witnesses, retrieves verified
legal provisions, maintains a versioned case history, and generates an explainable
decision-support report for human judicial review.

---

## Phases

### Phase 1 — Foundation (Current)
**Goal:** Working Django project with case registration and document ingestion.

| Item | Status |
|------|--------|
| Project planning documents | ✅ Done |
| Django project scaffold | ✅ Done |
| Database configuration (SQLite → PostgreSQL) | ✅ Done |
| Custom User model with roles | ✅ Done |
| Case registration API | ✅ Done |
| Document upload model | ✅ Done |
| PDF + DOCX text extraction | ✅ Done |
| Extraction pipeline wired to upload | ✅ Done |
| Basic pytest + Django tests | ✅ Done |
| Synthetic criminal case demo | ✅ Done |

**Deliverable:** A running Django application where a user can register a case, upload
a PDF or DOCX, and retrieve the extracted text with page references via the API.

---

### Phase 2 — Legal Knowledge Base
**Goal:** Ingest and index BNS / BNSS / BSA statutory text.

- Scrape / load official PDFs from India Code and MHA.
- Parse sections with metadata (act, section ID, heading, text, punishment, source URL).
- BM25 keyword index (rank-bm25).
- Sentence-Transformer embeddings (BGE-M3 or multilingual-E5).
- FAISS vector store.
- Hybrid retrieval API (keyword + semantic, configurable weights).
- Verification flags: extracted | human-reviewed | unverified.
- Scripts: `scripts/ingest_legal_sources.py`, `scripts/validate_legal_dataset.py`.

---

### Phase 3 — Evidence and Witness Modules
**Goal:** Dedicated registers for evidence and witness records.

- Evidence register (physical, documentary, electronic, forensic, expert, testimony).
- Chain-of-custody event log.
- Witness profile store with statement versions.
- Examination history (chief, cross, re-examination).
- Inconsistency detection across statement versions (NLP diff).
- APIs for CRUD and search.

---

### Phase 4 — Petition and Submission Analysis
**Goal:** Sequential argument processing from both parties.

- Petition model (prosecution / defence / court / other).
- Claim extractor (LLM-assisted, structured output).
- Legal-citation extractor and verifier.
- Disputed-issues tracker with version history.
- Contradiction detector between successive submissions.
- Symmetrical analysis: both sides get the same depth.

---

### Phase 5 — RAG Pipeline and Main LLM Analysis
**Goal:** Full Retrieval-Augmented Generation workflow.

- Retrieval pipeline (BM25 + FAISS hybrid, configurable reranker).
- LLM adapter interface (local quantised model and hosted API both supported).
- Structured prompt templates per case stage.
- Structured output schema (facts agreed / disputed, evidence links, legal ingredients,
  exceptions, counterarguments, uncertainty, citations).
- Citation verification against legal knowledge base.
- Prompt-injection detection in uploaded documents.

---

### Phase 6 — Decision-Support Report
**Goal:** Professional report generation.

- Report template with all 18 required sections.
- Source-linked findings (every claim traces to a document passage or legal provision).
- Stage-appropriate generation (bail, charge framing, trial, appeal).
- PDF and HTML export.
- Report versioning.

---

### Phase 7 — Human Review and Audit
**Goal:** Review interface + immutable audit trail.

- Review interface: accept / reject / edit each AI finding.
- Hallucination flag workflow.
- Separate storage for original AI output and reviewer edits.
- Audit log (who changed what, when, reason).
- Version diff viewer.

---

### Phase 8 — Frontend
**Goal:** Complete Bootstrap-based responsive web interface.

- All 16 required pages.
- Role-based navigation.
- Status labels (allegation / disputed / verified / unresolved).
- Timeline, evidence table, witness table, legal-source preview.
- Linked detail pages.

---

### Phase 9 — Testing and Evaluation
**Goal:** Comprehensive test suite and evaluation report.

- Pytest unit tests for all modules.
- Django integration tests for all API endpoints.
- Retrieval precision / recall evaluation on synthetic legal queries.
- Citation correctness check.
- Permission violation tests.
- Adversarial prompt injection tests.
- Evaluation report with measured results.

---

### Phase 10 — Documentation and Packaging
**Goal:** Submission-ready deliverable.

- Complete README with setup, run, and test instructions.
- API reference (auto-generated with drf-spectacular).
- Deployment guide.
- Model-configuration guide (swapping LLM or embedding model).
- Limitations and future-work section.

---

## Technology Stack Summary

| Layer | Technology |
|-------|-----------|
| Frontend | HTML5, CSS3, JavaScript, Bootstrap 5 |
| Backend | Python 3.11+, Django 5, Django REST Framework |
| Database (dev) | SQLite |
| Database (prod) | PostgreSQL |
| PDF parsing | PyMuPDF (fitz) |
| DOCX parsing | python-docx |
| OCR (optional) | EasyOCR (local GPU) |
| Embeddings | Sentence-Transformers: BGE-M3 / multilingual-E5 |
| Vector store | FAISS |
| Keyword search | rank-bm25 |
| LLM (local) | Qwen3-4B (GGUF, llama-cpp-python) or Ollama |
| LLM (hosted) | Configurable API adapter (OpenAI-compatible) |
| Testing | pytest, pytest-django |
| API docs | drf-spectacular |

---

## Constraints and Principles

1. The AI never declares guilt, innocence, or an admissibility ruling.
2. Every AI finding links to an exact source passage.
3. Allegations remain allegations unless changed by a recorded court finding.
4. Both parties receive symmetrical analysis depth.
5. All AI outputs are clearly labelled as decision support.
6. Model and embedding components are swappable through configuration.
7. No model is auto-downloaded; setup steps are documented first.
8. Legal text is never silently replaced with an AI summary.
9. Fabricated citations are treated as hallucinations and flagged.
10. The system is not ready for real judicial use without independent evaluation.

---

_Last updated: Phase 1 complete — 55/55 tests passing._

---

## Dataset Module — Complete

All 8 sub-phases implemented and tested (423/425 tests passing).

### DM-1: Legal PDF Ingestion + Section Parsing ✅
- `ai/extraction/section_parser.py` — regex section boundary detection with uncertainty flagging
- `scripts/ingest_legal_pdf.py` — end-to-end PDF→extract→parse→upsert
- `data/` directory structure (raw/processed/labelled/evaluation/manifests/validation_reports)

### DM-2: Export + Validation Extension ✅
- `scripts/export_legal_dataset.py` — JSON/CSV/JSONL with act/status filters
- Extended `validate_legal_dataset.py` with section ordering, source dedup, metadata completeness checks

### DM-3: Judgment Ingestion ✅
- `scripts/ingest_judgments.py` — PDF→extract→upsert Judgment (UNVERIFIED default)

### DM-4: Synthetic Case Generation ✅
- `scripts/generate_synthetic_cases.py` — 10 scenarios (missing evidence, conflicting witnesses, disputed identification, electronic evidence uncertainty, alternative explanations, etc.)
- Configurable count and random seed for reproducibility

### DM-5: Annotation Schemas ✅
- `apps/datasets/` — LegalNERAnnotation (10 label types), EvidenceClaimRelationship (5 labels), ContradictionExample (5 labels), RetrievalBenchmarkItem
- Each model: reviewer_status, split (TRAIN/VALIDATION/TEST), annotation_version
- Full REST API + dataset management frontend page

### DM-6: Retrieval Evaluation ✅
- `ai/evaluation/retrieval_eval.py` — Recall@k (k=1,3,5,10), Precision@k, MRR, citation correctness, no-answer rate, per-type breakdown
- Uses RetrievalBenchmarkItem records as ground truth (REVIEWED only)

### DM-7: Dataset Versioning ✅
- `scripts/export_manifest.py` — version, source docs, extraction code version, validation summary, known limitations, content hash, export locations

### DM-8: Tests ✅
- `tests/test_section_parser.py` (29 tests)
- `tests/test_datasets_api.py` (16 tests)

### Data Structure
```
data/
    raw/          legal_acts/, judgments/, synthetic_cases/
    processed/    legal_sections/, judgment_passages/, extracted_documents/
    labelled/     legal_ner/, evidence_claims/, contradictions/
    evaluation/   retrieval/, extraction/
    manifests/
    validation_reports/
```

---

## Retrieval Upgrades (after Phase 5)

Knowledge base: all 1,059 sections (BNS 358, BNSS 531, BSA 170). Status of every
section is still EXTRACTED; none is human-verified.

| Item | Where | Notes |
|------|-------|-------|
| Recovery of 35 sections with wrapped headings | `scripts/recover_wrapped_headings.py` | Dry run by default, `--apply` writes. Text copied from the official PDFs. |
| Repair of sections holding table-of-contents / comparison-table / run-on text | `scripts/repair_toc_sections.py` | 62 sections re-extracted from the PDFs; BNS 255, BNSS 79, BSA 169, 170 still need manual checking. Dry run by default, backup + `--restore`. |
| Page-number and running-header cleanup | `ai/extraction/page_artifacts.py`, `scripts/clean_page_artifacts.py` | Backs up every changed row to `data/backups/`; `--restore` undoes it. |
| Window-level index (default) | `build_legal_index --granularity window` | Sections split into ~1800-char windows so long sections are fully searchable. `section` and `chunk` remain as options. |
| Score fusion tuned on dev set | `ai/retrieval/hybrid_retriever.py` | BM25 weight 0.1, dense 0.9, dense scores min-max scaled. |
| Cross-encoder re-ranker | `ai/retrieval/reranker.py` | Off unless `RERANKER_MODEL` is set. Reads the best-matching window. `RERANK_BLEND`, `RERANK_CANDIDATES`, `RERANKER_QUANTIZE`. |
| Hindi / Hinglish query expansion | `ai/retrieval/query_expansion.py` | Fixed glossary, no model. |
| Rule-based legal NER | `ai/extraction/legal_ner.py` | Provisions, case numbers, dates, exhibits, courts, people. Optional `NER_MODEL`. Feeds citation checking in `apps/submissions/services.py`. |
| Warm-up at server start | `apps/retrieval/apps.py` | Set `RETRIEVAL_WARMUP=True`. |

Evaluation scripts (all write to `data/validation/`):
`compare_retrieval_modes.py`, `tune_hybrid_weight.py`, `eval_index_variants.py`,
`eval_reranker.py`, `eval_multilingual.py`, `eval_ner.py`.

Settings used in `.env` (see `.env.example`): `EMBEDDING_MODEL`, `RERANKER_MODEL`,
`RERANK_CANDIDATES`, `RERANK_BLEND`, `RERANKER_QUANTIZE`, `NER_MODEL`, `RETRIEVAL_WARMUP`.
