# Legal Knowledge Base — Sample Data

> **Status:** Development seed data for Phase 2 testing.
>
> The JSON files in this directory contain a **curated representative subset**
> of sections from BNS, BNSS, and BSA.  The statutory text is drawn from
> the officially published Acts available at:
>
> - India Code: https://www.indiacode.nic.in/
> - MHA New Criminal Laws: https://www.mha.gov.in/en/commoncontent/new-criminal-laws
>
> Every entry is marked `"verification_status": "EXTRACTED"` until a human
> reviewer confirms it against the official published text.  Entries must
> **never** be treated as authoritative unless marked `"HUMAN_REVIEWED"`.
>
> **Do not fabricate sections.**  If a section is not yet loaded, leave it
> absent rather than inventing statutory text.

## Files

| File | Contents |
|------|----------|
| `acts.json` | Act metadata (BNS, BNSS, BSA) |
| `bns_sections.json` | Selected BNS sections (offences, penalties) |
| `bnss_sections.json` | Selected BNSS sections (procedure, bail, trial) |
| `bsa_sections.json` | Selected BSA sections (evidence rules) |
| `judgments.json` | Placeholder judgment records (all UNVERIFIED) |

## Schema for sections JSON

```json
{
  "act_code": "BNS",
  "section_number": "303",
  "heading": "Theft",
  "statutory_text": "...",
  "punishment": "...",
  "bailable": false,
  "cognizable": true,
  "replaces_ipc_section": "378",
  "ingredients": ["..."],
  "exceptions": ["..."],
  "source_url": "https://...",
  "verification_status": "EXTRACTED"
}
```
