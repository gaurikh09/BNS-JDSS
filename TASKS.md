# BNS-JDSS Task Checklist

> Updated after each phase. Check off tasks as they are verified, not just implemented.

---

## Phase 1 — Foundation

### Planning and Documentation
- [x] **T-001** Create `PROJECT_ROADMAP.md` with phased plan and technology decisions
- [x] **T-002** Create `ARCHITECTURE.md` with module map, ER diagram, API table, data flows
- [x] **T-003** Create `TASKS.md` (this file)

### Project Scaffold
- [x] **T-004** Create `requirements.txt` with pinned versions
- [x] **T-005** Create `.env.example` documenting all environment variables
- [x] **T-006** Initialise Django project under `bns-jdss/`
- [x] **T-007** Configure `settings/` split (base, dev, test)
- [x] **T-008** Configure SQLite for dev; PostgreSQL-ready via `DATABASE_URL`
- [x] **T-009** Set `MEDIA_ROOT` and `STATIC_ROOT`

### Application Modules (apps/)
- [x] **T-010** Create `accounts` app
- [x] **T-011** Create `cases` app
- [x] **T-012** Create `documents` app
- [x] **T-013** Create `legal_sources` app (stub)
- [x] **T-014** Create `retrieval` app (stub)
- [x] **T-015** Create `evidence` app (stub)
- [x] **T-016** Create `witnesses` app (stub)
- [x] **T-017** Create `submissions` app (stub)
- [x] **T-018** Create `analysis` app (stub)
- [x] **T-019** Create `reports` app (stub)
- [x] **T-020** Create `reviews` app (stub)
- [x] **T-021** Create `audit` app (stub)

### Accounts App
- [x] **T-022** Custom `User` model with `role` field (ADMIN / PROSECUTION / DEFENCE / REVIEWER / RESEARCH)
- [x] **T-023** Permission helpers for role-based access
- [x] **T-024** JWT auth endpoints (register, login, refresh)
- [x] **T-025** `IsAdminUser`, `IsProsecution`, `IsDefence`, `IsReviewer` permission classes

### Cases App
- [x] **T-026** `Case` model (UUID, title, category, stage, jurisdiction, timestamps)
- [x] **T-027** `CaseParty` model
- [x] **T-028** `ProceduralEvent` model
- [x] **T-029** Case registration API (`POST /api/cases/`)
- [x] **T-030** Case list and detail API
- [x] **T-031** Case serializers with nested party representation

### Documents App
- [x] **T-032** `CaseDocument` model (file, hash, type, extraction status)
- [x] **T-033** `DocumentPage` model (page number, text, errors)
- [x] **T-034** `ExtractionCorrection` model
- [x] **T-035** Document upload API (`POST /api/documents/upload/`)
- [x] **T-036** Document list / detail / pages API

### AI Extraction
- [x] **T-037** `ai/extraction/models.py` — `ExtractionResult`, `PageResult` dataclasses
- [x] **T-038** `ai/extraction/pdf_extractor.py` — PyMuPDF page extraction
- [x] **T-039** `ai/extraction/docx_extractor.py` — python-docx extraction
- [x] **T-040** `ai/extraction/ocr_adapter.py` — EasyOCR stub (off by default)
- [x] **T-041** `ai/extraction/extractor.py` — dispatcher
- [x] **T-042** `documents/services.py` — save extraction results to DB

### Wiring
- [x] **T-043** Upload view calls extraction pipeline synchronously
- [x] **T-044** Extraction errors stored in `DocumentPage.error_notes`
- [x] **T-045** SHA-256 hash recorded on upload

### Tests
- [x] **T-046** `tests/test_extraction.py` — unit tests for PDF and DOCX extractors
- [x] **T-047** `tests/test_cases_api.py` — case registration and retrieval
- [x] **T-048** `tests/test_documents_api.py` — upload, extraction trigger, page retrieval
- [x] **T-049** `tests/test_permissions.py` — role-based access checks

