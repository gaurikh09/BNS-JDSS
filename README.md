# BNS-JDSS: Bharatiya Nyaya Sanhita Judicial Decision Support System

BNS-JDSS is a web application that helps a reviewer work through an Indian criminal case under the new criminal laws (BNS, BNSS and BSA, 2023).
It reads the case documents, retrieves the relevant sections of the three Acts in English and Hindi, and drafts an analysis whose legal citations are checked against the statute text.
A human reviewer accepts or rejects each AI finding, and every action is written to an audit log.

> **Disclaimer.** This is an educational prototype built as a university project. It is not a judicial order, legal advice or a substitute for a court, and it must not be used in real proceedings. All case data in the repository and in the demo is synthetic. The statute text is taken from official sources but has not been fully human-verified.

## Features

- **Hybrid retrieval** over all sections of BNS, BNSS and BSA: BM25 plus BGE-M3 dense vectors (FAISS) with a bge-reranker-v2-m3 cross-encoder on the top candidates.
- **Bilingual English and Hindi**: Hindi queries match the official Hindi text of the Acts, and the whole interface can be switched between English and Hindi.
- **Case workflow with five roles**: Admin, Prosecution, Defence, Reviewer and Research, with role-based access to cases, submissions, analysis and reports.
- **Document intake**: PDF, DOCX and text upload, OCR for scanned files, extraction of claims from prosecution and defence submissions, and a prompt-injection check on uploaded text.
- **Citation verification**: each section cited in an analysis or report is checked against the knowledge base, and unverifiable citations are flagged.
- **Review screens**: reviewers accept, reject or correct AI findings; a separate Hindi review queue lets a person check each OCR-read Hindi section against its page image.
- **Similar cases**: finds the cases already in the system that resemble a new one, using the same embeddings as section search, and shows the sections analysed there.
- **Evidence timeline and contradiction graph**: events and statements on a timeline, with links between prosecution and defence claims that conflict.
- **Audit log and reports**: an append-only audit trail and exportable decision-support reports (PDF).

## Architecture

- **Backend**: Django 5 and Django REST Framework, JWT authentication, SQLite for development (PostgreSQL optional).
- **Apps** (`apps/`): `accounts`, `cases`, `documents`, `evidence`, `witnesses`, `submissions`, `legal_sources`, `retrieval`, `analysis`, `reports`, `reviews`, `audit`, `datasets`, `hindi_review`.
- **AI layer** (`ai/`): `extraction` (PDF/DOCX/OCR, section parser, Hindi OCR, NER, injection detector), `embeddings` and `retrieval` (BM25, FAISS, hybrid scoring, re-ranker), `llm` (adapters for Ollama or any OpenAI-compatible API, a local GGUF model, or a deterministic mock), `prompts`, `evaluation`.
- **Models**: BAAI/bge-m3 embeddings, BAAI/bge-reranker-v2-m3 re-ranker, Qwen2.5-7B-Instruct served by Ollama as `bns-qwen25-7b`. No model was trained from scratch; the hybrid weight and re-ranker settings were tuned on the evaluation sets in `data/validation/`.
- **Frontend**: server-rendered Django templates (`templates/`) with Bootstrap, vis-network and vis-timeline in `static/`; translations in `locale/hi/`.
- **Pipeline**: upload, text extraction (OCR if needed), claim extraction, hybrid section retrieval, LLM analysis, citation verification, human review, report.

## Measured results

These numbers come from the evaluations stored in `data/validation/` and described in the paper (`paper/bns_jdss_ieee.pdf`).

| Measure | Result |
|---|---|
| Held-out MRR, hybrid retrieval | 0.855 |
| Held-out MRR, with re-ranker | 0.902 |
| Held-out Recall@5 | 1.00 |
| Sections in the knowledge base | 1,059 (BNS, BNSS, BSA) |
| Sections with Hindi text | 745 |
| Hindi OCR word accuracy (30-section sample) | 99.1% |
| Automated tests | 793 |

The query sets are small and written by the authors, so the retrieval figures are indicative and not a general benchmark.

## Setup

Requirements: Python 3.11 or newer, Git. Optional: Ollama (LLM), Tesseract 5 with Hindi data (Hindi OCR), a GPU (faster embeddings).

```powershell
git clone https://github.com/gaurikh09/BNS-JDSS.git
cd BNS-JDSS
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env              # Linux/macOS: cp .env.example .env
```

