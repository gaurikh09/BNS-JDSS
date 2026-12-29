# Case insights: Similar Case Finder and Evidence Timeline

The database was backed up first with `scripts/backup_db.py` (`data/backups/db_before_hindi_20261210_022503.sqlite3`). The previous Hindi `.po` and `.mo` files were copied to `data/backups/locale_pre_insights/`. No data was deleted. The only schema change is one new table (`cases/0003_caseembedding`).

## 1. Similar Case Finder

**How it works**
- `apps/cases/similar.py` builds one text per case: title, offence category, FIR/complaint text (the first three pages of the first FIR or COMPLAINT document, else `incident_summary`; at most 1500 characters) and up to 40 claims (FACTUAL first, at most 2500 characters, original language).
- The text is embedded with `ai.embeddings.encoder.get_encoder()`. That is the process-wide singleton the section search (`FAISSRetriever`) uses, so there is one bge-m3 copy in memory.
- The vector is cached in the new model `CaseEmbedding`: float32 bytes, dim, model name, SHA-256 of `model name + source text`, and `updated_at`. `ensure_embedding()` rebuilds the text and compares the hash on every use. New claims, a changed summary or a changed model recompute the vector.
- Ranking is brute-force numpy: the vectors are unit length, so the dot product is the cosine. No FAISS index (16 cases).
- Cited sections of a case are taken from analysis findings (`source_refs` of type `section`), report sections, and verified legal citations. Shown sections are sorted shared-first, then BNS before BNSS/BSA, then by citation count (at most 6 in the UI, 8 in the API). Hindi titles come from `legal_sources.bilingual.section_payload`, so `title_hi` appears only when the Hindi text is `verified` (the existing rule).
- Management command: `python manage.py build_case_embeddings [--force] [--case NUMBER]`.

**Security.** Candidates come from `accessible_cases_filter(user, prefix="")` in `apps/cases/permissions.py`, the rule the case list uses. It is not reimplemented. Cases the user cannot view are never embedded for them, scored, counted or named. The endpoint returns **404** (not 403) for a case the user cannot view, with the same body as a non-existent id. This differs from the 403 that `CaseDetailView` gives, on purpose, so that a defence user cannot tell that a case exists.

**API.** `GET /api/cases/<id>/similar/?top_k=5` returns `{case, threshold, embedding_model, count, results[{case_id, case_number, title, score, sections[{id, ref, reference, heading, title_hi, shared}], shared_sections, shared_section_count, summary}]}`.

**UI.** "Similar cases" card on the Overview tab of the case page. It shows the case number and title (linked), the score with a bar, the sentence "Similar facts were analysed in case X with sections …", and the sections in English and Hindi, with sections also cited in the current case highlighted. When nothing passes the threshold it shows "No sufficiently similar case".

### Threshold: 0.72 (`SIMILAR_CASE_THRESHOLD` setting)
Observed cosine scores between the 17 cases (136 pairs, bge-m3):

| Pairs | n | min | mean | max |
|---|---|---|---|---|
| all | 136 | 0.444 | 0.651 | 0.905 |
| SYN/2024 with SYN/2024 | 45 | 0.708 | 0.806 | 0.905 |
| SYN/2024 with the other 7 cases | 70 | 0.444 | 0.577 | 0.731 |

The seven other cases are the QA, Hindi, OCR, bicycle, FIR/DL and FIR69/FIR76 cases, which are unrelated in topic to the SYN set. The top pair among them is FIR69 and FIR76 (both "Molestation"), at 0.732. 0.72 sits above the pairs that are clearly unrelated (the largest is 0.702, BAC/QA with SYN/2024/004). Two pairs among the other cases pass it: FIR69 with FIR76 and FIR/2024/DL/001-SYN with SYN/2024/002 (0.731, same defendant name). It keeps 44 of the 45 SYN-SYN pairs (the lowest is 0.708) and keeps FIR69 with FIR76. It is a judgement made on a small synthetic set, not a calibrated value. The SYN cases share template wording, so on real cases the scores will be spread differently and the threshold should be re-chosen.

