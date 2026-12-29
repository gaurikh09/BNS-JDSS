# Bilingual features (English + हिंदी)

Four parts were added: bilingual search results, bilingual cited provisions in analyses, reports and the PDF, a Hindi interface toggle, and Hindi case input. English stays the authoritative text. Hindi statute text always comes from `Section.title_hi` / `text_hi` (official Gazette text, OCR-extracted, status `verified`). It is never machine-translated. The database was backed up first (`data/backups/db_before_hindi_20261209_203040.sqlite3`).

## A. Search results in both languages
`templates/frontend/legal_search.html`: every result card shows the English snippet and the Hindi snippet side by side (`col-md-6`, stacked on small screens), labelled English / हिंदी, with `lang="hi"`. Where Hindi is missing, the card shows a muted "Hindi text not available (flagged for review)". The English-authoritative note stays. The old "हिंदी" collapse button was removed.

## B. Hindi in case analysis and reports
- `apps/legal_sources/bilingual.py` builds one payload per cited section: English text plus `title_hi` / `text_hi` from the DB, only when `hindi_display_ok`.
- New read-only API fields, all additive:
  - `cited_sections` on analysis findings and report sections, built from `source_refs` entries of type `section`;
  - `cited_section` on legal citations, built from `verified_section`.
- UI: the analysis findings, the report sections and the submission citations show an expandable bilingual block (`<details>`, English | हिंदी columns) through `citedSectionsHtml()` in `static/js/api.js`.
- PDF: `apps/reports/pdf.py` was rewritten to use PyMuPDF's HTML Story (MuPDF + HarfBuzz). It shapes Devanagari, which ReportLab did not. It embeds the bundled **Noto Sans** and **Noto Sans Devanagari** (SIL OFL) from `static/fonts/`. A "Cited provisions / उद्धृत प्रावधान" block lists every cited section:
  - short sections are shown side by side;
  - long sections are stacked (English, then हिंदी), because a table row cannot break across pages.
  - Box backgrounds were removed, because MuPDF repainted them at the top of later pages.
- The HTML export carries the same block.
- Report language: `?lang=both|en|hi` on `/export/pdf/` and `/export/html/`. The reports page has a selector, and the default is Both. The LLM narrative stays in English.
- Shaping was verified two ways. First, by rendering the pages to PNG and checking them by eye: "हत्या करने का प्रयत्न", "दण्ड", "दण्डनीय", "प्रक्रिया" and "उद्घोषित" have correct conjuncts and matras. Second, by a test (`test_pdf_devanagari_is_shaped`) that OCRs the rendered page with Tesseract `hin` and requires हत्या, प्रक्रिया and दण्ड.

## C. Hindi interface toggle
- Settings:
  - `LocaleMiddleware`;
  - `LANGUAGES = [('en','English'),('hi','हिंदी')]`;
  - `LOCALE_PATHS`;
  - the i18n context processor;
  - `/i18n/setlang/` (`set_language`) and `/jsi18n/` (JavaScript catalog).
- All 19 frontend templates use `{% load i18n %}` and `{% trans %}` (480 template strings). `<html lang>` follows the active language.
- Text that JavaScript builds in the browser is translated in two ways. `static/js/i18n.js` translates exact-match strings with the `djangojs` catalog (714 entries). Stored data never matches a catalog entry, so it is left unchanged. New code calls `gettext()` directly.
- The translations are in `scripts/hi_translations_ui.py` and `scripts/hi_translations_js.py` and use the official legal terms (अभियोजन, बचाव पक्ष, साक्ष्य, गवाह, धारा, समीक्षक, मामला, दावा, विश्लेषण, रिपोर्ट, अभियुक्त, परिवादी, आरोप-पत्र, विचारण, जमानत, संज्ञेय/अजमानतीय).
- `scripts/build_locale.py` writes `locale/hi/LC_MESSAGES/django.po` and `djangojs.po` and compiles both to `.mo` with GNU `msgfmt` (`C:\MinGW\bin\msgfmt.exe`). Untranslated by design: `.env`, `.env.example`, a shell command block, and the 2-letter avatar initials.
- An EN | हिंदी toggle (`templates/frontend/_lang_toggle.html`) appears in the top bar, on the landing page and on the login page. The choice persists in the `django_language` cookie. API field names and stored data do not change; a test checks this.
- Layout in Hindi:
  - sidebar labels and buttons wrap instead of overflowing;
  - `letter-spacing` and uppercase are turned off, because letter-spacing breaks conjuncts (it showed as "म ा म ल े" in the stat cards before the fix);
  - Noto Sans Devanagari is served as a web font.

