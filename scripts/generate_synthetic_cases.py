"""
scripts/generate_synthetic_cases.py
───────────────────────────────────
Configurable generator for clearly-labelled SYNTHETIC criminal cases.

All names, locations, dates, and events are entirely fictional.
The generator creates case files in data/raw/synthetic_cases/ that can
be loaded by the existing load scripts.

Scenarios included (10):
  1. Simple theft with clear evidence
  2. Missing or incomplete evidence
  3. Conflicting witness accounts
  4. Disputed identification (no TI parade)
  5. Incomplete document extraction (scanned FIR)
  6. Conflicting dates in FIR vs complaint
  7. Electronic evidence with uncertain provenance
  8. Alternative explanations of same events
  9. Unsupported prosecution claim (circumstantial only)
  10. Defence alibi with corroboration gap

Usage
-----
    python scripts/generate_synthetic_cases.py                    # generates 10 cases
    python scripts/generate_synthetic_cases.py --count 5          # generates 5 cases
    python scripts/generate_synthetic_cases.py --output data/raw/synthetic_cases/
"""

import argparse
import json
import os
import random
import sys
from pathlib import Path
from datetime import date, timedelta

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# ── Fictional data pools ──────────────────────────────────────────────

NAMES_ACCUSED = [
    "Rajesh Sharma", "Amit Verma", "Sunil Gupta", "Vikram Patel",
    "Deepak Singh", "Manoj Kumar", "Ravi Nair", "Arjun Reddy",
    "Karan Mehta", "Suresh Yadav",
]
NAMES_COMPLAINANT = [
    "Meena Verma", "Priya Iyer", "Anita Desai", "Sunita Rao",
    "Geeta Nair", "Lakshmi Pillai", "Kavita Joshi", "Reema Shah",
]
NAMES_WITNESS = [
    "Ashok Tiwari", "Ramesh Chandra", "Suresh Malhotra", "Prakash Rao",
    "Dinesh Agarwal", "Naresh Kapoor", "Vinod Saxena", "Mohan Bhatia",
]
LOCATIONS = [
    "Karol Bagh (Synthetic)", "Connaught Place (Synthetic)",
    "Lajpat Nagar (Synthetic)", "Saket (Synthetic)",
    "Dwarka Sector 12 (Synthetic)", "Rohini (Synthetic)",
]
OFFENCES = [
    {"section": "303", "name": "Theft", "punishment": "Rigorous imprisonment 1-3 years and fine."},
    {"section": "115(2)", "name": "Voluntarily causing grievous hurt",
     "punishment": "Imprisonment not less than 10 years and up to life, and fine."},
    {"section": "309", "name": "Robbery",
     "punishment": "Rigorous imprisonment 3-10 years, or 14 years on highway at night."},
    {"section": "318", "name": "Cheating",
     "punishment": "Imprisonment up to 7 years and fine."},
    {"section": "351", "name": "Criminal intimidation",
     "punishment": "Imprisonment up to 2 years, or fine, or both."},
]


# ── Scenario templates ─────────────────────────────────────────────────

