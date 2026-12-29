# BNS-JDSS System Architecture

> **Disclaimer:** Educational research prototype. AI outputs are decision-support only.

---

## 1. High-Level Module Map

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Browser / API Client                         │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ HTTP / REST
┌──────────────────────────────▼──────────────────────────────────────┐
│                      Django Application Server                      │
│                                                                     │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────┐   │
│  │ accounts │  │  cases   │  │documents │  │  legal_sources   │   │
│  │  (auth,  │  │ (case    │  │ (upload, │  │ (statutes,       │   │
│  │   RBAC)  │  │  state,  │  │  store,  │  │  judgments,      │   │
│  │          │  │  events) │  │  extract)│  │  amendments)     │   │
│  └──────────┘  └──────────┘  └──────────┘  └──────────────────┘   │
│                                                                     │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────┐   │
│  │ evidence │  │witnesses │  │submissions│  │    analysis      │   │
│  │ (register│  │ (profiles│  │(petitions│  │ (versioned AI    │   │
│  │  chain   │  │  history │  │  claims  │  │  reports, state  │   │
│  │  custody)│  │  compare)│  │  issues) │  │  snapshots)      │   │
│  └──────────┘  └──────────┘  └──────────┘  └──────────────────┘   │
│                                                                     │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐                         │
│  │ reports  │  │ reviews  │  │  audit   │                         │
│  │ (report  │  │ (human   │  │ (immut.  │                         │
│  │  gen,    │  │  review  │  │  event   │                         │
│  │  export) │  │  UI API) │  │  log)    │                         │
│  └──────────┘  └──────────┘  └──────────┘                         │
└─────────────────────────────┬───────────────────────────────────────┘
                              │ Python calls
┌─────────────────────────────▼───────────────────────────────────────┐
│                         AI Layer  (ai/)                             │
│                                                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐   │
│  │  extraction/ │  │  embeddings/ │  │       llm/             │   │
│  │  (PDF, DOCX, │  │  (BGE-M3,    │  │  (LLMAdapter base,     │   │
│  │   OCR adapt) │  │   E5, batch  │  │   local GGUF adapter,  │   │
│  │              │  │   indexing)  │  │   hosted API adapter)  │   │
│  └──────────────┘  └──────────────┘  └────────────────────────┘   │
│                                                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐   │
│  │  retrieval/  │  │   prompts/   │  │     evaluation/        │   │
│  │  (BM25 +     │  │  (stage-aware│  │  (precision, recall,   │   │
│  │   FAISS,     │  │   templates, │  │   citation check,      │   │
│  │   reranker)  │  │   structured │  │   hallucination rate)  │   │
│  │              │  │   output)    │  │                        │   │
│  └──────────────┘  └──────────────┘  └────────────────────────┘   │
└─────────────────────────────┬───────────────────────────────────────┘
                              │ SQL / ORM
┌─────────────────────────────▼───────────────────────────────────────┐
│              Database  (SQLite dev / PostgreSQL prod)               │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 2. Django Application Breakdown

### 2.1 `accounts`
- Custom `User` model extending `AbstractUser`.
- `role` field: `ADMIN | PROSECUTION | DEFENCE | REVIEWER | RESEARCH`.
- Permission helpers: `can_view_case(user, case)`, `can_upload(user, case)`, etc.
- Token-based auth (DRF SimpleJWT).

### 2.2 `cases`
- `Case`: unique ID (UUID), title, category, court, jurisdiction, stage, parties,
  legal-version context, timestamps.
- `CaseParty`: name, role (accused / complainant / victim / other), representative.
- `CaseStage`: ordered stages (FIR_REGISTERED → INVESTIGATION → CHARGE_FRAMING →
  TRIAL → JUDGMENT → APPEAL).
- `ProceduralEvent`: dated entry in case timeline (not AI-generated).
- `DisputedIssue`: factual or legal issue, status, linked submissions, version.

### 2.3 `documents`
- `CaseDocument`: case FK, file field (original), extracted-text field, document type,
  uploader, upload time, SHA-256 hash, extraction status, page count.
- `DocumentPage`: document FK, page number, raw text, extraction confidence, error notes.
- `ExtractionCorrection`: page FK, original text, corrected text, corrector, timestamp.
- Document types: FIR, COMPLAINT, POLICE_REPORT, PETITION, WITNESS_STATEMENT,
  COURT_ORDER, DOCUMENTARY_EVIDENCE, ELECTRONIC_EVIDENCE, FORENSIC_REPORT, OTHER.

