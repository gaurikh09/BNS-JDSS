# -*- coding: utf-8 -*-
"""Hindi strings for the Similar Case Finder and the Evidence Timeline / Contradiction
graph (templates case_detail.html and case_timeline.html). Merged into the
catalogs by scripts/build_locale.py. Legal terms follow the existing tables:
अभियोजन, बचाव पक्ष, साक्ष्य, गवाह, धारा, दावा, विरोधाभास."""

# msgids used in templates ({% trans %}); also copied into djangojs when <= 120 chars
UI_NEW = {
    "Similar cases": "समान मामले",
    "Cases with similar facts, ranked by embedding similarity (the same bge-m3 model as section search). Only cases you are allowed to view are listed.":
        "समान तथ्यों वाले मामले, एम्बेडिंग समानता के क्रम में (धारा खोज वाला ही bge-m3 मॉडल)। केवल वही मामले दिखाए जाते हैं जिन्हें देखने की आपको अनुमति है।",
    "Evidence timeline and contradiction graph": "साक्ष्य समय-रेखा और विरोधाभास ग्राफ़",
    "Evidence Timeline — BNS-JDSS": "साक्ष्य समय-रेखा — BNS-JDSS",
    "Back to case": "मामले पर वापस जाएँ",
    "Contradiction links are AI-flagged and need human review. They are not findings of fact.":
        "विरोधाभास की कड़ियाँ AI द्वारा चिह्नित हैं और इनकी मानवीय समीक्षा आवश्यक है। ये तथ्य के निष्कर्ष नहीं हैं।",
    "No contradictions have been flagged between the claims in this case.":
        "इस मामले के दावों के बीच कोई विरोधाभास चिह्नित नहीं किया गया है।",
    "Court / neutral": "न्यायालय / तटस्थ",
    "Direct contradiction": "प्रत्यक्ष विरोधाभास",
    "Possible inconsistency": "संभावित असंगति",
    "Evidence relied on": "आधार बनाया गया साक्ष्य",
    "Contradiction graph": "विरोधाभास ग्राफ़",
    "No dated items to show.": "दिखाने के लिए कोई दिनांकित प्रविष्टि नहीं है।",
    "Claims have no date of their own, so each is placed at the date of the submission it came from. Click an item or a link for details.":
        "दावों की अपनी कोई तिथि नहीं होती, इसलिए प्रत्येक दावा उस प्रस्तुति की तिथि पर रखा गया है जिससे वह आया है। विवरण के लिए किसी प्रविष्टि या कड़ी पर क्लिक करें।",
    "Show claims without links": "बिना कड़ी वाले दावे भी दिखाएँ",
    "Fit to screen": "स्क्रीन में समाएँ",
    "Each node is a claim, coloured by party. Red lines join claims flagged as contradicting, dashed lines are possible inconsistencies, and green lines connect a claim to evidence it relies on.":
        "प्रत्येक बिंदु एक दावा है, जो पक्ष के अनुसार रंगा गया है। लाल रेखाएँ विरोधाभासी चिह्नित दावों को जोड़ती हैं, टूटी रेखाएँ संभावित असंगतियाँ हैं, और हरी रेखाएँ किसी दावे को उस साक्ष्य से जोड़ती हैं जिस पर वह आधारित है।",
    "Click an item, a node or a link to see its details.":
        "विवरण देखने के लिए किसी प्रविष्टि, बिंदु या कड़ी पर क्लिक करें।",
}

# msgids used only by JavaScript (djangojs)
JS_NEW = {
    "Minimum similarity %s": "न्यूनतम समानता %s",
    "No sufficiently similar case": "पर्याप्त रूप से समान कोई मामला नहीं",
    "Similar facts were analysed in case %s with sections %s":
        "समान तथ्यों का विश्लेषण मामले %s में धाराओं %s के साथ किया गया था",
    "Similar facts appear in case %s; no sections are cited there yet.":
        "समान तथ्य मामले %s में हैं; वहाँ अभी कोई धारा उद्धृत नहीं है।",
    "Similarity": "समानता",
    "Cosine similarity of the case embeddings": "मामलों की एम्बेडिंग की कोसाइन समानता",
    "Also cited in this case": "इस मामले में भी उद्धृत",
    "Highlighted sections are also cited in this case.": "हाइलाइट की गई धाराएँ इस मामले में भी उद्धृत हैं।",
    "Could not load similar cases.": "समान मामले लोड नहीं हो सके।",
    "Case registration": "मामले का पंजीकरण",
    "Procedural event": "प्रक्रियात्मक घटना",
    "Document upload": "दस्तावेज़ अपलोड",
    "Evidence item": "साक्ष्य मद",
    "Witness statement": "गवाह का बयान",
    "Submission": "प्रस्तुति",
    "Date recorded in the system": "प्रणाली में दर्ज होने की तिथि",
    "Incident date": "घटना की तिथि",
    "Event date": "कार्यवाही की तिथि",
    "Upload date": "अपलोड की तिथि",
    "Collection date": "संग्रह की तिथि",
    "Statement date": "बयान की तिथि",
    "Filing date": "दाखिल करने की तिथि",
    "Filing date of its submission": "इसकी प्रस्तुति के दाखिल होने की तिथि",
    "Upload date of its submission": "इसकी प्रस्तुति के अपलोड की तिथि",
    "Flagged against": "जिनके विरुद्ध चिह्नित",
    "AI explanation (not a finding of fact)": "AI की व्याख्या (तथ्य का निष्कर्ष नहीं)",
    "No claims to show.": "दिखाने के लिए कोई दावा नहीं है।",
    "%s items": "%s प्रविष्टियाँ",
    "%s claims": "%s दावे",
    "%s direct contradictions": "%s प्रत्यक्ष विरोधाभास",
    "%s possible inconsistencies": "%s संभावित असंगतियाँ",
}
