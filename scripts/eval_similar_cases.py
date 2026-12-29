"""
scripts/eval_similar_cases.py
Evaluate the Similar Case Finder on the cases in the database.

All-pairs cosine similarity of the cached case embeddings. The label of a case
is its main charged BNS section: the BNS section most often cited in the case's
legal citations (subsection suffix dropped, e.g. 115(2) -> 115). Cases with no
BNS citation, or a tie for the most-cited section, have no label and are only
used as candidates. precision@k is computed for labelled cases that have at
least one other case with the same label (otherwise a hit is impossible).
A second run leaves the title out of the text (it contains defendant names).

Usage:  python scripts/eval_similar_cases.py
Output: data/validation/similar_cases_eval.json
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
import django
django.setup()
import numpy as np

from apps.cases.models import Case
from apps.cases.similar import (_encoder, _model_name, _normalise, build_case_text,
                                ensure_embedding, get_threshold, vector_of)
from apps.submissions.models import LegalCitation

OUT = PROJECT_ROOT / "data" / "validation" / "similar_cases_eval.json"


def main_section(case):
    cnt = Counter()
    for act, num in LegalCitation.objects.filter(submission__case=case).values_list(
            "act_code", "section_number"):
        if act == "BNS":
            m = re.match(r"\d+", num or "")
            if m:
                cnt[m.group(0)] += 1
    if not cnt:
        return None
    top = cnt.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return None
    return top[0][0]


def evaluate(cases, labels, mat):
    sims = mat @ mat.T
    n = len(cases)
    np.fill_diagonal(sims, -np.inf)
    eligible = [i for i in range(n) if labels[i] and sum(
        1 for j in range(n) if j != i and labels[j] == labels[i]) >= 1]
    res = {"labelled_cases": sum(1 for l in labels if l), "eligible_queries": len(eligible)}
    detail = []
    for k in (1, 3):
        hits = []
        for i in eligible:
            order = np.argsort(-sims[i])[:k]
            hits.append(any(labels[j] == labels[i] for j in order))
        res[f"precision_at_{k}"] = round(float(np.mean(hits)), 4) if hits else None
        res[f"hits_at_{k}"] = int(sum(hits))
    # random baseline: expected P@1 / P@3 if neighbours were drawn at random
    for k in (1, 3):
        ps = []
        for i in eligible:
            same = sum(1 for j in range(n) if j != i and labels[j] == labels[i])
            tot = n - 1
            miss = 1.0
            for t in range(k):
                miss *= max(0, (tot - same - t)) / (tot - t)
            ps.append(1 - miss)
        res[f"random_baseline_precision_at_{k}"] = round(float(np.mean(ps)), 4) if ps else None
    for i in eligible:
        order = np.argsort(-sims[i])[:3]
        detail.append({"case": cases[i].case_number, "label": labels[i],
                       "top3": [{"case": cases[j].case_number, "label": labels[j],
                                 "score": round(float(sims[i, j]), 4)} for j in order]})
    res["per_case"] = detail
    return res, sims


def main():
    cases = list(Case.objects.order_by("case_number"))
    labels = [main_section(c) for c in cases]
    mat = np.stack([_normalise(vector_of(ensure_embedding(c)[0])) for c in cases])
    with_title, sims = evaluate(cases, labels, mat)

    texts = [build_case_text(c, include_title=False) for c in cases]
    mat2 = np.stack([_normalise(v) for v in _encoder().encode(texts)])
    no_title, _ = evaluate(cases, labels, mat2)

    iu = np.triu_indices(len(cases), k=1)
    s = (mat @ mat.T)[iu]
    same, diff = [], []
    for a, b in zip(*iu):
        if labels[a] and labels[b]:
            (same if labels[a] == labels[b] else diff).append(float((mat @ mat.T)[a, b]))
    pct = lambda arr: {f"p{p}": round(float(np.percentile(arr, p)), 4) for p in (5, 25, 50, 75, 90, 95)} if len(arr) else {}
    out = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "embedding_model": _model_name(),
        "n_cases": len(cases),
        "labels": {c.case_number: l for c, l in zip(cases, labels)},
        "label_definition": "most-cited BNS section in the case's legal citations (subsection dropped); "
                            "tie or no BNS citation = unlabelled",
        "with_title": with_title,
        "without_title": no_title,
        "score_distribution": {
            "all_pairs": {"n": int(len(s)), "min": round(float(s.min()), 4),
                          "max": round(float(s.max()), 4), "mean": round(float(s.mean()), 4), **pct(s)},
            "same_label_pairs": {"n": len(same), **({"min": round(min(same), 4), "mean": round(float(np.mean(same)), 4),
                                                     "max": round(max(same), 4)} if same else {})},
            "different_label_pairs": {"n": len(diff), **({"min": round(min(diff), 4), "mean": round(float(np.mean(diff)), 4),
                                                          "max": round(max(diff), 4)} if diff else {})},
        },
        "threshold_in_use": get_threshold(),
        "caveats": [
            "Synthetic cases written from templates, many with near-identical wording and party names.",
            "Very small sample: 18 cases, a handful of labelled pairs. Results are indicative only.",
            "Labels come from AI-extracted legal citations, not from a lawyer.",
        ],
    }
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("labels", "score_distribution")}, indent=1))
    for name in ("with_title", "without_title"):
        r = out[name]
        print(name, {k: v for k, v in r.items() if k != "per_case"})
    for d in with_title["per_case"]:
        print(d["case"], d["label"], [(x["case"], x["label"], x["score"]) for x in d["top3"]])


main()
