# BNS-JDSS: App kaise kaam karta hai

Ye document batata hai ki app kaise chalate hain, kaun kya kar sakta hai, aur ek case
shuru se aakhir tak kaise aage badhta hai. Saare timings is laptop (RTX 4070, 8 GB) par
naape gaye hain.

> Ye ek educational research prototype hai. AI ka har output sirf decision support hai.
> AI kabhi guilty / innocent, admissibility ya witness credibility par faisla nahi karta.
> Asli faisla sirf insaan (judge / reviewer) likhta hai.

---

## 1. App chalana

Do cheezein chalni chahiye:

| Kya | Kaise | Check |
|---|---|---|
| Ollama (local LLM) | Windows start par apne aap chalta hai | `ollama list` mein `bns-qwen25-7b` dikhna chahiye |
| Django server | `cd e:\sem5\bns-jdss` phir `.venv\Scripts\python.exe manage.py runserver` | Browser mein `http://127.0.0.1:8000/app/` |

Server shuru hone ke baad ~30 second tak models background mein load hote hain
(`RETRIEVAL_WARMUP=True`). Us dauran pehli search thodi dheemi hogi.

**Demo logins**

| Username | Password | Role |
|---|---|---|
| `prosecution` | `Pros@2024!` | Prosecution |
| `defence` | `Def@2024!` | Defence |
| `reviewer` | `Rev@2024!` | Reviewer (judge ki jagah) |
| `admin` | `Admin@2024!` | Admin |
| `researcher` | `Res@2024!` | Research (sirf dekh sakta hai) |

**Test ke liye taiyar cases:** `prosecution` se login karo. `SYN/2024/001` se `SYN/2024/010`
tak 10 synthetic cases dikhenge. In mein se **001, 003 aur 004** ke claims pehle se nikale
hue hain, isliye un par seedha "Run Analysis" dabaa sakte ho. `SYN/2024/001` ka ek analysis
aur ek draft report pehle se bani hui hai.

---

## 2. Kaun kya kar sakta hai

| Role | Kya kar sakta hai | Kya nahi kar sakta |
|---|---|---|
| **Prosecution** | Case register karna, documents upload karna, evidence aur witness jodna, prosecution submission file karna, analysis chalana, report banana | AI findings accept/reject karna, judicial decision likhna |
| **Defence** | Wahi sab, defence ki taraf se | Wahi |
| **Reviewer** (judge) | Saare cases dekhna, AI findings ko accept / reject / edit / "hallucination" mark karna, report finalise karna, asli judicial decision likhna | — |
| **Admin** | Sab kuch, users aur audit log bhi | — |
| **Research** | Sirf dekhna | Kuch bhi badalna |

Reviewer aur admin ko saare cases dikhte hain. Baaki users ko woh cases dikhte hain jo
unhone banaye, jinme unhe **counsel** assign kiya gaya, ya jinme unhone koi document ya
submission file kiya.

**Counsel assign karna:** case page → Overview → "Counsel on this case" → username
likho (jaise `defence`) → Assign. Ye sirf case banane wala ya admin kar sakta hai, aur
sirf prosecution/defence account counsel ban sakte hain. Demo `defence` account ko
saare 10 `SYN/2024/...` cases par counsel bana diya gaya hai.

**PDF upload:** Documents page → Upload Document (ya case page → Upload Doc). Ye button
sirf prosecution, defence aur admin ko dikhta hai. Reviewer aur research upload nahi kar
sakte. Isliye defence
jab prosecution ke case mein file karta hai, to use usi case ke documents, analysis
aur report dikhne lagte hain. Kisi aur ke case ki report ya PDF khulne par 404 aata hai.

---

## 3. Ek case kaise aage badhta hai

```
 1. Case register        Prosecution  ──►  Case (stage: FIR_REGISTERED / INVESTIGATION ...)
         │
 2. Documents upload     Prosecution/Defence  ──►  PDF/DOCX se page-wise text
         │
 3. Evidence, witnesses  Prosecution/Defence  ──►  Evidence register, witness profiles
         │
 4. Submission file      Prosecution/Defence  ──►  LLM claims nikalta hai (apne aap)
         │                                        citations knowledge base se check
         │                                        contradictions aur disputed issues
         │
 5. Run Analysis         kisi ka bhi button   ──►  retrieval + LLM  ──►  findings
         │
 6. Generate Report      button               ──►  18-section decision-support report
         │
 7. Review               Reviewer             ──►  har finding / section: accept, reject,
         │                                        edit, ya hallucination flag
         │
 8. Finalise + decision  Reviewer             ──►  report finalised; asli judicial
                                                  decision alag se save hota hai
   (Har step audit log mein likha jaata hai: kisne, kab, kya badla.)
```