### 2.4 `legal_sources`
- `Act`: name, year, short code (BNS / BNSS / BSA), source URL, access date, version.
- `Section`: act FK, section_id, heading, statutory_text, plain_explanation
  (AI-generated, clearly labelled), ingredients, exceptions, punishment, status
  (EXTRACTED | HUMAN_REVIEWED | UNVERIFIED).
- `Amendment`: section FK, description, effective date, source URL.
- `Judgment`: court, date, citation, relevant_passage, source URL, precedential status,
  verification status.

### 2.5 `evidence`
- `EvidenceItem`: case FK, category, description, file ref, source info, date collected,
  party relying on it, procedural status, AI summary (labelled), review status.
- `ChainOfCustodyEvent`: evidence FK, event type, actor, timestamp, notes.
- `EvidenceIntegrityRecord`: hash algorithm, hash value, file size, recorded at.

### 2.6 `witnesses`
- `Witness`: case FK, name (anonymisable), role, contact info, access restrictions.
- `WitnessStatement`: witness FK, version, source document, examination type
  (CHIEF | CROSS | RE_EXAMINATION | WRITTEN), text excerpt, date, provenance.
- `StatementInconsistency`: witness FK, statement_a FK, statement_b FK, passage_a,
  passage_b, AI explanation, human resolution.

### 2.7 `submissions`
- `Submission`: case FK, party (PROSECUTION | DEFENCE | COURT | AMICUS), type
  (PETITION | WRITTEN_SUBMISSION | ARGUMENT | REPLY | OTHER), document FK,
  filed date, stage, version.
- `Claim`: submission FK, claim text, legal arguments, evidence refs, witnesses refs,
  AI extracted (bool).
- `LegalCitation`: submission FK / claim FK, act, section, verbatim text, verified (bool).

### 2.8 `analysis`
- `CaseAnalysis`: case FK, version number, stage, trigger (new submission / new evidence
  / manual), model version, embedding model, retrieval sources (JSON), created at.
- `AnalysisFinding`: analysis FK, finding type (AGREED_FACT | DISPUTED_FACT |
  EVIDENCE_LINK | LEGAL_INGREDIENT | EXCEPTION | PROCEDURAL_Q | MISSING_INFO |
  COUNTERARGUMENT | UNCERTAINTY), text, source refs (JSON), confidence.

### 2.9 `reports`
- `DecisionSupportReport`: case FK, analysis FK, version, stage, generated at, status
  (DRAFT | REVIEWED | FINALISED).
- `ReportSection`: report FK, section number, section title, content (AI text + sources).

### 2.10 `reviews`
- `ReviewSession`: report FK, reviewer FK, started at, completed at, overall status.
- `ReviewFinding`: session FK, analysis_finding FK, action (ACCEPT | REJECT | EDIT |
  FLAG_HALLUCINATION | MARK_UNCERTAIN), original text, revised text, reason, timestamp.

### 2.11 `audit`
- `AuditEvent`: table name, object id, action, actor FK, timestamp, diff JSON, reason.
  Append-only. Never updated or deleted.

---

## 3. AI Layer

### 3.1 `ai/extraction/`
| File | Responsibility |
|------|---------------|
| `extractor.py` | Dispatcher: detects file type and routes to PDF or DOCX extractor |
| `pdf_extractor.py` | PyMuPDF page-by-page extraction; detects text-free pages |
| `docx_extractor.py` | python-docx paragraph + table extraction |
| `ocr_adapter.py` | Optional EasyOCR wrapper; activated by `USE_OCR=true` in settings |
| `models.py` | `ExtractionResult` dataclass (pages, errors, metadata) |

### 3.2 `ai/embeddings/`
| File | Responsibility |
|------|---------------|
| `encoder.py` | `EmbeddingEncoder` base class + `SentenceTransformerEncoder` |
| `indexer.py` | Build and save FAISS index from a list of passages |
| `loader.py` | Load persisted FAISS index + passage store |

### 3.3 `ai/retrieval/`
| File | Responsibility |
|------|---------------|
| `bm25_index.py` | Wrap rank-bm25; build and query keyword index |
| `faiss_retriever.py` | Query FAISS index; return top-k passages with scores |
| `hybrid_retriever.py` | Combine BM25 + FAISS results, normalise scores, merge |
| `reranker.py` | Optional cross-encoder reranker (replaceable) |

### 3.4 `ai/llm/`
| File | Responsibility |
|------|---------------|
| `base_adapter.py` | `LLMAdapter` abstract base class |
| `local_adapter.py` | llama-cpp-python wrapper for local GGUF models |
| `api_adapter.py` | OpenAI-compatible REST API adapter |
| `mock_adapter.py` | Deterministic mock for tests |

