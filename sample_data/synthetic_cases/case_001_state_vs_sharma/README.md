# Synthetic Case 001 — State vs. Rajesh Sharma

> **SYNTHETIC DATA — FOR DEVELOPMENT AND TESTING ONLY**
> All names, facts, dates, locations, and legal references in this directory are
> entirely fictional and created for software testing purposes only.
> They do not represent any real person, case, court, or legal proceeding.

## Scenario

**Case Number:** FIR/2024/DL/001-SYN
**Court:** Additional Sessions Court (Synthetic), New Delhi
**Applicable Laws:** Bharatiya Nyaya Sanhita, 2023 (BNS); Bharatiya Nagarik Suraksha
Sanhita, 2023 (BNSS); Bharatiya Sakshya Adhiniyam, 2023 (BSA)

**Alleged Offences (BNS):**
- Section 303(2) — Theft
- Section 115(2) — Voluntarily causing grievous hurt

**Stage:** FIR Registered → Investigation

## Parties

| Role | Name |
|------|------|
| Accused | Rajesh Sharma (fictional) |
| Complainant | Meena Verma (fictional) |
| Investigating Officer | SI Prakash Kumar (fictional) |
| Public Prosecutor | Adv. Sunita Rao (fictional) |

## Files in this Directory

| File | Description |
|------|-------------|
| `fir.txt` | Synthetic First Information Report |
| `complaint.txt` | Synthetic written complaint by complainant |
| `police_report.txt` | Synthetic preliminary police report |

## Notes for Testers

- These documents are plain text so they work without installing PyMuPDF or python-docx.
- The load script `scripts/load_synthetic_case.py` registers this case via the API and
  uploads all three documents.
- Legal section references (BNS 303, BNS 115) are used for illustrative purposes in the
  prototype's retrieval testing; actual statutory text will be ingested in Phase 2.
