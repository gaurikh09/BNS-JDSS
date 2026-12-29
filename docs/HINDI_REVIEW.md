# Hindi human review screen

A screen where a reviewer compares the Hindi text of a section with the official PDF page, corrects it and approves it. Approved text goes into `Section.title_hi` / `Section.text_hi` and the section becomes `hindi_status='verified'`, `hindi_reason='human_verified'`. English fields are never written.

## Where the OCR text comes from

The database stores no OCR text for flagged sections (`text_hi` is empty). The text lives in two places:

- `data/hindi_extract/<act>_<sha12>_v3.json` holds the per-page OCR lines and word boxes. Page numbers are 0-based here.
- `Section.hindi_source` holds the source as `bns_hi.pdf p.53-55` (1-based). The importer writes it for every section it matched, flagged or not. `missing` sections have no source.

`seed_hindi_reviews` calls `extract_pages` (cache only, no Tesseract) and `split_sections`, the same calls the importer makes, and keeps the full per-section text. `hindi_import_report.json` and `hindi_flagged.csv` only hold a 200-character excerpt and the reason codes.

## Using the screen

1. Sign in at `/hindi-review/login/` as a REVIEWER or ADMIN user. This screen uses a Django session login, separate from the JWT login of the rest of the app. The sidebar link "Hindi review" appears for those roles. Other roles get 403, and anonymous users go to the login page.
2. Queue (`/hindi-review/`): progress bar "Human verified X / total" with per-act counts. Filters are act, status, reason (needs_review / missing / unmatched / auto-verified) and section number. The default order is flagged first, then BNSS, BNS, BSA, then by reason, then by section number.
3. Review page, three panes:
   - PDF page image at 150 dpi, rendered on demand and cached in `media/hindi_review/pages/`. It has previous/next, a page box, and zoom. When the pages are unknown (missing sections) the page box starts at 1. Record the real range in "starts/ends on page".
   - Editable Hindi title and text (`lang="hi"`, Devanagari font). "Reset to original" restores the OCR text. For missing and unmatched sections, "Keep only selected text" keeps just the selected part of the text.
   - English title and text, read-only, plus the original OCR text and the revision history.
4. Quality hints update as you type (Devanagari share, number match with the English text, length ratio). They are advisory and never block a save.
5. Buttons: Save draft, Approve (confirmation), Reject and Needs second look (both need a note), Skip / Next. After approve, reject or second look you move to the next pending section.
6. Another action on an approved section withdraws the approval and restores the section's previous Hindi fields.
7. Export CSV on the queue page: status, reviewer, pages, notes, revision count, original OCR and corrected text.

Auto-verified sections (745) are pending "optional human check" rows. Nothing is ever approved automatically.

## Audit and history

Every save, approve and reject:
- adds a `HindiReviewRevision` row (full before and after of status, title, text, pages, note);
- writes an `AuditEvent` for the review row with a before/after diff;
- on approve (or withdrawal), writes a second `AuditEvent` for the section's Hindi fields.

The Hindi fields are written with `QuerySet.update()`, so `Section.updated_at` and the English columns stay untouched. `hindi_content_hash` is left alone, so a re-run of `import_hindi_sections` sees no change and does not overwrite approved text.

## Search and the Hindi index

The retrieval code only builds the Hindi index in full (`build_hindi_index`), so there is no incremental update. Approved text appears in Hindi search results at once, because `attach_hindi` reads the section from the database. Ranking uses the old index until it is rebuilt. After an approval the queue shows "Index needs rebuild". Admins get a button, or run:

    .venv\Scripts\python.exe manage.py rebuild_hindi_index

which runs `build_legal_index --hindi-only --force` and clears the flag.

## Setup commands

    .venv\Scripts\python.exe scripts\backup_db.py
    .venv\Scripts\python.exe manage.py migrate hindi_review
    .venv\Scripts\python.exe manage.py seed_hindi_reviews     # idempotent; never touches existing rows

Seeded result: 1,059 rows, 0 approved. Flagged: 301 needs_review, 7 missing, 6 unmatched (314; BNSS 246, BNS 49, BSA 19). The 7 missing rows have no OCR text and no page numbers.

## Files

New: `apps/hindi_review/` (models, migration 0001, services, views, urls, commands `seed_hindi_reviews` and `rebuild_hindi_index`), `templates/hindi_review/{login,queue,review}.html`, `tests/test_hindi_review.py`, this file, `docs/report_assets/hindi_review/{queue,review}.png`.

Shared files, one small edit each: `config/settings/base.py` (INSTALLED_APPS line), `config/urls.py` (one `path("hindi-review/", ...)` line), `templates/frontend/base.html` (one sidebar item; `{% trans %}` was not loaded in that template at the time, so the label is plain text).

## Test results

- `tests/test_hindi_review.py`: 17 passed (permissions, seed idempotency, approve writes Hindi fields and leaves English unchanged, audit entries, revision history, page-image endpoint, filters, default order, progress counts, CSV export, hints).
- Full suite: 727 passed. One earlier full run (with `-x`) failed `tests/test_hindi_search.py::test_build_hindi_index_does_not_touch_indexed_flag` with a Windows `PermissionError` on a directory rename in a temp folder. It passed on the next run, and it is not related to this change.

## Live check

The queue and a flagged BNSS section (s.1) were opened in a browser as `reviewer`. The PDF page image and the OCR text load side by side, and the hints flag an OCR slip (`95सहित`). One draft was saved on BNSS s.1 without changing the text. No section was approved in the live database.