## D. Hindi case input
- `ai/extraction/language.py`: a text is Hindi when at least 30 % of its letters are Devanagari. Hinglish stays on the English path.
- `apps/submissions/services._llm_extract_claims_hi` uses the Hindi prompt `claim_extraction_prompt_hi`. The prompt keeps each claim's original Hindi text verbatim and asks for an English gloss.
- `ai/extraction/hindi_claims.check_hindi_claims` checks every claim against the source text: an exact or ≥ 0.92 fuzzy span match sets `span_verified`. Glosses written in Devanagari are dropped.
- Fallback: if fewer than 70 % of the claims match the source, a second prompt runs. It extracts claims in English and keeps the Hindi `source_passage`, and the better of the two results is kept.
- Missing glosses are requested once more through `gloss_prompt`.
- New fields:
  - `Claim.language`, `Claim.claim_text_en` and `Claim.span_verified`;
  - `Submission.input_language` and `Submission.extraction_warning`;
  - migration `submissions/0003_hindi_input_fields`, which is additive.
- The UI always shows a warning for Hindi input. The "unreliable" wording appears when the span check fails. It also shows a हिंदी badge per claim, a "Not found in the original text" badge for unverified spans, and labels the English gloss "AI, unverified".
- Retrieval: `apps/retrieval/services.search_bilingual` runs the existing Devanagari path (Hindi BM25 + Hindi dense index + glossary) on the Hindi claims and the English path on the glosses, then merges the two lists by reciprocal rank fusion (`merge_ranked`, with `matched_by` on each result). Case analysis uses this path when a case has Hindi claims. English cases search exactly as before.
- OCR: when `OCR_LANGUAGES` contains `hi` (the default is now `en,hi`) and Tesseract has `hin` data, scanned PDFs are OCR'd with Tesseract `hin+eng` (`data/tessdata`). The manual OCR endpoint accepts Tesseract when EasyOCR is not installed.
- Prompt injection: Devanagari patterns for override, role and outcome attacks were added, with NFC normalisation. An ordinary Hindi complaint gives no hit.
- TXT/DOCX: text is read with a BOM-safe decode, and chunking no longer cuts inside a Devanagari word.

### Evaluation with the real model (`bns-qwen25-7b` via Ollama)
`scripts/eval_hindi_case_input.py` ran 6 synthetic complaints (`scripts/hindi_eval_cases.py`, invented people). The results are in `data/validation/hindi_case_input_eval.json`. The implementing agent judged fidelity by reading each claim against the Hindi source. No lawyer or native-speaker review was done.

| Case | Expected | Claims (span-verified) | Hindi claims faithful? | English gloss | Rank of expected (merged / Hindi only / English only / raw text, no LLM) | Time (s) |
|---|---|---|---|---|---|---|
| theft | BNS 303 | 8 (8) | yes; 1 is the address line | 2 errors ("Calpnic", "seized") | **1** / 2 / 3 / 6 | 473 |
| murder | BNS 103/101 | 9 (9) | yes; 3 are header lines | **poor**: axe→"sickle", invented "unconscious", wrong speaker | **3** (BNS 101) / 3 / 14 / 3 | 584 |
| cheating | BNS 318 | 5 (5) | verbatim but **incomplete**: the key fact (plot not his, forged papers) is missing | dropped "forged" | **1** / 2 / 1 / 4 | 160 |
| hurt | BNS 115 | 6 (6) | yes, complete | good | miss (BNS 118 at 5) | 195 |
| intimidation | BNS 351 | 6 (6) | yes | **wrong** meaning of the threat | **1** / 1 / 1 / 1 | 152 |
| robbery | BNS 309 | 7 (7) | yes, complete | good, minor slips | **1** / 1 / 1 / 1 | 161 |

**Results:**
- Expected section in the top 5: merged 5/6, Hindi only 5/6, English only 4/6, raw Hindi text 4/6.
- Expected section at rank 1: merged 4/6.
- Mean end-to-end time: 287 s. The pytest suite was running on the same CPU during part of the run; extraction alone took 44–81 s.