### Synthetic Demo Data
- [x] **T-050** `sample_data/synthetic_cases/case_001_state_vs_sharma/` — scenario description
- [x] **T-051** `sample_data/synthetic_cases/case_001_state_vs_sharma/fir.txt` — synthetic FIR
- [x] **T-052** `sample_data/synthetic_cases/case_001_state_vs_sharma/complaint.txt` — complaint
- [x] **T-053** `scripts/load_synthetic_case.py` — script to load demo data via API

---

## Phase 2 — Legal Knowledge Base (Completed)

- [x] **T-060** Acts, Sections, Amendments, Judgments models
- [x] **T-061** legal_sources serializers, views, URLs, admin
- [x] **T-062** Synthetic BNS/BNSS/BSA section data (27 sections, 3 acts)
- [x] **T-063** `scripts/ingest_legal_sources.py`
- [x] **T-064** `scripts/validate_legal_dataset.py`
- [x] **T-065** `ai/embeddings/encoder.py` (MockEncoder + SentenceTransformerEncoder)
- [x] **T-066** `ai/embeddings/indexer.py` (FAISS build/load)
- [x] **T-067** `ai/retrieval/bm25_index.py` (BM25Okapi + persist)
- [x] **T-068** `ai/retrieval/faiss_retriever.py`
- [x] **T-069** `ai/retrieval/hybrid_retriever.py` (BM25 + FAISS + score merge)
- [x] **T-070** `apps/retrieval/services.py`
- [x] **T-071** `build_legal_index` management command
- [x] **T-072** Retrieval search + status API endpoints
- [x] **T-073** `tests/test_legal_sources_api.py`
- [x] **T-074** `tests/test_retrieval.py`

---

## Phase 3 — Evidence and Witness Modules (Completed)

- [x] **T-080** `EvidenceItem`, `ChainOfCustodyEvent`, `EvidenceIntegrityRecord` models
- [x] **T-081** Evidence serializers, views, URLs, admin
- [x] **T-082** `Witness`, `WitnessStatement`, `StatementInconsistency` models
- [x] **T-083** Witness serializers, views, URLs, admin (with protected-witness masking)
- [x] **T-084** `ai/extraction/inconsistency_detector.py` — diff-based, non-accusatory
- [x] **T-085** Phase 3 synthetic data (4 evidence items, 3 witnesses, 5 statements)
- [x] **T-086** `scripts/load_phase3_data.py`
- [x] **T-087** `tests/test_evidence_api.py`
- [x] **T-088** `tests/test_witnesses_api.py`

---

## Phase 4 — Petition and Submission Analysis (Completed)

- [x] **T-090** `Submission`, `Claim`, `LegalCitation`, `ContradictionFlag` models
- [x] **T-091** Submission serializers (allegation labels, citation warnings), views, URLs, admin
- [x] **T-092** `ai/prompts/structured_output.py` — Pydantic schemas (ExtractionResult, ContradictionResult)
- [x] **T-093** `ai/prompts/templates.py` — stage-aware prompt templates with hard-coded safety constraints
- [x] **T-094** `ai/llm/base_adapter.py` — abstract base + factory with fallback chain
- [x] **T-095** `ai/llm/mock_adapter.py` — deterministic mock (routes by prompt type)
- [x] **T-096** `ai/llm/api_adapter.py` — OpenAI-compatible REST adapter
- [x] **T-097** `ai/llm/local_adapter.py` — llama-cpp-python GGUF adapter (lazy-load)
- [x] **T-098** `submissions/services.py` — full 7-step pipeline
- [x] **T-099** Analysis pipeline wired to submission POST
- [x] **T-100** Synthetic Phase 4 data (prosecution + defence submissions, full text)
- [x] **T-101** `scripts/load_phase4_data.py`
- [x] **T-102** `tests/test_submissions_api.py`
- [x] **T-103** `tests/test_claim_extraction.py`

---

## Phase 5 — RAG Pipeline and Main LLM Analysis (Completed)