### 3.5 `ai/prompts/`
| File | Responsibility |
|------|---------------|
| `templates.py` | Stage-aware prompt templates (FIR stage, charge framing, trial, etc.) |
| `structured_output.py` | Pydantic schemas for required structured LLM output fields |

### 3.6 `ai/evaluation/`
| File | Responsibility |
|------|---------------|
| `retrieval_eval.py` | Precision@k, Recall@k, MRR for retrieval |
| `citation_checker.py` | Verify that cited sections exist in the legal knowledge base |
| `hallucination_detector.py` | Flag model-generated claims not grounded in retrieved text |

---

## 4. Data Flow: Document Upload → Text Extraction

```
Client
  │ POST /api/documents/upload/  (multipart: file, case_id, doc_type)
  ▼
documents.views.DocumentUploadView
  │ validate permissions (accounts)
  │ save CaseDocument record (hash file)
  ▼
tasks.extract_document_text(document_id)   ← called synchronously in Phase 1
  │                                           (Celery task in later phases)
  ▼
ai.extraction.extractor.extract(file_path, mime_type)
  │ returns ExtractionResult(pages=[PageResult(...), ...], errors=[...])
  ▼
documents.services.save_extraction(document_id, result)
  │ creates DocumentPage rows
  │ updates CaseDocument.extraction_status
  ▼
Response: { document_id, page_count, extraction_status, errors }
```

---

## 5. Data Flow: Legal Retrieval

```
Trigger: new submission or manual request
  │
analysis.services.run_retrieval(case_id, query_text)
  ▼
ai.retrieval.hybrid_retriever.retrieve(query, top_k=20)
  ├── ai.retrieval.bm25_index.query(query, top_k)
  └── ai.retrieval.faiss_retriever.query(embedding, top_k)
       └── ai.embeddings.encoder.encode(query)
  │
  ▼ merged, deduplicated, scored passages
  │
legal_sources.models.Section.objects.filter(id__in=passage_ids)
  │ annotates with verification status
  ▼
Return: [{ section_id, act, heading, text, source_url, verified, score }]
```

---

## 6. API Endpoints (Phase 1)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/auth/register/` | Register user (demo) |
| POST | `/api/auth/login/` | Obtain JWT tokens |
| POST | `/api/auth/token/refresh/` | Refresh access token |
| GET | `/api/cases/` | List cases accessible to current user |
| POST | `/api/cases/` | Register new case |
| GET | `/api/cases/{id}/` | Retrieve case detail |
| PATCH | `/api/cases/{id}/` | Update case metadata |
| GET | `/api/cases/{id}/documents/` | List documents for a case |
| POST | `/api/documents/upload/` | Upload document + trigger extraction |
| GET | `/api/documents/{id}/` | Document metadata + extraction status |
| GET | `/api/documents/{id}/pages/` | All extracted pages for a document |
| GET | `/api/documents/{id}/pages/{page_num}/` | Single page text |

---

## 7. Role-Based Access Matrix (Phase 1)

| Action | ADMIN | PROSECUTION | DEFENCE | REVIEWER | RESEARCH |
|--------|-------|-------------|---------|----------|----------|
| Register case | ✅ | ✅ | ✅ | ✅ | ✅ |
| View all cases | ✅ | ❌ | ❌ | ✅ | ❌ |
| View own cases | ✅ | ✅ | ✅ | ✅ | ✅ |
| Upload document | ✅ | ✅ | ✅ | ❌ | ❌ |
| View extracted text | ✅ | ✅ | ✅ | ✅ | ✅ |
| Correct extraction | ✅ | ❌ | ❌ | ✅ | ❌ |
| Manage users | ✅ | ❌ | ❌ | ❌ | ❌ |

---

## 8. Database Relationships (simplified ER)

```
User ──< CaseParty >── Case ──< CaseDocument ──< DocumentPage
                        │                              │
                        ├──< EvidenceItem              └── ExtractionCorrection
                        ├──< Witness ──< WitnessStatement
                        ├──< Submission ──< Claim ──< LegalCitation
                        ├──< ProceduralEvent
                        ├──< DisputedIssue
                        └──< CaseAnalysis ──< AnalysisFinding
                                │
                         DecisionSupportReport ──< ReportSection
                                │
                          ReviewSession ──< ReviewFinding

AuditEvent  (points to any model via GenericForeignKey)
```

---

## 9. Configuration Strategy

All environment-sensitive and model-specific values live in `.env` (never committed).
Django settings read them via `python-decouple`.