**Honest reading.**
- The model copies Hindi claims faithfully. All 41 claims were found verbatim, so the fallback never ran. It does count headings as claims and missed one key fact.
- Its English glosses are wrong in 4 of 6 cases, so the UI marks them "AI, unverified" and the warning says to use the Hindi text.
- Retrieval for BNS 115 (hurt) failed in every mode.

**Run 1, before the fixes:**
- The Devanagari query used the first two claims, which were often header lines.
- Many glosses were empty.
- Merged top-5 was 4/6 and rank 1 was 2/6.

The query fix skips claims shorter than 40 characters and uses up to 5 claims per party. A second LLM call now fills in missing glosses.

## Files changed
- New:
  - `apps/legal_sources/bilingual.py`, `ai/extraction/language.py`, `ai/extraction/hindi_claims.py`
  - `static/js/i18n.js`, `static/fonts/*` (Noto Sans, Noto Sans Devanagari, regular and bold)
  - `templates/frontend/_lang_toggle.html`, `locale/hi/LC_MESSAGES/{django,djangojs}.{po,mo}`
  - `apps/submissions/migrations/0003_hindi_input_fields.py`
  - `scripts/build_locale.py`, `scripts/hi_translations_ui.py`, `scripts/hi_translations_js.py`
  - `scripts/eval_hindi_case_input.py`, `scripts/hindi_eval_cases.py`, `scripts/hindi_eval_judgements.json`
  - `data/i18n_strings.json`, `data/validation/hindi_case_input_eval.json`
  - `tests/test_bilingual_features.py`
- Modified:
  - `config/settings/base.py`, `config/urls.py`, `config/frontend_views.py`
  - `apps/reports/pdf.py` (rewritten), `apps/reports/services.py`, `apps/reports/views.py`, `apps/reports/serializers.py`
  - `apps/analysis/serializers.py`, `apps/analysis/services.py`
  - `apps/submissions/models.py`, `apps/submissions/services.py`, `apps/submissions/serializers.py`
  - `apps/retrieval/services.py`, `apps/documents/views.py`
  - `ai/prompts/templates.py`, `ai/extraction/injection_detector.py`, `ai/extraction/ocr_adapter.py`, `ai/extraction/extractor.py`, `ai/extraction/docx_extractor.py`
  - `static/js/api.js`, `static/css/bns-jdss.css`, all `templates/frontend/*.html`
  - `docs/HINDI_DATA.md`
- English section text, `docs/report_build`, `paper/` and `E:\Scholarship` were not touched. No data was deleted.

## Tests
767 passed: the earlier 727 plus 40 new tests in `tests/test_bilingual_features.py`. Before this work the suite had 710 tests, and 727 passed after the first round of changes. The new tests cover:
- the i18n toggle and its cookie, and Hindi rendering of 8 pages;
- the JS catalog, and that API fields do not change;
- bilingual citation payloads, the serializers and the HTML block;
- the PDF font and the Tesseract-checked shaping, plus the `lang` parameter;
- language detection;
- Hindi claim parsing with a mocked LLM, including the fallback and the English path;
- Hindi injection patterns;
- RRF merging and the bilingual search;
- Tesseract `hin` OCR routing.

## Screenshots (`docs/report_assets/hindi_ui/`, real browser via agent-browser)
1. `01_login_hi.png`: login page in Hindi with the EN | हिंदी toggle.
2. `02_dashboard_sidebar_hi.png`: dashboard and sidebar in Hindi (admin).
3. `03_case_page_hi.png`: case page in Hindi.
4. `04_search_hatya_bilingual.png`: search for "हत्या की सजा"; result cards show English and हिंदी side by side.
5. `05_report_cited_provisions_bilingual.png`: report §4 with the bilingual cited-provisions block.
6. `07_pdf_bns109_hatya_dand_page.png`: exported PDF page with BNS 109 in shaped Devanagari (हत्या, दण्ड) and a "Hindi text not available" cell for BNS 115.
7. `08_pdf_bnss356_prakriya_page.png`: PDF page with BNSS 356 (प्रक्रिया, उद्घोषित).
8. `09_hindi_complaint_form.png`, `10_hindi_submission_listed.png`, `11_hindi_complaint_extracted_claims.png`: a Hindi complaint was submitted and 8 claims were extracted, with the warning, हिंदी badges and the "AI, unverified" English gloss.
9. `12_dashboard_en_after_toggle_prosecution.png`: prosecution user switched back to English.

The reviewer account was used for API PDF export; admin and prosecution were used in the browser.