### Evaluation (`scripts/eval_similar_cases.py` -> `data/validation/similar_cases_eval.json`)
- Label = main charged section: the BNS section most often cited in the case's legal citations (subsection dropped). Cases with no BNS citation or a tie are unlabelled (11 of 17 are labelled). 8 labelled cases have at least one other case with the same label, and only those are queried.
- Result with the title in the text: **precision@1 = 1/8 = 0.125** (random baseline 0.109), **precision@3 = 5/8 = 0.625** (random baseline 0.309).
- Without the title (it holds defendant names): precision@1 = 2/8 = 0.25, precision@3 = 6/8 = 0.75.
- Honest reading: the finder is **not** shown to rank same-offence cases first. The synthetic cases are written from one template ("I was returning home on foot from a local market…") whatever the section, and the labels come from AI-extracted citations, so facts and labels barely correlate. Score ranges of same-label pairs (0.82 to 0.85) and different-label pairs (0.64 to 0.91) overlap fully. With 8 queries, a one-case change moves precision@1 by 0.125. The similarity does separate unrelated topics (QA, Hindi, bicycle cases) from the SYN set. The numbers say nothing about real casework.

## 2. Evidence Timeline and Contradiction Graph

**Page.** `/app/cases/<id>/timeline/` (template `case_timeline.html`), reached from the "Evidence timeline and contradiction graph" button on the case's Timeline tab. The existing tab, which lists procedural events only, is unchanged. Two tabs on the page: Timeline and Contradiction graph, with a shared Details panel.

