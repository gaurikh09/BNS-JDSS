"""
scripts/load_synthetic_case.py
───────────────────────────────
Loads the synthetic Case 001 (State vs. Sharma) into a running BNS-JDSS
instance by calling the REST API directly.

Usage
-----
    # Start the dev server first:
    #   python manage.py runserver
    #
    # Then in a separate terminal:
    python scripts/load_synthetic_case.py

The script will:
1. Register a RESEARCH user (or reuse if exists).
2. Log in and obtain a JWT token.
3. Register the synthetic case.
4. Upload all three synthetic documents.
5. Print a summary of the created resources.

Configuration
-------------
Edit the BASE_URL, USERNAME, and PASSWORD constants below, or set the
corresponding environment variables.
"""

import os
import sys
import json
from pathlib import Path

# ── Configuration ─────────────────────────────────────────────────────
BASE_URL = os.environ.get("BNS_API_URL", "http://127.0.0.1:8000")
USERNAME = os.environ.get("BNS_DEMO_USER", "demo_researcher")
PASSWORD = os.environ.get("BNS_DEMO_PASS", "DemoPass@2024!")
EMAIL = os.environ.get("BNS_DEMO_EMAIL", "demo@bns-jdss.example")

CASE_DIR = Path(__file__).parent.parent / "sample_data" / "synthetic_cases" / "case_001_state_vs_sharma"

DOCUMENTS = [
    {"path": CASE_DIR / "fir.txt",          "type": "FIR",          "title": "FIR No. FIR/2024/DL/001-SYN"},
    {"path": CASE_DIR / "complaint.txt",    "type": "COMPLAINT",    "title": "Written Complaint — Meena Verma"},
    {"path": CASE_DIR / "police_report.txt","type": "POLICE_REPORT","title": "Preliminary Police Report (16 Mar 2024)"},
]


def main():
    try:
        import requests
    except ImportError:
        print("ERROR: 'requests' package is required. Run: pip install requests")
        sys.exit(1)

    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})

    # ── 1. Register user (ignore 400 if already exists) ───────────────
    print(f"[1/4] Registering demo user '{USERNAME}' ...")
    resp = session.post(f"{BASE_URL}/api/auth/register/", json={
        "username": USERNAME,
        "email": EMAIL,
        "first_name": "Demo",
        "last_name": "Researcher",
        "password": PASSWORD,
        "password2": PASSWORD,
        "role": "RESEARCH",
        "organisation": "BNS-JDSS Development",
    })
    if resp.status_code == 201:
        print("   User created.")
    elif resp.status_code == 400:
        print("   User already exists (continuing).")
    else:
        print(f"   Unexpected response: {resp.status_code} {resp.text}")

    # ── 2. Log in ──────────────────────────────────────────────────────
    print(f"[2/4] Logging in ...")
    resp = session.post(f"{BASE_URL}/api/auth/login/", json={
        "username": USERNAME,
        "password": PASSWORD,
    })
    if resp.status_code != 200:
        print(f"   Login failed: {resp.status_code} {resp.text}")
        sys.exit(1)

    token = resp.json()["access"]
    session.headers.update({
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    })
    print(f"   Logged in. Role: {resp.json()['user']['role']}")

    # ── 3. Register case ───────────────────────────────────────────────
    print("[3/4] Registering synthetic case ...")
    case_payload = {
        "case_number": "FIR/2024/DL/001-SYN",
        "title": "State vs. Rajesh Sharma (Synthetic)",
        "category": "NON_BAILABLE",
        "stage": "INVESTIGATION",
        "court_name": "Additional Sessions Court (Synthetic)",
        "jurisdiction_district": "Central Delhi (Synthetic)",
        "jurisdiction_state": "Delhi",
        "incident_date": "2024-03-14",
        "incident_location": "Junction of Arya Samaj Road and Bank Street, Karol Bagh (Synthetic)",
        "incident_summary": (
            "Alleged snatching of handbag and causing grievous hurt. "
            "Accused apprehended at scene. Property partially recovered. "
            "SYNTHETIC CASE FOR DEVELOPMENT TESTING ONLY."
        ),
        "applicable_acts": ["BNS", "BNSS", "BSA"],
        "legal_version_note": "BNS/BNSS/BSA 2023 — effective 1 July 2024 (synthetic note)",
        "is_synthetic": True,
        "parties": [
            {
                "role": "STATE",
                "name": "State (NCT of Delhi) (Synthetic)",
                "representative_name": "Adv. Sunita Rao (Synthetic)",
            },
            {
                "role": "ACCUSED",
                "name": "Rajesh Sharma (Synthetic)",
                "age": 28,
            },
            {
                "role": "COMPLAINANT",
                "name": "Meena Verma (Synthetic)",
                "age": 42,
            },
        ],
    }

    resp = session.post(f"{BASE_URL}/api/cases/", json=case_payload)
    if resp.status_code == 201:
        case = resp.json()
        case_id = case["id"]
        print(f"   Case registered: {case_id}")
    elif resp.status_code == 400 and "case_number" in resp.text:
        print("   Case already exists. Searching for it ...")
        resp2 = session.get(f"{BASE_URL}/api/cases/")
        cases = resp2.json().get("results", [])
        match = [c for c in cases if c["case_number"] == "FIR/2024/DL/001-SYN"]
        if not match:
            print("   Could not find existing case. Exiting.")
            sys.exit(1)
        case_id = match[0]["id"]
        print(f"   Using existing case: {case_id}")
    else:
        print(f"   Case registration failed: {resp.status_code} {resp.text}")
        sys.exit(1)

    # ── 4. Upload documents ────────────────────────────────────────────
    print("[4/4] Uploading synthetic documents ...")
    # Remove JSON content-type for multipart uploads
    upload_headers = {k: v for k, v in session.headers.items() if k != "Content-Type"}

    for doc_info in DOCUMENTS:
        doc_path = doc_info["path"]
        if not doc_path.exists():
            print(f"   SKIP: {doc_path.name} not found.")
            continue

        with open(doc_path, "rb") as f:
            resp = requests.post(
                f"{BASE_URL}/api/documents/upload/",
                headers=upload_headers,
                data={
                    "case": str(case_id),
                    "document_type": doc_info["type"],
                    "title": doc_info["title"],
                },
                files={"file": (doc_path.name, f, "text/plain")},
            )

        if resp.status_code == 201:
            doc = resp.json()
            print(f"   Uploaded: {doc_path.name}  "
                  f"pages={doc['page_count']}  "
                  f"status={doc['extraction_status']}")
        else:
            print(f"   Upload failed for {doc_path.name}: {resp.status_code} {resp.text[:200]}")

    print("\n=== Synthetic case load complete ===")
    print(f"Case ID  : {case_id}")
    print(f"API URL  : {BASE_URL}/api/cases/{case_id}/")
    print(f"API docs : {BASE_URL}/api/docs/")


if __name__ == "__main__":
    main()
