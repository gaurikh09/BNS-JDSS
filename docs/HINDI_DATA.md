# Official Hindi section text (BNS, BNSS, BSA)

Each `legal_sources.Section` row can carry the official Hindi (Devanagari) text of its section. The English text stays authoritative for every analysis step (LLM prompts, rules, English retrieval). The Hindi text is a display and retrieval aid. Hindi text is never machine-translated, paraphrased or produced by an LLM.

## Sources

The files come from India Code, the Legislative Department repository (`indiacode.nic.in` now redirects to `indiacode.gov.in`). They are the original bitstreams attached to the central Act records of the Ministry of Home Affairs. The Gazette of India Extraordinary editions on egazette.gov.in (250882, 250883, 250884) were checked first, but they carry only the English text. `pdfs/hindi/README.md` lists, per file, the URL, retrieval date, SHA-256, size, page count and probe result. `pdfs/hindi/sources.json` is the input for `scripts/write_hindi_readme.py`, which refuses any non-government or non-HTTPS URL.

| Act | File | Pages |
|---|---|---|
| BNS 2023 (45 of 2023) | `pdfs/hindi/bns_hi.pdf` | 145 |
| BNSS 2023 (46 of 2023) | `pdfs/hindi/bnss_hi.pdf` | 319 |
| BSA 2023 (47 of 2023) | `pdfs/hindi/bsa_hi.pdf` | 61 |

## Extraction method and why

All three PDFs were made with "Microsoft: Print To PDF". The Devanagari glyphs have no ToUnicode map, so the text layer contains no Devanagari code points at all, only Latin digits and punctuation. The per-page probe (`ai/extraction/hindi_quality.probe_page`) classified every page as `empty`. No legacy-font converter is used, because the glyphs cannot be mapped without a validated per-font table. All 525 pages are therefore OCR'd with **Tesseract 5.4 `hin` (tessdata_best)**, kept in `data/tessdata` (settings `TESSERACT_CMD`, `TESSDATA_DIR`).

The pipeline (`ai/extraction/hindi_ocr.py`, `hindi_sections.py`, `apps/legal_sources/hindi_import.py`) works as follows:

1. Each page is rendered at 300 dpi and binarised; the light IndiaCode watermark is dropped. The body column and both margin columns are OCR'd separately, so the marginal heading is read on its own.
2. The text layer still holds the Latin digits and the bold section numbers at their exact positions. OCR words without Devanagari (for example `(1)` read as `(|)`) are replaced by the text-layer token at the same place. Section numbers, item numbers and other number words are re-read with Tesseract `eng` and a digit whitelist, because `hin` misreads a leading 1 as 4.
3. A small fixed table maps systematic glyph misreadings of this font back to the printed form: `दूवारा`→`द्वारा`, `सद्श`→`सदृश`, `चिहन`→`चिह्न`, `इष्टांत`→`दृष्टांत`, `(हा)`→`(ii)`, and a danda read after a digit → `1`. All entries are in `hindi_ocr.FIXES`. No wording is changed beyond these glyph mappings and whitespace joins.
4. Sections are split at the bold "N." anchors under a sequence rule. The next expected number is accepted. A jump of up to 5 is accepted only next to a marginal heading, and the skipped numbers become `missing`. An OCR'd number line needs a marginal heading beside it. Repeats, backward numbers and in-section list items stay body text.
5. Raw OCR words are cached in `data/hindi_extract/` (62 MB). A re-run rebuilds the text without re-OCR.

## Quality checks (status `verified` = passed all automated checks)

Defined in `hindi_quality.check_section`; reason codes are listed in `HindiReason`. Text that fails any check is **not stored**: `text_hi` and `title_hi` stay empty and the reason is recorded. The thresholds were never loosened.

| Check | Rule | Reason |
|---|---|---|
| not empty | ≥ 20 chars | `empty` |
| Devanagari share | ≥ 0.90 of letters | `low_devanagari_share` |
| Latin garbage | ≤ 3 % Latin letters | `latin_garbage` |
| legacy font | < 2 % Latin-1/PUA chars | `legacy_font` |
| matra order | ≤ 0.5 % tokens start with a matra | `matra_order` |
| OCR artifact | no `()` / `(|)` left | `ocr_artifact` |
| length vs English | 0.6–2.2 (0.4–3.0 if English < 200 chars) | `length_ratio` |
| numbers | Jaccard ≥ 0.6 of integers vs English (if ≥ 3) | `numbers_mismatch` |
| OCR confidence | mean ≥ 80, ≤ 10 % words < 50 | `low_ocr_confidence` |
| merged block | > 6× English, or a line starts with the next section's number | `merged_sections` (unmatched) |
| sequence | number skipped | `skipped_in_sequence` / `no_number` (missing) |

Many BNSS sections fail `numbers_mismatch` or `length_ratio` because the stored English BNSS text contains CrPC comparison notes. Those flags come from the English side, not the Hindi.