SCENARIOS = [
    {
        "name": "simple_theft_clear_evidence",
        "title": "State vs. {accused} — Simple Theft with Recovered Property",
        "description": (
            "Straightforward theft case. Accused apprehended at scene with stolen property. "
            "Eyewitness identification, medical evidence for injury, clear chain of custody."
        ),
        "factors": {"identification": "clear", "evidence": "complete",
                     "witness_consistency": "consistent", "dates_consistent": True},
    },
    {
        "name": "missing_incomplete_evidence",
        "title": "State vs. {accused} — Missing Evidence Chain",
        "description": (
            "Theft case where the chain of custody has a gap. The seized property "
            "was not immediately sealed under panchnama. One evidence item was lost."
        ),
        "factors": {"identification": "moderate", "evidence": "incomplete",
                     "witness_consistency": "consistent", "dates_consistent": True,
                     "custody_gap": True},
    },
    {
        "name": "conflicting_witness_accounts",
        "title": "State vs. {accused} — Conflicting Witness Statements",
        "description": (
            "Two eyewitnesses give materially different accounts of the time and "
            "appearance of the accused. Section 161 vs examination-in-chief differ."
        ),
        "factors": {"identification": "disputed", "evidence": "moderate",
                     "witness_consistency": "conflicting", "dates_consistent": True},
    },
    {
        "name": "disputed_identification_no_parade",
        "title": "State vs. {accused} — Disputed Identification (No TI Parade)",
        "description": (
            "Complainant identifies accused in court but no test identification "
            "parade was conducted. Defence argues identification is unreliable."
        ),
        "factors": {"identification": "disputed", "evidence": "moderate",
                     "witness_consistency": "consistent", "dates_consistent": True,
                     "no_ti_parade": True},
    },
    {
        "name": "incomplete_document_extraction",
        "title": "State vs. {accused} — Scanned FIR (Incomplete Text)",
        "description": (
            "The FIR document is a scanned copy with no text layer. OCR has not "
            "been run. The complaint document is digital and extractable."
        ),
        "factors": {"identification": "moderate", "evidence": "moderate",
                     "witness_consistency": "consistent", "dates_consistent": True,
                     "scanned_fir": True},
    },
    {
        "name": "conflicting_dates",
        "title": "State vs. {accused} — FIR Date vs Complaint Date Discrepancy",
        "description": (
            "The FIR records the incident date as 14 March but the written complaint "
            "mentions 15 March. The time of incident also differs by 2 hours."
        ),
        "factors": {"identification": "moderate", "evidence": "moderate",
                     "witness_consistency": "consistent", "dates_consistent": False},
    },
    {
        "name": "electronic_evidence_uncertain_provenance",
        "title": "State vs. {accused} — Electronic Evidence with Uncertain Provenance",
        "description": (
            "CCTV footage allegedly shows the accused but the footage was obtained "
            "from a private camera without proper seizure documentation. Hash "
            "integrity is unverified."
        ),
        "factors": {"identification": "electronic", "evidence": "electronic_uncertain",
                     "witness_consistency": "consistent", "dates_consistent": True,
                     "electronic_provenance_issue": True},
    },
    {
        "name": "alternative_explanations",
        "title": "State vs. {accused} — Alternative Explanation of Events",
        "description": (
            "Defence offers an alternative explanation: the accused was retrieving "
            "his own property mistakenly believed stolen. Both sides have plausible "
            "but unverified accounts."
        ),
        "factors": {"identification": "moderate", "evidence": "moderate",
                     "witness_consistency": "consistent", "dates_consistent": True,
                     "alternative_explanation": True},
    },
    {
        "name": "unsupported_prosecution_claim",
        "title": "State vs. {accused} — Circumstantial Evidence Only",
        "description": (
            "No direct eyewitness. Prosecution relies solely on circumstantial "
            "evidence: accused was seen near the scene 30 minutes before the "
            "alleged incident. Recovery of stolen goods from a different location."
        ),
        "factors": {"identification": "circumstantial", "evidence": "circumstantial",
                     "witness_consistency": "n/a", "dates_consistent": True,
                     "circumstantial_only": True},
    },
    {
        "name": "defence_alibi_corroboration_gap",
        "title": "State vs. {accused} — Defence Alibi with Corroboration Gap",
        "description": (
            "Defence claims the accused was at a different location. One alibi "
            "witness supports this but was not examined during investigation. "
            "Receipt evidence is available but not disclosed in time."
        ),
        "factors": {"identification": "disputed", "evidence": "moderate",
                     "witness_consistency": "consistent", "dates_consistent": True,
                     "alibi_gap": True},
    },
]