- Timeline lanes: Prosecution (blue), Court / neutral (grey), Defence (orange). Items: case registration, incident date (added; it is the case's first fact), procedural events, document uploads, evidence, witness statements, submissions, claims. Clicking an item shows its details. Hovering a link shows both claim texts and the label; clicking it shows both texts, severity, status and the AI explanation.
- Party colour: document by uploader role, evidence by `party_relying`, witness statement by `party_alignment`, submission and claim by submission party; events and registration are neutral.
- **Claim dates.** Claims have no date of their own and the LLM output stores none, so a claim sits at the filing date of its submission, else at the submission's upload date. The date source is returned (`date_source`) and shown in the details.
- **Contradiction labels.** Links come from `ContradictionFlag` (excluding DISMISSED). The label comes from the matching `ContradictionExample` row (matched by claim text pair in the case), which holds the AI label and any reviewer correction. DIRECT_CONTRADICTION is a solid red line, POSSIBLE_INCONSISTENCY a dashed lighter red line. If the label is not a contradiction (e.g. DIFFERENT_CONTEXT), no link is drawn. If no example exists, a HIGH-severity flag counts as direct and the rest as possible.
- Graph: claims as nodes coloured by party, contradiction edges red or dashed red, and green dotted edges from a claim to the evidence items in its `evidence_refs`. By default only claims with a link are shown, with a switch for the rest. If the case has no links the switch starts on.
- No contradictions: an info note says so. No dates: "No dated items to show." Both are handled.
- Libraries (bundled in `static/vendor/vis/`, no CDN, unmodified): **vis-timeline 8.6.0** and **vis-network 10.1.7**, each licensed "Apache-2.0 OR MIT" (npm metadata and the licence block in the file headers). We use them under MIT; the text is in `LICENSE-MIT.txt` and `README.txt` records the sources. The red link layer is a small SVG overlay drawn by our code, since vis-timeline has no links between items.
- **API.** `GET /api/cases/<id>/timeline/` returns `{case, case_number, items[{id, kind, party, date, date_source, title, detail, …}], links[{id, source, target, label, kind, severity, status, text_source, text_target, explanation, party_source, party_target}], evidence_links, stats}`. Same permission rule as above (404 for a case the user cannot view).
- Largest case (SYN/2024/004): 27 items, 23 claims; the endpoint answers in about 0.1 s.
- Data note: in the current database only **SYN/2024/008** (1 direct, 3 possible) and HIN/QA/2026/001 (3 direct, 13 possible) have open flags; the flags of SYN/2024/001, 003 and 004 are all DISMISSED. No claim has `evidence_refs`, so no green evidence edge exists in real data (tested only on synthetic test data). Almost all claims of a case sit on one date (the submission date, in late 2026 for the demo data), which makes stacks of boxes in the lane.

## 3. Files

New: `apps/cases/similar.py`, `apps/cases/timeline.py`, `apps/cases/management/commands/build_case_embeddings.py`, `apps/cases/migrations/0003_caseembedding.py`, `templates/frontend/case_timeline.html`, `static/vendor/vis/*`, `scripts/eval_similar_cases.py`, `scripts/hi_translations_insights.py`, `tests/test_case_insights.py`, `data/validation/similar_cases_eval.json`, `docs/report_assets/case_insights/*.png`.
Changed: `apps/cases/models.py` (`CaseEmbedding`), `apps/cases/views.py` (`CaseSimilarView`, `CaseTimelineView`), `apps/cases/urls.py`, `config/frontend_views.py` (timeline page route), `templates/frontend/case_detail.html` (panel and button), `scripts/build_locale.py` (merges the new tables), `locale/hi/LC_MESSAGES/django.po`, `djangojs.po` and their `.mo`.

## 4. Hindi
New UI strings are in `{% trans %}` or `gettext()` with Hindi in `scripts/hi_translations_insights.py` (16 template strings, 27 JavaScript strings). `python scripts/build_locale.py` regenerates and compiles both catalogs with msgfmt, as for the earlier features (django.po 496 entries, djangojs.po 757). The translations were written by the implementing agent with the existing legal vocabulary and have **not** been reviewed by a native speaker or lawyer. Claim text stays in its original language (shown in the Hindi screenshot, where the English claims remain English). A reload of the dev server is needed after a template change (templates are cached).

## 5. Tests
`tests/test_case_insights.py`: 26 new tests. Full suite: **793 passed** (767 before).
- Permission: a defence user sees no foreign case in `similar`, and the response body contains no foreign case number or title; assignment as counsel or filing in a case makes it visible; a foreign case returns 404 with the same body as a missing id (similar and timeline); reviewer sees all; anonymous is rejected.
- Cache: reuse without re-encoding; new claim, model change recompute; one row per case; command builds, skips and forces.
- Endpoints: payload fields, shared sections highlighted, Hindi title, `top_k`, threshold; timeline structure, party colours, date sources, links (direct, possible, reversed pair, dismissed, non-contradiction label, severity fallback), evidence link, empty case, Hindi claim text unchanged.
- Rendering in EN and HI of the case page and the timeline page, local libraries only (no `http(s)` script or link), and the JavaScript catalog.
The tests use a small hashing encoder instead of bge-m3.

## 6. Browser check (agent-browser, dev server on 127.0.0.1:8000)
Screenshots in `docs/report_assets/case_insights/`:
- `similar_cases_en_reviewer.png`, `similar_cases_hi_reviewer.png` (SYN/2024/008)
- `timeline_en_reviewer.png`, `timeline_hi_reviewer.png` (red solid and dashed links)
- `contradiction_graph_en_reviewer.png`, `contradiction_graph_hi_reviewer.png`
- `similar_cases_en_defence.png`

As the defence user, `SYN/2024/002` lists only SYN/2024 cases. The reviewer's list for the same case, with `top_k=20`, also contains FIR/2024/DL/001-SYN (0.73), which the defence's list lacks. The defence account sees 10 of the 17 cases.
Not done in the browser: a Hindi screenshot of the defence view, and clicking a link or an item in the timeline (the click on a link did not update the details panel in one automated attempt; this was not investigated further, so check it by hand).