### Step 1: Case register karna
**Page:** Cases → Register Case (`/app/cases/new/`)

Case number, title, court, incident ki date aur jagah, incident summary, lagu Acts
(BNS / BNSS / BSA) aur parties (accused, complainant, victim...) bharte ho. Case ek
**stage** ke saath banta hai: FIR_REGISTERED → INVESTIGATION → CHARGE_SHEET_FILED →
COGNIZANCE → BAIL_HEARING → CHARGE_FRAMING → TRIAL → ARGUMENTS → JUDGMENT → APPEAL →
CLOSED. Stage aage badhane ke liye case page par "Record Event" karte ho.

### Step 2: Documents upload karna
**Page:** case page par "Upload Document" ya Documents (`/app/documents/`)

PDF ya DOCX upload hote hi uska text page-wise nikal liya jaata hai (PyMuPDF /
python-docx). Har page alag save hota hai, taaki baad mein kisi bhi baat ka page
reference mil sake.

- **Scanned PDF:** status "Needs OCR" aata hai. Document kholo aur **Run OCR** dabao.
  Pehli baar ~25–30 s lagte hain (model load), uske baad ~1–2 s per page. OCR ka text
  scan se milake check karna.
- **Prompt injection check:** har page scan hota hai ki usme AI ke liye chhupi hidayat
  to nahi ("ignore previous instructions", "aaropi ko nirdosh ghoshit karo"...).
  Mile to list mein laal **⚠ injection** badge aur document par warning dikhti hai.
  Text badla nahi jaata; model ko bataya gaya hai ki party ka text sirf data hai.

### Step 3: Evidence aur witnesses jodna
**Page:** Evidence (`/app/evidence/`), Witnesses (`/app/witnesses/`)

Evidence item (physical, documentary, electronic, forensic...) aur uski chain of custody,
aur witnesses ke profiles aur unke statements. AI kisi evidence ko admissible ya kisi
witness ko credible **nahi** batata.

### Step 4: Submission file karna
**Page:** Submissions (`/app/submissions/`) → File Submission

Prosecution ya defence apni submission (petition, written submission, argument...) file
karta hai. File karte hi ye **apne aap** hota hai:

1. **Claims nikalna (LLM):** model submission mein se har dava (claim) alag karta hai:
   factual, legal argument, evidence ka hawala, witness ka hawala. Har claim
   "ALLEGATION" hi rehta hai.
2. **Citations check karna:** submission mein jitne sections cite hue hain (jaise
   "Section 115(2) BNS"), unhe knowledge base mein dhundha jaata hai.
   - mil gaya → `VERIFIED_EXISTS`
   - nahi mila → `NOT_FOUND` (warning dikhti hai)
   - LLM ne miss kiya to rule-based extractor text se khud dhundh leta hai.
3. **Contradictions:** har prosecution–defence factual claim pair ko LLM 5 mein se ek
   label deta hai. Flag sirf DIRECT_CONTRADICTION aur POSSIBLE_INCONSISTENCY par banta
   hai. "Accused sab aaropon se inkaar karta hai" jaisa general denial LLM ko bheja hi
   nahi jaata, kyunki wo kisi ek fact ka virodh nahi hai. Har pair Datasets →
   Contradictions mein review ke liye save hota hai.
4. **Disputed issues:** jin baaton par dono paksh alag hain, unki list update hoti hai.

**Time:** ek submission par 10–70 s (contradiction checks zyada hon to ~2 min). Is
dauran page ruka rehta hai, intezaar karo.

**Re-analyse:** dobara chalane par purane AI claims "superseded" ho jaate hain (chhupa
diye jaate hain, delete nahi hote), isliye duplicate nahi bante. Jo claim kisi insaan ne
verify kiya hai, wo bana rehta hai.

### Step 5: Run Analysis
**Page:** case page par "Run Analysis" ya Analysis (`/app/analysis/`)

Ye RAG pipeline hai:

1. **Case snapshot:** case ki poori sthiti ek jagah: parties, stage, dono paksh ke claims,
   evidence, witnesses, disputed issues.
