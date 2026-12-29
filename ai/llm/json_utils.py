"""
ai.llm.json_utils
──────────────────
Lenient JSON parsing for LLM output.

A model that hits its token limit stops mid-object, and the whole response
then fails to parse, so every item in it is lost. parse_json_lenient()
recovers the longest valid prefix: it cuts the text after the last complete
value and closes the brackets that are still open. The result is marked as
truncated so callers can log or flag it.
"""

import json
from typing import Any, Dict, Optional, Tuple

TRUNCATED_KEY = "_truncated"


def _strip_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = text[3:]
        if text.lower().startswith("json"):
            text = text[4:]
        end = text.rfind("```")
        if end != -1:
            text = text[:end]
    return text.strip()


def _close_prefix(text: str) -> Optional[str]:
    """
    Return text cut after the last complete value inside the outermost
    object, with the open brackets closed, or None if there is none.
    """
    # Everything before a comma, or up to a closing bracket, is a sequence of
    # complete values. Remember the last such point and the brackets open there.
    stack = []
    in_string = escape = False
    last_cut = None          # (end index, exclusive; open brackets at that point)
    for i, ch in enumerate(text):
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if not stack:
                break
            stack.pop()
            if not stack:
                return text[: i + 1]  # the whole object is complete
            last_cut = (i + 1, list(stack))
        elif ch == "," and stack:
            last_cut = (i, list(stack))
    if last_cut is None:
        return None
    end, open_brackets = last_cut
    closing = "".join("}" if b == "{" else "]" for b in reversed(open_brackets))
    return text[:end].rstrip() + closing


def parse_json_lenient(raw: str) -> Tuple[Dict[str, Any], bool]:
    """
    Parse a JSON object from model output.

    Returns (data, truncated). data is {} if nothing could be recovered.
    truncated is True when the object had to be cut and closed.
    """
    if not raw or not raw.strip():
        return {}, False
    text = _strip_fences(raw)
    start = text.find("{")
    if start == -1:
        return {}, False
    text = text[start:]
    try:
        data = json.loads(text)
        return (data if isinstance(data, dict) else {}), False
    except json.JSONDecodeError:
        pass
    # Text after the closing brace (prose, a second object) or a cut-off object
    end = text.rfind("}")
    if end != -1:
        try:
            data = json.loads(text[: end + 1])
            if isinstance(data, dict):
                return data, False
        except json.JSONDecodeError:
            pass
    fixed = _close_prefix(text)
    if fixed:
        try:
            data = json.loads(fixed)
            if isinstance(data, dict):
                return data, True
        except json.JSONDecodeError:
            pass
    return {}, False