- [x] **T-110** `CaseAnalysis`, `AnalysisFinding` models (versioned, append-only, source_refs schema)
- [x] **T-111** Analysis serializers (disclaimer label, ai_label on every finding), views, URLs, admin
- [x] **T-112** `analysis/services.py` — 7-stage pipeline: snapshot → retrieval query → BM25+FAISS → prompt → LLM → save findings → mark complete
- [x] **T-113** `case_analysis_prompt` in `ai/prompts/templates.py` — full structured JSON schema, 9 formatting helpers, hard safety constraints in system prompt
- [x] **T-114** `_case_analysis_output` in `ai/llm/mock_adapter.py` — 10-field mock output, all findings clearly labelled MOCK
- [x] **T-115** `scripts/load_phase5_data.py` — runs pipeline on Case 001 (19 findings, 15 sections retrieved)
- [x] **T-116** `tests/test_analysis_api.py` — run/list/detail/findings/review/latest endpoints
- [x] **T-117** `tests/test_rag_pipeline.py` — snapshot, query builder, retrieval, save_findings, full pipeline integrity

---

## Phase 6 — Decision-Support Report (Completed)

- [x] **T-120** `DecisionSupportReport` + `ReportSection` models (18-section, versioned, judicial decision separation)
- [x] **T-121** Report serializers (`top_label`, `ai_label`, `active_content`), views, URLs, admin
- [x] **T-122** `reports/services.py` — 18 section builders + `render_report_html()`
- [x] **T-123** HTML export endpoint with inline responsive template
- [x] **T-124** `scripts/load_phase6_data.py` — report v1 generated (18 sections, HTML saved)
- [x] **T-125** `tests/test_reports_api.py` — generation, labelling, review, finalise, judicial decision, HTML export

---

## Phase 7 — Human Review and Audit (Completed)

- [x] **T-130** `ReviewSession`, `ReviewFinding` models (original AI text preserved, reviewer edits separate, `used_for_training` flag defaults False)
- [x] **T-131** Reviews serializers, views (start/list/detail/actions/complete/stats), URLs, admin
- [x] **T-132** `AuditEvent` model (append-only, save() blocks updates, delete() blocked)
- [x] **T-133** `audit/signals.py` — pre_save (captures old values) + post_save + post_delete handlers for all tracked models; thread-local actor via middleware
- [x] **T-134** `audit/middleware.py` — sets/clears current user per request
- [x] **T-135** Audit serializers, views (list/detail/stats/object-history), URLs, admin (read-only)
- [x] **T-136** `tests/test_reviews_api.py` — 20 tests (session lifecycle, actions, immutability, permissions)
- [x] **T-137** `tests/test_audit.py` — 21 tests (signal triggers, immutability, diff capture, API, permissions)

---

## Phase 8 — Frontend (Completed)

- [x] **T-138** Base layout + role-based navigation (`templates/frontend/base.html`, Bootstrap vendored locally, `?v=` asset versioning)
- [x] **T-139** 17 pages: login, dashboard, cases list/new/detail, documents, evidence, witnesses, submissions, legal search, analysis, reports, review, audit, datasets, profile, admin config

---

## Phase 9 — Evaluation (Completed)

- [x] **T-150** Retrieval eval scripts (`compare_retrieval_modes`, `tune_hybrid_weight`, `eval_index_variants`, `eval_reranker`, `eval_multilingual`)
- [x] **T-151** Citation correctness checks (KB verification + rule-based citations, `tests/test_citation_rules.py`)
- [x] **T-152** Adversarial prompt tests (`tests/test_completion_features.py`: 8 attacks in English/Hindi/Hinglish, 6 clean texts, system-rule and message-placement checks)
- [x] **T-153** Permission violation tests (role tests + case-ownership tests for documents, analyses, reports, NER)

---

## Phase 10 — Documentation (Completed)

- [x] **T-160** README, `APP_KAISE_KAAM_KARTA_HAI.md` (Hinglish user guide)
- [x] **T-161** API reference: `/api/docs/` (Swagger) and `/api/redoc/`; plain `APIView`s without a serializer are missing from the schema
- [x] **T-162** `docs/MODEL_CONFIGURATION.md`
- [x] **T-163** `docs/DEPLOYMENT.md` + `config/settings/prod.py`