## Measured results

| Act | verified | needs_review | missing | unmatched |
|---|---|---|---|---|
| BNS | **309/358** | 46 | 1 | 2 |
| BNSS | **285/531** | 241 | 3 | 2 |
| BSA | **151/170** | 14 | 3 | 2 |

The full flagged list, grouped by reason, is in `data/validation/hindi_flagged.md`. The machine-readable versions are `hindi_import_report.json` and `hindi_flagged.csv`.

**Spot check (AC 9).** 30 verified sections were drawn with `random.Random(20261212)`, stratified 10 BNS / 15 BNSS / 5 BSA. The implementing agent compared each section with the rendered PDF region; no human lawyer reviewed them. A section passes only when the title and text have no wrong, missing or extra word, matra, conjunct, digit or boundary.
- Section pass rate: **12/30 = 40 %** (Wilson 95 % CI 24.6 %–57.7 %). By act: BNS 3/10, BNSS 8/15, BSA 1/5.
- Word-level: 48 errors in 5,100 words, so **99.1 % of words are correct**.
- Most frequent errors: `मैं` for `में` (154 occurrences of `मैं` remain in verified text), the `प्रे`/`त्` conjuncts (`दुष्प्ररण`, `पश्चातवर्ती`), and titles printed in grey that binarisation loses.
- Mean OCR confidence does not separate passing from failing sections (failures range from 86 to 94.7), so tightening the confidence threshold would not raise the pass rate. The one tightening that targets a measured failure was applied after the spot check: a block containing the next section's number line is now `unmatched`.
- Earlier pilot samples (seeds 20261209 to 20261211) found the errors that were then fixed. See `hindi_spot_check_pilot.json`.

**What "verified" means.** Read verified Hindi text as close to the Gazette text, but expect about 1 wrong word in 100. It is not proof-read. The UI and API state that the English text is authoritative.

## Retrieval

- `bge-m3` (the configured `EMBEDDING_MODEL`) is multilingual, so Hindi text is embedded densely as well as indexed in BM25.
- The Hindi index is separate: `data/faiss_index_hi/`, setting `HINDI_INDEX_PATH`. It holds 745 sections in 1,223 windows of ≤ 900 characters; the largest window is 288 tokens, under the 500-token rule. The English index files are byte-identical before and after (SHA-256 checked).
- `_tokenise_hi` applies NFC, removes ZWJ/ZWNJ, maps Devanagari digits to ASCII, removes nukta, maps chandrabindu to anusvara, and folds a homorganic nasal into anusvara for all five vargas. Dandas and punctuation split tokens, matras are kept, and Hindi function words are dropped. The English `_tokenise` is unchanged.
- Only Devanagari queries reach the Hindi index. Dense cosine scores of English and Hindi passages are min-max normalised once over the union, and BM25 scores by the joint maximum. With the glossary, the Hindi maps join the original-query side before averaging. The query is encoded once. `HINDI_RETRIEVAL_ENABLED=False` switches the feature off.
- Rebuild with `manage.py build_legal_index --hindi-only --force`. This never touches the English index or `Section.indexed`.

### Before / after (same query sets; first stage = no re-ranker)

| Set | Mode | MRR before | MRR after | R@5 before | R@5 after |
|---|---|---|---|---|---|
| English held-out (34) | first stage, α 0.1 | 0.855 | 0.855 | 1.000 | 1.000 |
| English held-out (34) | re-ranked (10 cand., blend 0.25) | 0.902 | 0.902 | – | – |
| English dev (26) | pipeline | 0.839 | 0.839 | 0.962 | 0.962 |
| English dev (26) | re-rank every query | 0.904 | 0.904 | 1.000 | 1.000 |
| Devanagari (12) | pipeline (with glossary) | 0.764 | 0.764 | 1.000 | 1.000 |
| Devanagari (12) | pipeline, no glossary | 0.662 | 0.639 | 0.750 | 0.750 |
| Devanagari (12) | re-rank every query | 0.582 | 0.589 | 1.000 | 1.000 |
| Devanagari-hi (25, new) | pipeline (with glossary) | 0.780 | 0.771 | 0.960 | 0.960 |
| Devanagari-hi (25, new) | pipeline, no glossary | 0.834 | 0.850 | 0.920 | 0.960 |
| Devanagari-hi (25, new) | re-rank every query | 0.752 | 0.760 | 0.880 | 0.880 |
| Hinglish (24) | pipeline | 0.610 | 0.610 | 0.875 | 0.875 |
| Hinglish (24) | re-rank every query | 0.584 | 0.584 | 0.833 | 0.833 |

