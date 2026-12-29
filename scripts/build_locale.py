"""Build locale/hi/LC_MESSAGES/{django,djangojs}.po from the translation tables
and compile them to .mo with GNU msgfmt.
Usage: python scripts/build_locale.py"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from hi_translations_ui import TR          # noqa: E402
from hi_translations_js import JS, PY      # noqa: E402
from hi_translations_insights import UI_NEW, JS_NEW   # noqa: E402
TR = {**TR, **UI_NEW}
JS = {**JS, **JS_NEW}

OUT = ROOT / "locale" / "hi" / "LC_MESSAGES"
HEADER = '''# Hindi translation for BNS-JDSS ({domain}).
msgid ""
msgstr ""
"Project-Id-Version: BNS-JDSS\\n"
"Language: hi\\n"
"MIME-Version: 1.0\\n"
"Content-Type: text/plain; charset=UTF-8\\n"
"Content-Transfer-Encoding: 8bit\\n"
"Plural-Forms: nplurals=2; plural=(n > 1);\\n"

'''


def esc(s):
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def write_po(path, domain, pairs):
    lines = [HEADER.format(domain=domain)]
    for k, v in pairs:
        lines.append(f'msgid "{esc(k)}"\nmsgstr "{esc(v)}"\n')
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def compile_po(po):
    mo = po.with_suffix(".mo")
    exe = shutil.which("msgfmt") or r"C:\MinGW\bin\msgfmt.exe"
    subprocess.run([exe, "-o", str(mo), str(po)], check=True)
    return mo


def main():
    strings = json.load(open(ROOT / "data" / "i18n_strings.json", encoding="utf-8"))
    html = list(dict.fromkeys(strings["html"] + strings.get("extra_html", []) + list(UI_NEW)))
    pairs, missing = [], []
    seen = set()
    for k in html:
        v = TR.get(k) or JS.get(k)
        if v:
            pairs.append((k, v))
            seen.add(k)
        else:
            missing.append(k)
    for k, v in PY.items():
        if k not in seen:
            pairs.append((k, v))
    # djangojs: strings built in the browser, plus short template strings that
    # also appear in dynamic content (status labels, buttons)
    jspairs = dict(JS)
    for k, v in TR.items():
        if len(k) <= 120 and k not in jspairs:
            jspairs[k] = v
    for k in strings["js"]:
        if k not in jspairs:
            missing.append("js:" + k)
    OUT.mkdir(parents=True, exist_ok=True)
    write_po(OUT / "django.po", "django", pairs)
    write_po(OUT / "djangojs.po", "djangojs", sorted(jspairs.items()))
    for d in ("django", "djangojs"):
        compile_po(OUT / f"{d}.po")
    print(f"django.po {len(pairs)} entries, djangojs.po {len(jspairs)} entries")
    print("untranslated:", len(missing))
    for m in missing:
        print("  ", m[:110])


if __name__ == "__main__":
    main()