---

## Completion pass (pending-list items)

- [x] **T-170** Case-ownership checks on reports, analyses, documents (participants = creator or anyone who filed a document/submission)
- [x] **T-171** No duplicate claims on forced re-extraction (`superseded_at`, hidden by default manager, human-verified claims kept)
- [x] **T-172** Prompt-injection scan (`ai/extraction/injection_detector.py`), system rule 9, warning on document + analysis finding
- [x] **T-173** Report PDF export (`apps/reports/pdf.py`, ReportLab)
- [x] **T-174** Version comparison: `/api/reports/<id>/diff/`, `/api/analysis/<id>/diff/` + UI buttons
- [x] **T-175** Background analysis runs (thread) with polling UI; stale RUNNING runs marked FAILED after 60 min
- [x] **T-176** NER suggestions + review screen (Datasets → Legal NER), machine label kept read-only, agreement counts
- [x] **T-177** General-denial rule for contradiction flags (7 weak flags dismissed, backup `data/backups/flag_denial_rule_*.json`)
- [x] **T-178** OCR: EasyOCR installed, cached reader, confidence, **Run OCR** button (`POST /api/documents/<id>/ocr/`)
- [x] **T-179** Claims, analysis and report for all 10 synthetic cases
- [x] **T-180** Paper: architecture figure (TikZ), safeguards, pipeline runs, corrected LLM/audit text, 3 references checked and fixed
- [ ] **T-181** Manual check of BNS 255, BNSS 79, BSA 169, 170 (needs a person with the official text)
- [ ] **T-182** Human review of contradiction labels and NER suggestions (needed before agreement numbers can be reported)

Test count after the completion pass: **637 passed** (`pytest -q`).

---

## Dataset Module — Phase DM-1: Legal PDF Ingestion + Section Parsing

- [x] **T-DM-001** Create `data/` directory structure (raw/processed/labelled/evaluation/manifests/validation_reports)
- [x] **T-DM-002** Implement `ai/extraction/section_parser.py` — regex/pattern-based section boundary detection
- [x] **T-DM-003** Implement `scripts/ingest_legal_pdf.py` — end-to-end PDF→extract→parse→upsert to DB

## Dataset Module — Phase DM-2: Export + Validation Extension

- [x] **T-DM-004** Implement `scripts/export_legal_dataset.py` — JSON/CSV/JSONL export
- [x] **T-DM-005** Extend `validate_legal_dataset.py` with new checks (section ordering, source dedup, metadata completeness)

## Dataset Module — Phase DM-3: Judgment Ingestion

- [x] **T-DM-006** Implement `scripts/ingest_judgments.py` — judgment PDF ingestion + passage extraction

## Dataset Module — Phase DM-4: Synthetic Case Generation

- [x] **T-DM-007** Implement `scripts/generate_synthetic_cases.py` — 10 scenarios, configurable count, reproducible seed

## Dataset Module — Phase DM-5: Annotation Schemas + Labelled Datasets

- [x] **T-DM-008** Implement `apps/datasets/` app (LegalNERAnnotation, EvidenceClaimRelationship, ContradictionExample, RetrievalBenchmarkItem)
- [x] **T-DM-009** Dataset API endpoints + frontend page

## Dataset Module — Phase DM-6: Retrieval Evaluation

- [x] **T-DM-010** Implement `ai/evaluation/retrieval_eval.py` — Recall@k, Precision@k, MRR, citation correctness

## Dataset Module — Phase DM-7: Dataset Versioning + Management

- [x] **T-DM-011** Implement `scripts/export_manifest.py` — dataset version manifest
- [x] **T-DM-012** Add `/app/datasets/` frontend page + `/api/datasets/` API

## Dataset Module — Phase DM-8: Tests + Documentation

- [x] **T-DM-013** `tests/test_section_parser.py` (29 tests) + `tests/test_datasets_api.py` (16 tests) — all green
- [x] **T-DM-014** Updated TASKS.md, PROJECT_ROADMAP.md, ARCHITECTURE.md, README.md