Edit `.env` and set `SECRET_KEY` to a long random value. With `LLM_BACKEND=mock` and an empty `EMBEDDING_MODEL` the app and the tests run without downloading any model.

```powershell
python manage.py migrate
python scripts/create_demo_users.py   # one demo user per role; credentials are printed by the script
python manage.py runserver
```

Open http://127.0.0.1:8000/. API docs are at `/api/docs/`.

### Rebuild the knowledge base and indexes

To build the knowledge base from scratch instead of using the snapshot below, start from the three English Act PDFs in `pdfs/`. The Hindi page extracts are not in the repository (see "Hindi text"):

```powershell
python scripts/ingest_legal_pdf.py --file pdfs/bns.pdf  --act-code BNS  --act-name "Bharatiya Nyaya Sanhita" --act-year 2023
python scripts/ingest_legal_pdf.py --file pdfs/bnss.pdf --act-code BNSS --act-name "Bharatiya Nagarik Suraksha Sanhita" --act-year 2023
python scripts/ingest_legal_pdf.py --file pdfs/bsa.pdf  --act-code BSA  --act-name "Bharatiya Sakshya Adhiniyam" --act-year 2023
python manage.py build_legal_index --granularity window
```

Parsed sections are also available as JSONL in `data/processed/`. Run `python scripts/ingest_legal_pdf.py --help` for all options and `docs/DEPLOYMENT.md` for the full procedure.

### Ready-made database snapshot (fastest start)

Instead of rebuilding, restore the working database, both retrieval indexes and the synthetic case documents from the snapshot in the repository:

```powershell
python scripts/restore_snapshot.py
python scripts/create_demo_users.py
python manage.py runserver
```

The snapshot (data/snapshot/bns_jdss_snapshot.zip, about 21 MB) holds 1,059 sections with their Hindi text, 18 synthetic cases with analyses and reports, the English and Hindi FAISS indexes and the uploaded case files. Browser sessions were removed, the two real team accounts were anonymised, and every password except the five seeded demo users was disabled. The BM25 index files in it are Python pickles, so restore only a snapshot you trust, such as this repository.

### Hindi text

Download the official Hindi PDFs listed in `pdfs/hindi/sources.json` (see `pdfs/hindi/README.md`) into `pdfs/hindi/`, install Tesseract with the `hin` data, then:

```powershell
python manage.py migrate legal_sources
python manage.py import_hindi_sections --backup --build-index
python manage.py build_legal_index --hindi-only --force
```

Tesseract: install Tesseract 5 and download `hin.traineddata` (tessdata_best) into `data/tessdata/`, or set `TESSERACT_CMD` and `TESSDATA_DIR` in `.env`. Details are in `docs/HINDI_DATA.md`; the review queue is described in `docs/HINDI_REVIEW.md`.

### Local LLM with Ollama

```powershell
ollama pull qwen2.5:7b-instruct
ollama create bns-qwen25-7b -f data/ollama/bns-qwen25-7b.Modelfile
```

Then set `LLM_BACKEND=api`, `LLM_API_URL=http://localhost:11434/v1`, `LLM_API_KEY=ollama` and `LLM_MODEL_NAME=bns-qwen25-7b` in `.env`. See `docs/MODEL_CONFIGURATION.md` for the other settings, including the embedding and re-ranker models.

### Tests

```powershell
pytest tests/
```

## Repository layout

| Path | Content |
|---|---|
| `apps/`, `config/`, `ai/` | Django apps, settings, retrieval and LLM code |
| `templates/`, `static/`, `locale/` | Frontend, assets and Hindi translations |
| `scripts/` | Ingestion, evaluation and data-building scripts |
| `data/processed/`, `data/raw/`, `data/validation/` | Parsed Acts, synthetic cases, evaluation results (JSON/CSV) |
| `data/ollama/` | Ollama Modelfiles |
| `pdfs/` | English Act PDFs and the Hindi source list |
| `tests/` | Automated tests |
| `docs/`, `paper/` | Project report, presentation, feature notes, IEEE-style paper |

## Team

GLA University, Mathura.

| Name | Roll number |
|---|---|
| Aryan Gupta | 2415800019 |
| Gauri Khandelwal | 2415800033 |
| Ayush Agrawal | 2415800024 |
| Devang Mittal | 2415800030 |

- Project guide: Dr. Rahul Moriwal
- Course coordinator: Dr. Ruby Panwar
