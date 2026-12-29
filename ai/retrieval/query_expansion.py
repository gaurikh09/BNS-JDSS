"""
ai.retrieval.query_expansion
─────────────────────────────
Expand Hindi and romanised-Hindi ("Hinglish") legal queries with the English
terms used in the Acts.

The statutes are indexed in English. A query such as "chori ki saza" shares no
words with the text, and a dense model handles romanised Hindi poorly. This
module appends English equivalents of known Hindi legal words, so the query
becomes e.g. "chori ki saza theft stolen property punishment".

Rules
-----
* The original query is always kept; English terms are only appended.
* A query with no known Hindi word is returned unchanged, so English queries
  are not affected.
* The glossary is fixed and reviewable. No model or LLM is involved.
"""

import re
from typing import Dict, List, Tuple

# ── Glossary ──────────────────────────────────────────────────────────
# Each entry: (spellings, English terms). A spelling matches a whole word,
# except those ending in "*", which match any word starting with that stem.
# Spellings are lower case. Devanagari spellings are listed too.

_ENTRIES: List[Tuple[List[str], List[str]]] = [
    # Offences against property
    (["chori*", "chor", "chhori karna", "चोरी*", "चोर"], ["theft", "stolen property"]),
    (["jeb katri", "jebkatri", "जेबकतरी"], ["theft"]),
    (["chheen*", "chhin*", "छीन*"], ["snatching"]),
    (["loot*", "lut*", "लूट*"], ["robbery"]),
    (["dakait*", "dakaiti", "डकैत*", "डकैती"], ["dacoity"]),
    (["jabran vasooli", "rangdari", "रंगदारी"], ["extortion"]),
    (["dhokha*", "dhokhadhadi", "thagi", "thag*", "धोखा*", "धोखाधड़ी", "ठगी"], ["cheating"]),
    (["khayanat", "amanat mein khayanat", "खयानत", "विश्वासघात"], ["criminal breach of trust"]),
    (["hadap*", "हड़प*"], ["dishonest misappropriation of property"]),
    (["jaali", "jali", "jaalsaazi", "jalsazi", "jaalsaaz", "जाली", "जालसाजी"],
     ["forgery", "forged document"]),
    (["tod phod", "todphod", "tod-phod", "तोड़फोड़"], ["mischief", "damage to property"]),
    (["ghar mein ghus*", "ghar me ghus*", "gharmein ghus*", "ghus aana", "ghusna"],
     ["house trespass", "criminal trespass"]),
    # Offences against the person
    (["hatya*", "khoon", "qatl", "katl", "हत्या*", "खून"], ["murder", "culpable homicide"]),
    (["jaan se mar*", "jaan se maar*", "जान से मार*"], ["murder", "death"]),
    (["balatkar*", "बलात्कार*"], ["rape", "sexual intercourse"]),
    (["apharan*", "agwa", "अपहरण*", "अगवा"], ["kidnapping", "abduction"]),
    (["marpit", "maarpeet", "maar peet", "मारपीट"], ["hurt", "assault"]),
    (["ghayal", "zakhmi", "chot", "घायल", "चोट"], ["hurt", "grievous hurt"]),
    (["dhamki", "dhamkana", "dhamkaana", "धमकी"], ["criminal intimidation", "threat"]),
    (["manhani", "badnami", "मानहानि", "बदनामी"], ["defamation"]),
    (["aatmahatya", "khudkushi", "आत्महत्या", "खुदकुशी"], ["suicide", "abetment of suicide"]),
    (["chhedchhad", "chhed chhad", "utpeedan", "छेड़छाड़", "उत्पीड़न"],
     ["sexual harassment", "outraging modesty"]),
    (["peecha*", "pichha*", "पीछा*"], ["stalking"]),
    (["dahej*", "dahez*", "दहेज*"], ["dowry", "dowry death"]),
    (["krurata", "kruurta", "क्रूरता"], ["cruelty"]),
    (["doosri shaadi", "dusri shaadi", "doosri shadi", "dusri shadi", "दूसरी शादी"],
     ["bigamy", "marrying again during lifetime of husband or wife"]),
    (["taskari", "तस्करी"], ["trafficking of person"]),
    (["dange", "danga", "दंगा", "दंगे"], ["rioting"]),
    (["aatank*", "आतंक*"], ["terrorist act"]),
    (["milawat", "mileawat", "मिलावट"], ["adulteration of food or drink"]),
    # Public order, procedure, evidence
    (["jhooth*", "jhuth*", "jhoot*", "झूठ*", "झूठी"], ["false statement", "false evidence"]),
    (["gawah*", "gavah*", "गवाह*"], ["witness", "false evidence"]),
    (["saboot", "sabut", "saboot", "सबूत"], ["evidence", "proof"]),
    (["iqbal*", "ikbal*", "iqbaal*", "इकबाल*"], ["confession"]),
    (["jamanat*", "zamanat*", "जमानत*", "ज़मानत*"], ["bail"]),
    (["agrim jamanat", "अग्रिम जमानत"], ["anticipatory bail", "apprehending arrest"]),
    (["giraftar*", "girftar*", "गिरफ्तार*", "गिरफ़्तार*"], ["arrest", "arrest without warrant"]),
    (["pulis", "पुलिस"], ["police"]),
    (["praathmiki", "प्राथमिकी"], ["FIR", "information in cognizable cases"]),
    (["warrant", "वारंट"], ["warrant"]),
    # Common function words that carry the legal intent of a query
    (["saza*", "sazaa*", "sajaa*", "sajaa", "सज़ा*", "सजा*", "दंड"], ["punishment"]),
    (["jurm", "apradh", "अपराध", "जुर्म"], ["offence"]),
    (["lok sevak", "sarkari karmchari", "लोक सेवक", "सरकारी कर्मचारी"], ["public servant"]),
]

_WORD = r"[A-Za-z\u0900-\u097F]"


def _compile() -> List[Tuple[re.Pattern, List[str]]]:
    compiled = []
    for spellings, english in _ENTRIES:
        alts = []
        for s in spellings:
            stem = s.endswith("*")
            core = re.escape(s.rstrip("*"))
            alts.append(core + (rf"{_WORD}*" if stem else ""))
        pattern = re.compile(
            rf"(?<!{_WORD})(?:{'|'.join(alts)})(?!{_WORD})", re.IGNORECASE
        )
        compiled.append((pattern, english))
    return compiled


_COMPILED = _compile()


_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def has_devanagari(query: str) -> bool:
    """True if the query contains any Devanagari character."""
    return bool(_DEVANAGARI.search(query))


def expansion_terms(query: str) -> List[str]:
    """English terms for the Hindi words found in the query, without repeats."""
    terms: List[str] = []
    for pattern, english in _COMPILED:
        if pattern.search(query):
            for t in english:
                if t.lower() not in (x.lower() for x in terms):
                    terms.append(t)
    return terms


def expand_query(query: str) -> str:
    """
    Return the query with English equivalents of Hindi legal words appended.
    A query with no known Hindi word is returned unchanged.
    """
    terms = expansion_terms(query)
    if not terms:
        return query
    return f"{query} {' '.join(terms)}"
