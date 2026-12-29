"""
legal_sources.bilingual
-----------------------
Bilingual payload for a cited statute section: the stored English text and
the official Hindi text from the database. Hindi is never translated or
generated here; it is shown only when `Section.hindi_display_ok` is true.
"""
from typing import Any, Dict, Iterable, List

from .models import Section

HINDI_NOTE = ("English text is authoritative; Hindi is the official Gazette text "
              "(OCR-extracted, about 1 word in 100 may be wrong).")


def section_payload(sec: Section) -> Dict[str, Any]:
    ok = sec.hindi_display_ok
    return {
        "id": sec.id,
        "act_code": sec.act.code,
        "section_number": sec.section_number,
        "reference": sec.full_reference,
        "heading": sec.heading,
        "text_en": sec.statutory_text,
        "title_hi": sec.title_hi if ok else "",
        "text_hi": sec.text_hi if ok else "",
        "hindi_status": sec.hindi_status,
        "hindi_available": bool(ok),
        "hindi_note": HINDI_NOTE if ok else "",
    }


def sections_by_ids(ids: Iterable[Any]) -> List[Dict[str, Any]]:
    clean = []
    for i in ids:
        try:
            clean.append(int(i))
        except (TypeError, ValueError):
            continue
    if not clean:
        return []
    found = {s.id: s for s in Section.objects.filter(id__in=clean).select_related("act")}
    seen, out = set(), []
    for i in clean:
        if i in found and i not in seen:
            seen.add(i)
            out.append(section_payload(found[i]))
    return out


def cited_sections(source_refs: Any) -> List[Dict[str, Any]]:
    """Bilingual payloads for every `type == "section"` entry of a source_refs list."""
    if not isinstance(source_refs, list):
        return []
    return sections_by_ids(r.get("id") for r in source_refs
                           if isinstance(r, dict) and r.get("type") == "section"
                           and r.get("id") is not None)
