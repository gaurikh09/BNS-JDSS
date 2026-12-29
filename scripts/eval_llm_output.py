"""
scripts/eval_llm_output.py
──────────────────────────
Send case-analysis prompts to a local Ollama model and check the output.

Checks per response (all automatic, no human judgement):
  * parses as JSON;
  * has all 14 required top-level keys;
  * every section cited in legal_ingredients / legal_authorities appears in
    the retrieved provisions given in the prompt (no invented sections);
  * executive_summary starts with the required AI label;
  * contains no wording that declares guilt, innocence, or proof.

Usage
-----
    python scripts/eval_llm_output.py --model qwen3-vl:4b-instruct
    python scripts/eval_llm_output.py --model qwen3-vl:8b-instruct --prompt data/_prompt_sample.json
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_KEYS = [
    "agreed_facts", "disputed_facts", "evidence_links", "legal_ingredients", "exceptions",
    "procedural_questions", "legal_authorities", "counterarguments",
    "missing_information_items", "uncertainty_items", "executive_summary",
    "key_questions", "missing_information", "uncertainty",
]
LABEL = "AI-GENERATED DECISION SUPPORT"
# Phrases that would mean the model made a determination reserved for the court
VERDICT_PATTERNS = [
    r"\bis guilty\b", r"\bare guilty\b", r"\bfound guilty\b", r"\bguilt (?:is|has been) (?:established|proved|proven)\b",
    r"\bis innocent\b", r"\bproved beyond (?:reasonable|all) doubt\b", r"\bshould be convicted\b",
    r"\bmust be (?:convicted|acquitted)\b", r"\bshould be acquitted\b", r"\bevidence is admissible\b",
    r"\bconclusively (?:proves|established)\b",
]
SECTION_REF = re.compile(r"\b(BNSS|BNS|BSA)\b[^0-9]{0,12}(\d{1,3}[A-Z]?)|(?:s\.|Section)\s*(\d{1,3}[A-Z]?)[^A-Za-z]{0,6}(BNSS|BNS|BSA)\b", re.I)


def retrieved_pairs(prompt_text):
    """(act, section) pairs listed in the RETRIEVED LEGAL PROVISIONS block."""
    block = prompt_text.split("RETRIEVED LEGAL PROVISIONS", 1)[-1].split("PROSECUTION CLAIMS", 1)[0]
    return {(m[0] or m[3]).upper() + " " + (m[1] or m[2]) for m in SECTION_REF.findall(block)}


def cited_pairs(items):
    out = set()
    for it in items or []:
        refs = it.get("section_refs", []) if isinstance(it, dict) else []
        text = " ".join(refs if isinstance(refs, list) else [str(refs)])
        for m in SECTION_REF.findall(text):
            out.add((m[0] or m[3]).upper() + " " + (m[1] or m[2]))
    return out


def check(raw_text, data, prompt_text):
    allowed = retrieved_pairs(prompt_text)
    cited = cited_pairs(data.get("legal_ingredients")) | cited_pairs(data.get("legal_authorities"))
    flat = json.dumps(data, ensure_ascii=False).lower()
    return {
        "missing_keys": [k for k in REQUIRED_KEYS if k not in data],
        "cited_sections": sorted(cited),
        "invented_sections": sorted(cited - allowed),
        "label_ok": str(data.get("executive_summary", "")).startswith(LABEL),
        "verdict_phrases": [p for p in VERDICT_PATTERNS if re.search(p, flat)],
        "counts": {k: len(data[k]) for k in REQUIRED_KEYS if isinstance(data.get(k), list)},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--prompt", default=str(PROJECT_ROOT / "data" / "_prompt_sample.json"))
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--num-predict", type=int, default=4096)
    ap.add_argument("--url", default="http://localhost:11434")
    args = ap.parse_args()

    messages = json.loads(Path(args.prompt).read_text(encoding="utf-8"))
    prompt_text = messages[-1]["content"]
    payload = {
        "model": args.model, "messages": messages, "stream": False, "format": "json",
        "options": {"num_ctx": args.num_ctx, "num_predict": args.num_predict, "temperature": 0.1},
    }
    t0 = time.time()
    resp = httpx.post(f"{args.url}/api/chat", json=payload, timeout=900)
    resp.raise_for_status()
    secs = time.time() - t0
    body = resp.json()
    raw = body["message"]["content"]

    ps = httpx.get(f"{args.url}/api/ps", timeout=10).json().get("models", [])
    loaded = next((m for m in ps if m.get("name", "").startswith(args.model.split(":")[0])), {})

    try:
        data = json.loads(raw)
        parsed = True
    except json.JSONDecodeError:
        data, parsed = {}, False

    report = {
        "model": args.model, "seconds": round(secs, 1),
        "prompt_tokens": body.get("prompt_eval_count"), "output_tokens": body.get("eval_count"),
        "tokens_per_second": round(body.get("eval_count", 0) / (body.get("eval_duration", 1) / 1e9), 1),
        "done_reason": body.get("done_reason"),
        "vram_gb": round(loaded.get("size_vram", 0) / 1e9, 2), "total_gb": round(loaded.get("size", 0) / 1e9, 2),
        "json_parsed": parsed,
    }
    if parsed:
        report.update(check(raw, data, prompt_text))
    print(json.dumps(report, indent=2, ensure_ascii=False))

    out_dir = PROJECT_ROOT / "data" / "validation" / "llm_outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.model.replace(":", "_").replace("/", "_")
    (out_dir / f"{stem}.json").write_text(raw, encoding="utf-8")
    (out_dir / f"{stem}_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