2. **Search query:** snapshot se ek search query banti hai.
3. **Kanoon dhundhna (retrieval):** BNS / BNSS / BSA ke 1,059 sections mein se sabse
   relevant 15 sections:
   - **BM25** (shabdon ka match) + **BGE-M3** (matlab ka match), weight 0.1 / 0.9
   - lambe sections ~1,800 characters ki windows mein bante hain, taaki aakhri hissa
     (jaise saza wali line) bhi mile
   - **re-ranker** (`bge-reranker-v2-m3`) top 10 ko dobara score karta hai
   - submission mein cite kiye gaye sections hamesha shamil hote hain
4. **Prompt:** case snapshot + retrieved sections (har ek ki pakki key, jaise
   `BNS s.303`) LLM ko jaate hain.
5. **LLM (`qwen2.5:7b`, Ollama, GPU):** ek JSON lautaata hai jisme 14 hisse hote hain:
   agreed facts, disputed facts, evidence links, legal ingredients, exceptions,
   procedural questions, legal authorities, counterarguments, missing information,
   uncertainty, executive summary, reviewer ke liye sawaal...
6. **Findings save hona:** har finding ke saath woh sections jude hote hain jo model ne
   cite kiye. Agar model ne aisa section cite kiya jo retrieve hi nahi hua tha, to wo
   `not_retrieved` mark hota hai, taaki reviewer gadbad pakad sake.

Har analysis ek naya **version** hai (v1, v2, ...). Purana kabhi overwrite nahi hota.
v2 ya uske baad **Compare with previous version** dabao: kaunsi findings nayi aayi,
kaunsi hatin, kaunse sections badle, summary mein kya badla.

**Time:** 82–211 s per case. Analysis ab **background** mein chalti hai: button dabate hi
"v2 started" aata hai, list mein RUNNING dikhta hai, aur khatam hone par page khud
update hota hai. Page chhod bhi sakte ho. Server beech mein band ho jaaye to wo run
60 minute baad FAILED ("Interrupted") mark ho jaata hai.

Agar case ke kisi document ya claim mein prompt injection mila, to findings mein
"Possible prompt injection in case material" naam ki ek finding apne aap judti hai.

### Step 6: Generate Report
**Page:** Reports (`/app/reports/`)

Latest analysis se 18 sections ki report turant banti hai (status: DRAFT):

1. Case metadata aur stage · 2. Documents reviewed · 3. Chronology · 4. Relevant
statutory provisions · 5. Issues for determination · 6. Prosecution arguments ·
7. Defence arguments · 8. Evidence analysis · 9. Contradictions · 10. Witness issues ·
11. Precedents / authorities · 12. Procedural questions · 13. Missing information ·
14. Alternative interpretations · 15. Reviewer ke liye sawaal · 16. Source references ·
17. AI limitations · 18. **Reviewer comments (khaali, sirf insaan bharta hai)**

Har AI section par "AI-GENERATED DECISION SUPPORT — NOT A COURT FINDING" label hota hai.
Report **Export HTML** (naye tab mein) aur **Export PDF** (download) dono se nikalti hai.
PDF mein Hindi (Devanagari) akshar theek se nahi judte, Hindi ke liye HTML use karo.
v2 ya uske baad **Compare with previous** se har badle hue section ka diff dikhta hai.

### Step 7: Review (Reviewer)
**Page:** Review (`/app/review/`), `reviewer` se login karke

Reviewer har AI finding aur report ke har section par faisla karta hai:
**accept**, **reject**, **edit**, ya **hallucination** mark karna. AI ka original text aur
reviewer ka badla hua text dono alag save hote hain.

### Step 8: Finalise aur judicial decision
Reviewer report **finalise** karta hai. Asli court ka faisla
(`judicial-decision`) report se **bilkul alag** save hota hai, aur sirf reviewer ya
admin hi use likh sakta hai. AI ka output aur insaan ka faisla kabhi mix nahi hote.

### Har step par: Audit log
**Page:** Audit (`/app/audit/`, admin)

Kisne, kab, kya banaya ya badla, sab likha jaata hai.

---

## 4. Aur kya hai

| Page | Kaam |
|---|---|
| Legal Sources (`/app/legal-search/`) | BNS / BNSS / BSA mein seedha search. English, Hinglish ("chori ki saza") aur Devanagari teeno chalte hain. ~0.2 s. Is page par re-ranker band hai, kyunki wo CPU par har search mein ~10 s jodta. Run Analysis mein re-ranker chalta hai (sirf English queries par). |
| Datasets (`/app/datasets/`) | NER, contradiction aur retrieval benchmark ke annotation records (neeche dekho) |
| Swagger API docs | `http://127.0.0.1:8000/api/docs/` |

