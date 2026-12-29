"""
cases.similar
-------------
Similar Case Finder.

A case is represented by its title, offence category, FIR / complaint text (or
the incident summary) and the text of its claims. That text is embedded with
the encoder the section search uses (``ai.embeddings.encoder.get_encoder``, a
process-wide singleton, so no second model is loaded) and cached in
``CaseEmbedding`` together with a hash of the source text. Other cases are
ranked by cosine similarity with numpy (the vectors are L2-normalised, so the
dot product is the cosine).

Permissions: candidates come from ``accessible_cases_filter`` in
``apps.cases.permissions``, the same rule the case list uses. A case the user
cannot view is never embedded for them, scored, counted or named.
"""
import hashlib
import logging
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
from django.conf import settings

from .models import Case, CaseEmbedding
from .permissions import accessible_cases_filter

logger = logging.getLogger(__name__)

# Minimum cosine similarity for a case to be listed as similar. Chosen from the
# observed score distribution of the 16 synthetic cases; see docs/CASE_INSIGHTS.md.
DEFAULT_THRESHOLD = 0.72
DEFAULT_TOP_K = 5
MAX_FACT_CHARS = 1500
MAX_CLAIM_CHARS = 2500
MAX_CLAIMS = 40
MAX_SECTIONS_SHOWN = 8


def get_threshold() -> float:
    return float(getattr(settings, "SIMILAR_CASE_THRESHOLD", DEFAULT_THRESHOLD))


def _encoder():
    from ai.embeddings.encoder import get_encoder
    return get_encoder()


def _model_name() -> str:
    return getattr(settings, "EMBEDDING_MODEL", "") or "mock"


# â”€â”€ Case text and hash â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _fact_text(case: Case) -> str:
    """FIR / complaint text when a document has it, else the incident summary."""
    from apps.documents.models import CaseDocument, DocumentPage
    doc = (CaseDocument.objects.filter(case=case, document_type__in=["FIR", "COMPLAINT"])
           .order_by("uploaded_at").first())
    if doc is not None:
        text = " ".join(p.raw_text.strip() for p in
                        DocumentPage.objects.filter(document=doc).order_by("page_number")[:3]
                        if p.raw_text and p.raw_text.strip())
        if text.strip():
            return text.strip()[:MAX_FACT_CHARS]
    return (case.incident_summary or "").strip()[:MAX_FACT_CHARS]


def _claim_texts(case: Case) -> List[str]:
    from apps.submissions.models import Claim
    claims = list(Claim.objects.filter(submission__case=case)
                  .order_by("created_at").values_list("claim_text", "claim_type"))
    claims.sort(key=lambda c: c[1] != "FACTUAL")          # factual claims first (stable)
    out, used = [], 0
    for text, _ in claims[:MAX_CLAIMS]:
        text = (text or "").strip()
        if not text:
            continue
        if used + len(text) > MAX_CLAIM_CHARS:
            break
        out.append(text)
        used += len(text)
    return out


def build_case_text(case: Case, include_title: bool = True) -> str:
    parts = []
    if include_title and case.title:
        parts.append(f"Title: {case.title}")
    parts.append(f"Offence category: {case.get_category_display()}")
    facts = _fact_text(case)
    if facts:
        parts.append(f"Facts: {facts}")
    claims = _claim_texts(case)
    if claims:
        parts.append("Claims:\n" + "\n".join(f"- {c}" for c in claims))
    return "\n".join(parts)


def text_hash(text: str, model_name: Optional[str] = None) -> str:
    payload = f"{model_name or _model_name()}\n{text}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# â”€â”€ Embedding cache â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _normalise(vec: np.ndarray) -> np.ndarray:
    vec = np.asarray(vec, dtype=np.float32).reshape(-1)
    n = np.linalg.norm(vec)
    return vec / n if n > 0 else vec


def vector_of(row: CaseEmbedding) -> np.ndarray:
    return np.frombuffer(bytes(row.vector), dtype=np.float32)


def ensure_embedding(case: Case, force: bool = False) -> Tuple[CaseEmbedding, bool]:
    """Return (embedding row, recomputed). Recomputes when the source hash changed."""
    model_name = _model_name()
    text = build_case_text(case)
    h = text_hash(text, model_name)
    row = CaseEmbedding.objects.filter(case=case).first()
    if row is not None and not force and row.source_hash == h:
        return row, False
    vec = _normalise(_encoder().encode([text])[0])
    row, _ = CaseEmbedding.objects.update_or_create(
        case=case,
        defaults={"vector": vec.tobytes(), "dim": int(vec.shape[0]),
                  "model_name": model_name, "source_hash": h},
    )
    return row, True