def generate_case(idx: int, scenario: dict, output_dir: Path, seed: int = None):
    """Generate a single synthetic case directory with all documents."""
    if seed is not None:
        random.seed(seed + idx)

    accused = random.choice(NAMES_ACCUSED)
    complainant = random.choice(NAMES_COMPLAINANT)
    witness = random.choice(NAMES_WITNESS)
    location = random.choice(LOCATIONS)
    offence = random.choice(OFFENCES)
    incident_date = date(2024, random.randint(1, 10), random.randint(1, 28))
    case_num = f"SYN/{2024}/{idx+1:03d}"

    scenario_title = scenario["title"].format(accused=accused)
    factors = scenario["factors"]

    case_dir = output_dir / f"case_{idx+1:03d}_{scenario['name']}"
    case_dir.mkdir(parents=True, exist_ok=True)

    # ── Case metadata ─────────────────────────────────────────────────
    metadata = {
        "_comment": "SYNTHETIC DATA — FOR DEVELOPMENT TESTING ONLY. NOT A REAL LEGAL RECORD.",
        "case_number": case_num,
        "title": scenario_title,
        "category": "NON_BAILABLE",
        "stage": "INVESTIGATION",
        "court_name": "Additional Sessions Court (Synthetic)",
        "jurisdiction_state": "Delhi",
        "incident_date": incident_date.isoformat(),
        "incident_location": location,
        "applicable_acts": ["BNS", "BNSS", "BSA"],
        "is_synthetic": True,
        "scenario_name": scenario["name"],
        "scenario_description": scenario["description"],
        "offence_section": offence["section"],
        "offence_name": offence["name"],
        "parties": [
            {"role": "STATE", "name": "State (Synthetic)"},
            {"role": "ACCUSED", "name": f"{accused} (Synthetic)", "age": random.randint(22, 45)},
            {"role": "COMPLAINANT", "name": f"{complainant} (Synthetic)", "age": random.randint(25, 60)},
        ],
    }

    # ── FIR ────────────────────────────────────────────────────────────
    fir_time = "21:30" if factors.get("dates_consistent", True) else \
               (random.choice(["19:30", "21:30"]) if not factors.get("dates_consistent") else "21:30")
    fir_date = incident_date.isoformat() if factors.get("dates_consistent", True) else \
               (incident_date + timedelta(days=1)).isoformat()

    fir_text = f"""FIRST INFORMATION REPORT
[SYNTHETIC DOCUMENT — FOR DEVELOPMENT TESTING ONLY — NOT A REAL LEGAL RECORD]

FIR No.       : {case_num}
Date and Time : {fir_date}, {fir_time} IST
Police Station: {location} Police Station (Synthetic)
District      : Central Delhi (Synthetic)
State         : Delhi
Reported by   : {complainant} (Synthetic)

Section(s)    : Section {offence['section']} BNS ({offence['name']})

---

STATEMENT OF COMPLAINANT (recorded by SI {witness.split()[-1]}):

I, {complainant}, aged approximately {random.randint(25,60)} years, residing at
Flat No. {random.randint(1,50)}, {location}, Delhi (Synthetic), state as follows:

On {incident_date.strftime('%d %B %Y')}, at approximately {fir_time} hours, I was
returning home on foot from a local market near {location}. {"A man approached me from behind and snatched my handbag." if offence['section'] == '303' else "An incident occurred as described below."}

{"The handbag contained cash of approximately Rs. " + str(random.randint(2000,15000)) + "/-, a mobile phone, and personal documents." if offence['section'] == '303' else ""}

{"When I resisted, the person pushed me forcefully. I fell to the ground and sustained injuries to my right wrist and left knee." if '115' in offence['section'] else ""}

I shouted for help. {"Mr. " + witness + ", a bystander, assisted me and called the police." if factors.get('witness_consistency') != 'n/a' else "No independent witness was present at the scene."}

{"The accused was apprehended by constables nearby. I identified him as " + accused + ", whom I had seen in the locality before." if factors.get('identification') == 'clear' or factors.get('identification') == 'moderate' else "The accused was not apprehended at the scene. Identification is based on later circumstances."}

{"NOTE: No test identification parade was conducted." if factors.get('no_ti_parade') else ""}

Signature of Complainant: {complainant}
Date: {fir_date}

FIR REGISTERED BY: SI {witness.split()[-1]}
Date: {fir_date}  Time: {fir_time} IST

[SYNTHETIC DOCUMENT — ENDS HERE]
"""

    # ── Complaint ──────────────────────────────────────────────────────
    complaint_text = f"""WRITTEN COMPLAINT
[SYNTHETIC DOCUMENT — FOR DEVELOPMENT TESTING ONLY]

To, The Station House Officer
{location} Police Station (Synthetic), New Delhi

Subject: Written complaint regarding incident on {incident_date.strftime('%d %B %Y')}

I, {complainant} (Synthetic), respectfully submit the following complaint:

1. On {fir_date} at approximately {fir_time} hours, I was {"walking home from the market" if offence['section'] == '303' else "present at the location"} near {location}.

2. {"An individual whom I later identified as " + accused + " (Synthetic) came from behind and grabbed my handbag." if factors.get('identification') != 'circumstantial' else "I was not present at the scene. I discovered the theft upon returning home."}

3. {"I held on to the strap and the accused pushed me. I sustained injuries." if '115' in offence['section'] else "The incident caused me loss and distress."}

4. {"I identified the accused at the scene within minutes of apprehension." if factors.get('identification') in ('clear','moderate') else "I could not identify the accused directly."}

5. I request that appropriate action be taken as per law.

Yours faithfully,
{complainant}
Date: {fir_date}

[SYNTHETIC DOCUMENT — ENDS HERE]
"""

    # ── Defence submission ──────────────────────────────────────────────
    defence_text = f"""DEFENCE WRITTEN SUBMISSION
[SYNTHETIC DOCUMENT — FOR DEVELOPMENT TESTING ONLY]

IN THE COURT OF ADDITIONAL SESSIONS JUDGE (SYNTHETIC)
NEW DELHI

CASE NO. {case_num}
STATE vs. {accused.upper()} (SYNTHETIC)

DEFENCE WRITTEN SUBMISSION

1. The accused {accused} (Synthetic) denies all allegations.

{"2. IDENTIFICATION: The identification is disputed. No test identification parade was conducted. The complainant's identification is unreliable." if factors.get('no_ti_parade') or factors.get('identification') == 'disputed' else "2. The accused does not dispute presence at the location but denies the alleged act."}

{"3. ALIBI: The accused was at a different location at the time of the alleged incident. One witness supports this alibi but was not examined during investigation." if factors.get('alibi_gap') else ""}

{"4. ALTERNATIVE EXPLANATION: The accused was retrieving his own property which had been mistakenly taken. There was no dishonest intention." if factors.get('alternative_explanation') else ""}

{"5. CIRCUMSTANTIAL: The prosecution relies solely on circumstantial evidence. No direct eyewitness places the accused at the scene at the time of the offence." if factors.get('circumstantial_only') else ""}

{"6. EVIDENCE CHAIN: The chain of custody has a gap. The seized property was not immediately sealed." if factors.get('custody_gap') else ""}

{"7. ELECTRONIC EVIDENCE: The CCTV footage was obtained without proper seizure documentation. Hash integrity is unverified." if factors.get('electronic_provenance_issue') else ""}

{"8. DATE DISCREPANCY: The FIR records the incident as {fir_date} but the complaint mentions a different date. This discrepancy has not been explained." if not factors.get('dates_consistent') else ""}

Filed by: Adv. {random.choice(NAMES_WITNESS)} (Synthetic), Defence Counsel
Date: {(incident_date + timedelta(days=40)).isoformat()}

[SYNTHETIC DOCUMENT — ENDS HERE]
"""

    # ── Save files ──────────────────────────────────────────────────────
    with open(case_dir / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    with open(case_dir / "fir.txt", "w", encoding="utf-8") as f:
        f.write(fir_text)

    with open(case_dir / "complaint.txt", "w", encoding="utf-8") as f:
        f.write(complaint_text)

    with open(case_dir / "defence_submission.txt", "w", encoding="utf-8") as f:
        f.write(defence_text)

    with open(case_dir / "README.md", "w", encoding="utf-8") as f:
        f.write(f"""# Synthetic Case {idx+1:03d} — {scenario_title}

> **SYNTHETIC DATA — FOR DEVELOPMENT TESTING ONLY**
> All names, facts, dates, locations are entirely fictional.

## Scenario: {scenario['name']}

{scenario['description']}

## Factors
{json.dumps(factors, indent=2)}

## Files
- `metadata.json` — case metadata
- `fir.txt` — synthetic FIR
- `complaint.txt` — synthetic written complaint
- `defence_submission.txt` — synthetic defence submission

## Note
This case is designed to test the following aspects:
{scenario['description']}
""")

    return case_dir.name


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic criminal case datasets.")
    parser.add_argument("--count", type=int, default=10, help="Number of cases to generate.")
    parser.add_argument("--output", default="data/raw/synthetic_cases/",
                        help="Output directory.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility.")
    args = parser.parse_args()

    output_dir = PROJECT_ROOT / args.output
    output_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("BNS-JDSS Synthetic Case Generator")
    print("=" * 60)
    print(f"  Count   : {args.count}")
    print(f"  Output  : {output_dir}")
    print(f"  Seed    : {args.seed}")
    print("=" * 60)

    # Select scenarios
    if args.count <= len(SCENARIOS):
        selected = SCENARIOS[:args.count]
    else:
        # Repeat with different random seeds for additional cases
        selected = []
        for i in range(args.count):
            selected.append(SCENARIOS[i % len(SCENARIOS)])

    print(f"\nGenerating {len(selected)} synthetic case(s) ...\n")
    for idx, scenario in enumerate(selected):
        case_name = generate_case(idx, scenario, output_dir, seed=args.seed)
        print(f"  [{idx+1:2d}/{len(selected)}] {case_name} — {scenario['name']}")

    print(f"\n{'='*60}")
    print(f"  Generated {len(selected)} synthetic case(s)")
    print(f"  Location: {output_dir}")
    print(f"{'='*60}")
    print("\nNOTE: All data is SYNTHETIC. Names, locations, dates, and events")
    print("are entirely fictional and for development testing only.")


if __name__ == "__main__":
    main()