### Datasets → Legal NER (entity annotation)

1. Upar dropdown se document chuno. Document ka text dikhega, entities rang se highlight.
2. **Suggest entities** dabao: rule-based tagger sections, dates, case numbers, exhibits,
   witness refs, courts/police stations, logon ke naam dhundhta hai. Har ek
   UNREVIEWED suggestion banta hai (dashed border).
3. Right side list mein har span ka sahi label chuno aur **Accept** dabao, ya galat ho to
   **Reject**. Tagger ka label alag save rehta hai, isliye upar dikhta hai ki kitne
   rakhe gaye, kitne badle, kitne reject hue (precision).
4. Tagger se kuch chhoot gaya (jaise `BAC/QA/2026/001` case number)? Text mein mouse se
   select karo, neeche label chuno, **Add selection** dabao.
5. Dobara Suggest dabane se duplicate nahi bante aur review kiye hue span nahi badalte.

Research account sirf dekh sakta hai.

### Datasets → Contradictions

Har judged pair ka AI label dikhta hai. Sahi label chuno aur Save / Reject dabao.
Upar summary: kitne review hue, kitni baar AI ka label sahi nikla.

---

## 5. Time ka hisaab (is laptop par)

| Kaam | Time |
|---|---|
| Server start ke baad models load | ~30 s (background mein) |
| Legal search (Legal Sources page) | ~0.2 s |
| Ek submission file karna (claim extraction) | 10–70 s (contradiction checks ke saath ~2 min) |
| Run Analysis (background) | 82–211 s |
| Report generate, HTML/PDF export | turant |
| OCR (scanned PDF) | pehli baar ~25 s, phir ~1–2 s per page |

**Setup:** LLM poora GPU use karta hai (5 GB). Retrieval models CPU par chalte hain
(`RETRIEVAL_DEVICE=cpu` in `.env`), kyunki 8 GB GPU mein dono ek saath nahi aate. Pehle
jab dono GPU par the, to ek case mein 15–25 minute lagte the.

---

## 6. Dhyan rakhne wali baatein

- **Ollama band hai** to claims aur analysis nahi banenge. `ollama list` chala ke check
  karo.
- **Submission file karne par page ruk sakta hai** (10–70 s). Run Analysis ab
  background mein hai, wahan page nahi rukta.
- **Saare 10 synthetic cases** (`SYN/2024/001`–`010`) ke claims, analysis aur report ab
  bane hue hain.
- **Purane test cases** `FIR/2024/DL/001-SYN` aur `FIR76` ke claims mock LLM se bane the
  ("Mock legal argument..."), unka analysis bekaar aayega. `SYN/2024/...` wale cases use
  karo.
- **Knowledge base:** 1,059 sections sab machine se nikale gaye hain, kisi insaan ne
  verify nahi kiye. 4 sections (BNS 255, BNSS 79, BSA 169, 170) ka text abhi bhi galat
  ho sakta hai. BNSS ke text mein annotated PDF ke editorial notes bhi hain.
- **Synthetic data:** saare demo cases nakli hain. Asli case ka data mat daalna.

---

## 7. Settings (`.env`)

| Setting | Abhi ki value | Matlab |
|---|---|---|
| `EMBEDDING_MODEL` | `BAAI/bge-m3` | Matlab-wala search model |
| `RERANKER_MODEL` | `BAAI/bge-reranker-v2-m3` | Re-ranker (khaali = band) |
| `RERANK_CANDIDATES` / `RERANK_BLEND` | `10` / `0.25` | Kitne results re-rank, aur re-ranker ka weight |
| `RETRIEVAL_DEVICE` | `cpu` | Retrieval models kahan chalein |
| `RETRIEVAL_WARMUP` | `True` | Server start par models pehle se load |
| `LLM_BACKEND` | `api` | `mock` = nakli LLM (tests ke liye) |
| `LLM_API_URL` | `http://localhost:11434/v1` | Ollama |
| `LLM_MODEL_NAME` | `bns-qwen25-7b` | `qwen2.5:7b-instruct`, 8,192 context |
| `LLM_JSON_MODE` | `True` | Model ko sirf valid JSON dene par majboor karna |

Cloud LLM (jaise OpenAI) lagana ho to `LLM_API_URL`, `LLM_API_KEY` aur `LLM_MODEL_NAME`
badal do. Tab data laptop se bahar jaayega.