---

## Test Results Log

### Phase 1 — Results recorded after full test run

All 55 tests pass. Run: `pytest tests/ -v`

| Test module | Tests | Passed | Failed | Notes |
|-------------|-------|--------|--------|-------|
| test_extraction.py | 16 | 16 | 0 | TXT, PDF, DOCX, dispatcher, dataclass |
| test_cases_api.py | 13 | 13 | 0 | Registration, listing, detail, events |
| test_documents_api.py | 12 | 12 | 0 | Upload, extraction, pages, hash, permissions |
| test_permissions.py | 14 | 14 | 0 | Auth, RBAC, role isolation, review access |
| **Total** | **55** | **55** | **0** | |

Key verified behaviours:
- PDF extraction returns correct page text and sets `needs_ocr=True` for blank pages.
- DOCX extraction splits content into synthetic pages.
- TXT extraction handles unicode, large files, and empty files.
- SHA-256 hash recorded correctly on upload.
- RESEARCH and REVIEWER roles cannot upload; REVIEWER can correct extractions.
- ADMIN/REVIEWER see all cases; other roles see only their own.
- Unauthenticated requests return 401; wrong-role requests return 403.
- Procedural events with `stage_after` update the case stage.

---

### Phase 4 — Results recorded after full test run

All 224 tests pass (158 Phases 1–3 + 66 Phase 4). 2 skipped (pydantic not installed — graceful). Run: `pytest tests/ -v`

| Test module | Tests | Passed | Skipped | Notes |
|-------------|-------|--------|---------|-------|
| test_extraction.py | 16 | 16 | 0 | |
| test_cases_api.py | 13 | 13 | 0 | |
| test_documents_api.py | 12 | 12 | 0 | |
| test_permissions.py | 14 | 14 | 0 | |
| test_legal_sources_api.py | 21 | 21 | 0 | |
| test_retrieval.py | 28 | 28 | 0 | |
| test_evidence_api.py | 22 | 22 | 0 | |
| test_witnesses_api.py | 32 | 32 | 0 | |
| test_submissions_api.py | 44 | 44 | 0 | Submission CRUD, claims, citations, contradictions, compare |
| test_claim_extraction.py | 43 | 41 | 2 | MockAdapter, factory, templates, pipeline (pydantic skips) |
| **Total** | **245** | **243** | **2** | |

Key verified behaviours (Phase 4):
- All AI-extracted claims start with `is_allegation=True`; pipeline never sets it False.
- Every submission response carries `ai_summary_label: "AI-GENERATED..."`.
- Unverified citations carry `citation_warning: "WARNING: ..."`.
- Verified citations (VERIFIED_EXISTS) carry no warning.
- Citation verification checks BNS s.303 and s.115 against the KB correctly.
- MockAdapter routes by prompt type: extraction → claims, contradiction → severity, issues → new_issues.
- Contradiction explanations contain no accusatory language and mention human review.
- Reviewer can resolve contradictions (RESOLVED / DISMISSED); non-reviewer gets 403.
- Comparison view returns prosecution + defence + contradictions + symmetry note.
- `force=True` reruns the pipeline; `force=False` on already-done submission returns early.
- Both parties' claims are checked for contradictions (symmetrical detection).
- Disputed issues created from LLM key_issues; duplicates not created twice.
- `extraction_done=True` set after pipeline completes.

---

_Last updated: Phase 4 complete — 224/224 tests passing (2 skipped, pydantic not installed)._

---

### Phase 5 — Results recorded after full test run

All 286 tests pass (224 Phases 1–4 + 62 Phase 5). 2 skipped (pydantic not installed). Run: `pytest tests/ -v`

