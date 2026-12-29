"""
scripts/eval_ner.py
───────────────────
Check the legal NER against the synthetic cases in data/raw/synthetic_cases.

Each case has a metadata.json with the true parties, offence section, and
incident date, and three documents (FIR, complaint, defence submission). For
every case we check whether the gold items appear among the entities found in
its documents, and list the PERSON entities that are not parties so a person
can read them.

Gold items come from metadata.json, not from hand annotation of the text, so
this measures recall of known facts only. Precision is not measured.

Usage
-----
    python scripts/eval_ner.py              # rules only
    python scripts/eval_ner.py --model dslim/bert-base-NER
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.conf import settings

from ai.extraction.legal_ner import extract_entities

CASES_DIR = PROJECT_ROOT / "data" / "raw" / "synthetic_cases"


def clean_name(name):
    return re.sub(r"\s*\(Synthetic\)", "", name).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="", help="NER model id; empty = rules only")
    args = ap.parse_args()
    settings.NER_MODEL = args.model

    totals = {"person": [0, 0], "provision": [0, 0], "date": [0, 0], "case_number": [0, 0]}
    extra_people = {}
    for case_dir in sorted(p for p in CASES_DIR.iterdir() if p.is_dir()):
        meta = json.loads((case_dir / "metadata.json").read_text(encoding="utf-8"))
        text = "\n".join(
            f.read_text(encoding="utf-8") for f in sorted(case_dir.glob("*.txt"))
        )
        ents = extract_entities(text, use_model=bool(args.model))

        people = {e.normalized.get("name", e.text) for e in ents if e.label == "PERSON"}
        gold_people = {clean_name(p["name"]) for p in meta["parties"] if p["role"] != "STATE"}
        hit = {g for g in gold_people if any(g in p or p in g for p in people)}
        totals["person"][0] += len(hit)
        totals["person"][1] += len(gold_people)
        extra_people[case_dir.name] = sorted(p for p in people if not any(p in g or g in p for g in gold_people))

        sec = re.match(r"(\d+)", meta.get("offence_section", ""))
        if sec:
            found = any(e.label == "LEGAL_PROVISION" and e.normalized.get("section") == sec.group(1)
                        for e in ents)
            totals["provision"][0] += found
            totals["provision"][1] += 1

        found = any(e.label == "DATE" and e.normalized.get("iso") == meta["incident_date"] for e in ents)
        totals["date"][0] += found
        totals["date"][1] += 1

        found = any(e.label == "CASE_NUMBER" and meta["case_number"] in e.text for e in ents)
        totals["case_number"][0] += found
        totals["case_number"][1] += 1

    print(f"Model: {args.model or 'none (rules only)'}")
    print(f"{'gold item':14s} {'found':>6s} {'of':>4s} {'recall':>7s}")
    for k, (a, b) in totals.items():
        print(f"{k:14s} {a:6d} {b:4d} {a / b:7.2f}" if b else f"{k:14s} n/a")
    print("\nPERSON entities that are not parties (for a person to read):")
    for case, names in extra_people.items():
        print(f"  {case[:38]:38s} {names}")

    out = PROJECT_ROOT / "data" / "validation" / f"ner_eval_{'model' if args.model else 'rules'}.json"
    out.write_text(json.dumps(
        {"model": args.model, "recall": {k: (a / b if b else None) for k, (a, b) in totals.items()},
         "counts": totals, "non_party_people": extra_people}, indent=2), encoding="utf-8")
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