# â”€â”€ Cited sections per case â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def cited_section_counts(case_ids: Iterable) -> Dict[object, Counter]:
    """{case_id: Counter(section_id -> times cited)} from analysis findings,
    report sections and verified legal citations of each case."""
    from apps.analysis.models import AnalysisFinding
    from apps.reports.models import ReportSection
    from apps.submissions.models import LegalCitation

    case_ids = list(case_ids)
    counts: Dict[object, Counter] = defaultdict(Counter)

    def add(case_id, refs):
        for ref in refs or []:
            if isinstance(ref, dict) and ref.get("type") == "section":
                try:
                    counts[case_id][int(ref.get("id"))] += 1
                except (TypeError, ValueError):
                    continue

    for case_id, refs in (AnalysisFinding.objects.filter(analysis__case_id__in=case_ids)
                          .values_list("analysis__case_id", "source_refs")):
        add(case_id, refs)
    for case_id, refs in (ReportSection.objects.filter(report__case_id__in=case_ids)
                          .values_list("report__case_id", "source_refs")):
        add(case_id, refs)
    for case_id, sid in (LegalCitation.objects
                         .filter(submission__case_id__in=case_ids, verified_section__isnull=False)
                         .values_list("submission__case_id", "verified_section_id")):
        counts[case_id][sid] += 1
    return counts


def _short_ref(sec) -> str:
    return f"{sec.act.code} {sec.section_number}"


def _section_view(sec, shared: bool) -> Dict:
    from apps.legal_sources.bilingual import section_payload
    p = section_payload(sec)
    return {
        "id": sec.id,
        "ref": _short_ref(sec),
        "reference": p["reference"],
        "heading": p["heading"],
        "title_hi": p["title_hi"],          # empty unless the Hindi text is displayable
        "shared": shared,
    }


# â”€â”€ Ranking â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def rank_similar(case: Case, user, top_k: int = DEFAULT_TOP_K,
                 threshold: Optional[float] = None) -> List[Dict]:
    """Similar cases the user may view, best first, above the threshold."""
    from apps.legal_sources.models import Section

    threshold = get_threshold() if threshold is None else threshold
    # Same visibility rule as the case list; never includes unseen cases.
    candidates = list(Case.objects.filter(accessible_cases_filter(user, prefix=""))
                      .exclude(id=case.id).distinct())
    if not candidates:
        return []
    target_vec = _normalise(vector_of(ensure_embedding(case)[0]))
    vecs = np.stack([_normalise(vector_of(ensure_embedding(c)[0])) for c in candidates])
    scores = vecs @ target_vec                      # cosine: all vectors are unit length
    order = np.argsort(-scores)

    picked = [(candidates[i], float(scores[i])) for i in order if scores[i] >= threshold][:top_k]
    if not picked:
        return []

    counts = cited_section_counts([case.id] + [c.id for c, _ in picked])
    own = set(counts.get(case.id, {}))
    needed = set(own)
    for c, _ in picked:
        needed |= set(counts.get(c.id, {}))
    secs = {s.id: s for s in Section.objects.filter(id__in=needed).select_related("act")}

    results = []
    for other, score in picked:
        cnt = counts.get(other.id, Counter())
        ids = [i for i in cnt if i in secs]
        # shared first, then offence sections (BNS) before procedural ones, then most cited
        ids.sort(key=lambda i: (i not in own, secs[i].act.code != "BNS", -cnt[i],
                                secs[i].act.code, secs[i].section_number))
        shown = [_section_view(secs[i], i in own) for i in ids[:MAX_SECTIONS_SHOWN]]
        shared = [s for s in shown if s["shared"]]
        results.append({
            "case_id": str(other.id),
            "case_number": other.case_number,
            "title": other.title,
            "score": round(score, 4),
            "sections": shown,
            "shared_section_count": sum(1 for i in ids if i in own),
            "shared_sections": shared,
            "summary": _summary_line(other.case_number, shown),
        })
    return results


def _summary_line(case_number: str, sections: List[Dict]) -> str:
    if not sections:
        return f"Similar facts appear in case {case_number}; no sections are cited there yet."
    refs = ", ".join(s["ref"] for s in sections[:4])
    return f"Similar facts were analysed in case {case_number} with sections {refs}"


def similar_payload(case: Case, user, top_k: int = DEFAULT_TOP_K) -> Dict:
    items = rank_similar(case, user, top_k=top_k)
    return {
        "case": str(case.id),
        "threshold": get_threshold(),
        "embedding_model": _model_name(),
        "count": len(items),
        "results": items,
    }