| Test module | Tests | Passed | Skipped | Notes |
|-------------|-------|--------|---------|-------|
| test_extraction.py | 16 | 16 | 0 | |
| test_cases_api.py | 13 | 13 | 0 | |
| test_documents_api.py | 12 | 12 | 0 | |
| test_permissions.py | 14 | 14 | 0 | |
| test_legal_sources_api.py | 21 | 21 | 0 | |
| test_retrieval.py | 28 | 28 | 0 | |
| test_evidence_api.py | 22 | 22 | 0 | |
| test_witnesses_api.py | 32 | 32 | 0 | |
| test_submissions_api.py | 44 | 44 | 0 | |
| test_claim_extraction.py | 43 | 41 | 2 | pydantic skips |
| test_analysis_api.py | 30 | 30 | 0 | Run/list/detail/findings/review/latest |
| test_rag_pipeline.py | 32 | 32 | 0 | Snapshot/query/retrieval/save/pipeline |
| **Total** | **311** | **309** | **2** | |

Key verified behaviours (Phase 5):
- Full 7-stage pipeline runs end-to-end with mock adapter (no real LLM required).
- Analysis versions increment; earlier analyses are never modified.
- case_snapshot is immutable after creation — case updates don't retroactively change it.
- All findings start as PENDING review; REVIEWER can accept/reject/flag/mark-uncertain.
- No finding content contains "is guilty", "is convicted", or equivalent.
- executive_summary always begins with "AI-GENERATED".
- uncertainty_statement always populated.
- Disclaimer present on every analysis detail response.
- BM25 retrieval returns Section 303 for "theft dishonestly" query.
- Explicitly cited sections always included in retrieval even below score threshold.
- Empty KB returns empty retrieval without crashing.
- Mock adapter routes to _case_analysis_output when prompt contains 'agreed_facts'.
- FLAGGED_HALLUCINATION review accepted; original content preserved after review.
- latest/ returns 404 when no completed analysis exists.

---

_Last updated: Phase 5 complete — 286/288 tests passing (2 skipped, pydantic not installed)._

---

### Phase 6 — Results recorded after full test run

All 337 tests pass (286 Phases 1–5 + 51 Phase 6). 2 skipped (pydantic). Run: `pytest tests/ -v`

| Test module | Tests | Passed | Skipped | Notes |
|-------------|-------|--------|---------|-------|
| test_extraction.py | 16 | 16 | 0 | |
| test_cases_api.py | 13 | 13 | 0 | |
| test_documents_api.py | 12 | 12 | 0 | |
| test_permissions.py | 14 | 14 | 0 | |
| test_legal_sources_api.py | 21 | 21 | 0 | |
| test_retrieval.py | 28 | 28 | 0 | |
| test_evidence_api.py | 22 | 22 | 0 | |
| test_witnesses_api.py | 32 | 32 | 0 | |
| test_submissions_api.py | 44 | 44 | 0 | |
| test_claim_extraction.py | 43 | 41 | 2 | pydantic skips |
| test_analysis_api.py | 30 | 30 | 0 | |
| test_rag_pipeline.py | 32 | 32 | 0 | |
| test_reports_api.py | 51 | 51 | 0 | Generation, labels, review, judicial decision, HTML |
| **Total** | **362** | **360** | **2** | |

Key verified behaviours (Phase 6):
- `generate_report()` always creates exactly 18 sections.
- All sections (except §18) carry the "AI-GENERATED" label.
- §18 is left blank by the generator — explicitly for human reviewer.
- `original_content` is immutable after creation; reviewer edits go to `reviewed_content`.
- `active_content` returns reviewed content if present, else original.
- Judicial decision stored in a separate field; never appears in AI section content.
- Wrong confirmation string for judicial decision returns 400.
- Reviewing all sections auto-upgrades report status to REVIEWED.
- Finalise only works on DRAFT or REVIEWED; second finalise call returns 400.
- Generating a new version supersedes the previous DRAFT.
- HTML export contains DOCTYPE, all 18 section anchors, and the disclaimer.
- Non-reviewer role gets 403 on review/finalise/judicial-decision endpoints.

---

_Last updated: Phase 6 complete — 337/339 tests passing (2 skipped, pydantic not installed)._

---

### Phase 7 — Results recorded after full test run

All 378 tests pass (337 Phases 1–6 + 41 Phase 7). 2 skipped (pydantic). Run: `pytest tests/ -v`