English top-10 results are identical for all 60 English queries (`scripts/english_regression.py`). The Hindi index gives no measurable gain on these Devanagari sets. Two modes moved down: Devanagari no-glossary fell from 0.662 to 0.639, and Devanagari-hi with the glossary fell from 0.780 to 0.771. Two moved up: Devanagari-hi no-glossary rose from 0.834 to 0.850 (R@5 0.92 to 0.96), and the re-ranked rows rose by under 0.01. With 12 and 25 queries, changes under about 0.05 are not significant.

Latency (`scripts/measure_search_latency.py`, 30 warm queries per type, `rerank=False`):

| Query type | function mean before → after | p95 before → after | API mean before → after |
|---|---|---|---|
| English | 0.152 → 0.138 s | 0.172 → 0.164 s | 0.176 → 0.152 s |
| Devanagari | 0.233 → 0.243 s | 0.299 → 0.349 s | 0.238 → 0.250 s |
| Hinglish | 0.173 → 0.149 s | 0.216 → 0.203 s | 0.171 → 0.152 s |

A Devanagari query costs about 0.01 s more on average and 0.05 s more at p95. First Devanagari query after warm-up (`--cold`): 0.40 s before, 0.21 s after; `warm_up_models` now also loads the Hindi index.

## UI and API

- `GET /api/legal-sources/sections/{id}/` adds `title_hi`, `text_hi`, `hindi_status`, `hindi_status_display`, `hindi_source`, `hindi_extraction_method` and `hindi_note`. For rows that are not verified, all of these are empty except the status.
- The list endpoint adds `title_hi` and `hindi_status`. A `?search=` containing Devanagari searches verified Hindi text; English search is unchanged.
- The search endpoint adds `title_hi`, `snippet_hi` and `hindi_status` to results with verified Hindi. `stats` adds `sections.hindi`.
- On `/app/legal-search/`, results show the Hindi title and a `हिंदी` snippet toggle. The detail modal offers English, हिंदी, or English | हिंदी side by side, with English as the default, the note, and "Hindi text not available" or "could not be extracted reliably" where Hindi is missing. Hindi elements carry `lang="hi"` and use Nirmala UI or Noto Sans Devanagari.

## Commands

```
python scripts/backup_db.py                         # data/backups/db_before_hindi_<ts>.sqlite3 + LAST_HINDI_BACKUP.json
python scripts/english_checksum.py --before|--after
python manage.py migrate legal_sources              # 0003_section_hindi_fields (reversible)
python manage.py import_hindi_sections [--acts BNS] [--dry-run] [--force] [--ocr] [--backup] [--build-index]
python manage.py build_legal_index --hindi-only --force
python scripts/hindi_spot_check.py [--score]
python scripts/eval_multilingual.py --out PATH     # now includes devanagari-hi and pipeline-noglossary rows
python scripts/english_regression.py --before|--after
python scripts/measure_search_latency.py [--cold]
```

`import_hindi_sections` refuses to write without a backup record. It commits per act and changes only the Hindi columns, through `QuerySet.update`, so `updated_at` is untouched. A second run prints `rows changed: 0, DB unchanged`.

## Known limits

- About 1 % of words in verified text are wrong (see the spot check). Hindi must not be used for legal conclusions.
- 241 BNSS sections are `needs_review`, many because of noise in the stored English BNSS text that the checks compare against.
- Marginal headings printed in grey can be lost, giving an empty `title_hi` (advisory `no_heading`).
- If section primary keys change, re-run `build_legal_index --hindi-only`.
- The college report (`docs/BNS-JDSS_Project_Report.docx`) was not rebuilt. The sections affected are Knowledge base, Retrieval, Evaluation and Limitations.

## Hindi case input (complaints, FIRs, submissions)
Hindi (Devanagari) submissions are detected by script share (≥ 30 % of letters) and go through a Hindi claim-extraction prompt. Each claim's original Hindi text is kept verbatim and checked against the source (`span_verified`). An English gloss is added and labelled "AI, unverified". There is an English-gloss fallback when fewer than 70 % of the claims can be found in the text. Retrieval merges the Devanagari path (Hindi BM25 + Hindi index + glossary) with an English search on the glosses (RRF). Details are in `docs/BILINGUAL_FEATURES.md`.

The evaluation used 6 synthetic complaints with `bns-qwen25-7b`; the results are in `data/validation/hindi_case_input_eval.json`.
- Hindi claims: all 41 were span-verified. They are faithful, but some are only header lines, and the cheating case missed its key fact.
- English glosses: wrong in 4 of 6 cases (axe→"sickle", wrong meaning of a threat, "forged" dropped). Do not rely on them.
- Retrieval: the expected BNS section was in the merged top 5 for 5 of 6 cases and at rank 1 for 4 of 6. Hurt (BNS 115) was missed in every mode. With the raw Hindi text as the query, the expected section was in the top 5 for 4 of 6 cases.
- Time: about 45–80 s per extraction on the local GPU, and 150–580 s end to end with CPU retrieval (measured under load).