Key config groups:
- `DATABASE_URL` — switch between SQLite and PostgreSQL without code change.
- `LLM_BACKEND` — `mock | local_gguf | api` (default: `mock` for tests).
- `LLM_MODEL_PATH` — path to local GGUF file.
- `LLM_API_URL` / `LLM_API_KEY` — for hosted adapter.
- `EMBEDDING_MODEL` — HuggingFace model ID or local path.
- `FAISS_INDEX_PATH` — path to persisted FAISS index.
- `USE_OCR` — `true | false`.
- `MEDIA_ROOT` — uploaded file storage location.

---

## 10. Design Principles

1. AI components import Django models but Django views never import AI internals directly;
   they call `services.py` in each app.
2. Every AI finding carries a `source_refs` JSON field: list of `{type, id, passage,
   url, verified}` objects.
3. Versioning: analyses and reports are append-only. Corrections create new rows.
4. The audit log is written inside Django signals for all model save/delete events.
5. The LLM adapter is injected at call time, making it trivially replaceable in tests
   and configuration.
6. No model weights are committed to the repository. Model setup is documented in
   `docs/model_setup.md`.

---

## 11. Dataset Module Architecture

### 11.1 New Django App: `apps/datasets/`

Four annotation schema models with consistent fields (reviewer_status, split, annotation_version):

| Model | Purpose | Labels |
|-------|---------|--------|
| `LegalNERAnnotation` | NER tags on legal documents | 10 NER types |
| `EvidenceClaimRelationship` | Evidence ↔ claim links | 5 relationship types |
| `ContradictionExample` | Contradiction detection examples | 5 contradiction types |
| `RetrievalBenchmarkItem` | Retrieval evaluation queries | 6 query types |

All models follow the same pattern:
- `reviewer_status`: UNREVIEWED / REVIEWED / REJECTED / NEEDS_REVISION
- `split`: TRAIN / VALIDATION / TEST / UNSPLIT
- Reviewed labels are never mixed with unreviewed LLM suggestions in evaluation.

### 11.2 New AI Module: `ai/extraction/section_parser.py`

```
ExtractionResult.pages[i].text  →  parse_legal_text()  →  ParseResult
                                         │
                            ┌────────────┼────────────┐
                            ▼            ▼            ▼
                     ParsedSection   warnings     errors
                    (section_num,  (preamble,   (no sections,
                     heading,       large gap)   OCR needed)
                     text, pages,
                     subsections,
                     is_uncertain)
```

Section boundary detection strategy:
1. Primary: `^\s*(?:Section\s+)?(\d+(?:\(\d+\))?)\s*\.\s*` (matches "1.", "303.", "Section 115(2).")
2. Fallback: `^\s*(\d{1,4})\s+([A-Z][^\d]{10,})` for PDFs that lost periods
3. Uncertain flags: text < min_length, numbering gap > 50, heading > 500 chars

### 11.3 New AI Module: `ai/evaluation/retrieval_eval.py`

```
RetrievalBenchmarkItem (REVIEWED only)
          │
          ▼
run_hybrid_search(query, all_sections, top_k)   ← existing retrieval pipeline
          │
          ▼
QueryResult per query:
  Recall@{1,3,5,10}, Precision@{1,3,5,10}, MRR,
  citation_correct, no_answer_correct
          │
          ▼
EvaluationReport:
  mean metrics, coverage, by_query_type breakdown
```

### 11.4 Dataset Pipeline Data Flow

```
Official PDF/DOCX
       │
       ├─ scripts/ingest_legal_pdf.py
       │      ├─ ai/extraction/extractor.py  → raw text per page
       │      ├─ ai/extraction/section_parser.py → ParsedSection list
       │      └─ apps/legal_sources/models.Section (upsert, EXTRACTED status)
       │
       ├─ scripts/export_legal_dataset.py → JSON / CSV / JSONL
       │
       ├─ scripts/validate_legal_dataset.py → validation report
       │
       ├─ scripts/export_manifest.py → data/manifests/manifest_vX.json
       │
       └─ scripts/generate_synthetic_cases.py → data/raw/synthetic_cases/
```

### 11.5 Data Directory Layout

```
data/
    raw/
        legal_acts/          — original PDF/DOCX files (not git-tracked)
        judgments/           — judgment documents
        synthetic_cases/     — generated synthetic case files
    processed/
        legal_sections/      — JSON/JSONL/CSV exports
        judgment_passages/   — judgment extraction outputs
        extracted_documents/ — page-level text extractions
    labelled/
        legal_ner/           — NER annotation exports
        evidence_claims/     — evidence-claim relationship exports
        contradictions/      — contradiction example exports
    evaluation/
        retrieval/           — retrieval evaluation reports
        extraction/          — extraction evaluation reports
    manifests/               — dataset version manifest JSON files
    validation_reports/      — ingestion and validation reports
```

---

_Architecture version: 2.0 — Dataset Module added._