| Test module | Tests | Passed | Skipped | Notes |
|-------------|-------|--------|---------|-------|
| test_extraction.py | 16 | 16 | 0 | |
| test_cases_api.py | 13 | 13 | 0 | |
| test_documents_api.py | 12 | 12 | 0 | |
| test_permissions.py | 14 | 14 | 0 | |
| test_legal_sources_api.py | 21 | 21 | 0 | |
| test_retrieval.py | 28 | 28 | 0 | |
| test_evidence_api.py | 22 | 22 | 0 | |
| test_witnesses_api.py | 32 | 32 | 0 | |
| test_submissions_api.py | 44 | 44 | 0 | |
| test_claim_extraction.py | 43 | 41 | 2 | pydantic skips |
| test_analysis_api.py | 30 | 30 | 0 | |
| test_rag_pipeline.py | 32 | 32 | 0 | |
| test_reports_api.py | 51 | 51 | 0 | |
| test_reviews_api.py | 20 | 20 | 0 | Session lifecycle, actions, immutability |
| test_audit.py | 21 | 21 | 0 | Signal triggers, immutability, diff, API |
| **Total** | **403** | **401** | **2** | |

Key verified behaviours (Phase 7):
- ReviewSession starts as IN_PROGRESS; completed sessions reject new actions.
- Every ReviewFinding preserves `original_text` (AI output) separately from `revised_text` (reviewer edit).
- `used_for_training` defaults to False — no automatic retraining on reviewer action.
- `ai_preserved_note` appears in every action response, mentioning no retraining.
- Accepting a finding updates the AnalysisFinding.review_status to ACCEPTED.
- AuditEvent rows created automatically on CREATE, UPDATE, DELETE for all tracked models.
- pre_save signal captures old field values so UPDATE diffs show only changed fields.
- Sensitive fields (password, hash) never appear in audit diffs.
- AuditEvent.save() raises RuntimeError on updates; delete() raises RuntimeError.
- Audit list/detail/stats/object-history APIs are admin-only; non-admin gets 403.
- Object history endpoint returns CREATE and UPDATE events for the same object.
- Actor is null for system actions (no user in thread-local).

---

_Last updated: Phase 7 complete — 378/380 tests passing (2 skipped, pydantic not installed)._

---

### Dataset Module — Results recorded after full test run

All 423 tests pass (378 existing + 45 new dataset module tests). 2 skipped (pydantic). Run: `pytest tests/ -v`

| Test module | Tests | Passed | Notes |
|-------------|-------|--------|-------|
| test_section_parser.py | 29 | 29 | parse_legal_text, detect_structure, to_export_records, ParseResult |
| test_datasets_api.py | 16 | 16 | LegalNER, EvidenceClaim, Contradiction, Benchmark CRUD + eval |
| All previous phases | 378 | 376 | (2 pydantic skips) |
| **Total** | **423** | **421** | |

Key verified behaviours (Dataset Module):
- Section parser detects boundaries for standard Indian statute formatting.
- Short/uncertain sections flagged with `is_uncertain=True` and reason.
- Large numbering gaps flagged as potential false positives.
- Preamble text detected and reported as warning (not silently discarded).
- `PAGE_BREAK` markers preserved for page reference tracking.
- Export records carry all 14 required spec fields.
- Record IDs are unique (hash-based).
- Retrieval eval correctly calculates Recall@k, Precision@k, MRR.
- _recall_at_k({1,2,3}, [5,1,4,2,3], 5) == 1.0 (all relevant found in top-5).
- _precision_at_k({1,2,3}, [5,1,4,2,3], 5) == 0.6 (3/5 relevant).
- _reciprocal_rank({1,2,3}, [5,1,4,2,3]) == 0.5 (first relevant at rank 2).
- Eval with no benchmark items returns empty report without crashing.
- Dataset API endpoints are authenticated; unauthenticated returns 401.
- Dataset stats endpoint counts by label and split.

_Last updated: Dataset Module complete — 423/425 tests passing (2 skipped, pydantic not installed)._
