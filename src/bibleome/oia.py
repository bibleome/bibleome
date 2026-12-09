"""Public vendor-neutral OIA JSON Schema v1 validator."""

from __future__ import annotations

import json
import os
import re
from typing import Any

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schemas", "oia-v1.schema.json")

# Stray foreign-script guard (catches LLM multilingual token leaks such as Devanagari/Thai/Hangul/Kana inside zh/en OIA)
_STRAY_SCRIPT_ZH_RE = re.compile(
    r"[\u3040-\u30ff\uac00-\ud7af\u0900-\u097f\u0980-\u09ff\u0c00-\u0c7f\u0400-\u04ff\u0e00-\u0e7f]+"
)
_STRAY_SCRIPT_EN_RE = re.compile(
    r"[\u0900-\u097f\u0980-\u09ff\u0c00-\u0c7f\u0400-\u04ff\u0e00-\u0e7f]+"
)


def load_oia_schema() -> dict[str, Any]:
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def _check_bcv(obj: Any, path: str, errors: list[str]) -> None:
    if not isinstance(obj, dict):
        errors.append(f"{path}: citation must be an object {{b, c, v}}")
        return
    for key, lo, hi in (("b", 1, 66), ("c", 1, 150), ("v", 1, 176)):
        val = obj.get(key)
        if not isinstance(val, int) or isinstance(val, bool) or not (lo <= val <= hi):
            errors.append(f"{path}.{key}: must be int in [{lo}, {hi}], got {val!r}")


def validate_oia_payload(data: Any, lang: str | None = None) -> tuple[bool, list[str]]:
    """Validate an OIA JSON object against Bibleome OIA Schema v1 (zero mandatory external deps)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return False, ["root must be a JSON object"]

    required_top = ["meta", "observations", "theses", "tensions", "glossary", "segments", "applications"]
    for k in required_top:
        if k not in data:
            errors.append(f"missing required top-level key: '{k}'")

    meta = data.get("meta")
    if isinstance(meta, dict):
        if not isinstance(meta.get("title"), str) or not meta["title"].strip():
            errors.append("meta.title must be a non-empty string")
        if not isinstance(meta.get("principle"), str) or not meta["principle"].strip():
            errors.append("meta.principle must be a non-empty string")
    elif meta is not None:
        errors.append("meta must be an object")

    for field, req_text in (
        ("observations", "point"),
        ("theses", "claim"),
        ("applications", "question"),
    ):
        arr = data.get(field)
        if arr is not None:
            if not isinstance(arr, list):
                errors.append(f"{field} must be a list")
            else:
                for i, item in enumerate(arr):
                    if not isinstance(item, dict):
                        errors.append(f"{field}[{i}] must be an object")
                        continue
                    if not isinstance(item.get(req_text), str) or not item[req_text].strip():
                        errors.append(f"{field}[{i}].{req_text} must be a non-empty string")
                    sup = item.get("support")
                    if not isinstance(sup, list) or len(sup) == 0:
                        errors.append(f"{field}[{i}].support must be a non-empty citation list")
                    else:
                        for j, c in enumerate(sup):
                            _check_bcv(c, f"{field}[{i}].support[{j}]", errors)

    tensions = data.get("tensions")
    if tensions is not None:
        if not isinstance(tensions, list):
            errors.append("tensions must be a list")
        else:
            for i, t in enumerate(tensions):
                if not isinstance(t, dict) or not isinstance(t.get("issue"), str):
                    errors.append(f"tensions[{i}].issue must be a string")
                    continue
                pos = t.get("positions")
                if not isinstance(pos, list) or len(pos) < 2:
                    errors.append(f"tensions[{i}].positions must list at least 2 competing readings")
                else:
                    for j, p in enumerate(pos):
                        if not isinstance(p, dict) or not isinstance(p.get("reading"), str):
                            errors.append(f"tensions[{i}].positions[{j}].reading must be a string")
                            continue
                        for k_idx, c in enumerate(p.get("support") or []):
                            _check_bcv(c, f"tensions[{i}].positions[{j}].support[{k_idx}]", errors)

    glossary = data.get("glossary")
    if glossary is not None:
        if not isinstance(glossary, list):
            errors.append("glossary must be a list")
        else:
            for i, g in enumerate(glossary):
                if not isinstance(g, dict):
                    errors.append(f"glossary[{i}] must be an object")
                    continue
                if not isinstance(g.get("strong"), str) or not g["strong"].strip():
                    errors.append(f"glossary[{i}].strong must be a non-empty Strong's code")
                if not isinstance(g.get("orig"), str) or not g["orig"].strip():
                    errors.append(f"glossary[{i}].orig must be a non-empty original-language term")
                if not (isinstance(g.get("gloss"), str) or isinstance(g.get("zh"), str)):
                    errors.append(f"glossary[{i}] must include 'gloss' (or legacy 'zh') string")

    segments = data.get("segments")
    if segments is not None:
        if not isinstance(segments, list):
            errors.append("segments must be a list")
        else:
            for i, s in enumerate(segments):
                if not isinstance(s, dict):
                    errors.append(f"segments[{i}] must be an object")
                    continue
                for k in ("v_start", "v_end"):
                    if not isinstance(s.get(k), int):
                        errors.append(f"segments[{i}].{k} must be an integer")

    if "insight" in data and data["insight"] is not None:
        ins = data["insight"]
        if not isinstance(ins, dict):
            errors.append("insight must be an object")
        else:
            if not isinstance(ins.get("body"), str) or not ins["body"].strip():
                errors.append("insight.body must be a non-empty string")
            sup = ins.get("support")
            if sup is not None:
                if not isinstance(sup, list):
                    errors.append("insight.support must be a list")
                else:
                    for j, c in enumerate(sup):
                        _check_bcv(c, f"insight.support[{j}]", errors)

    if "hashtags" in data and data["hashtags"] is not None:
        hts = data["hashtags"]
        if not isinstance(hts, list):
            errors.append("hashtags must be a list")
        else:
            for i, ht in enumerate(hts):
                if not isinstance(ht, dict):
                    errors.append(f"hashtags[{i}] must be an object")
                    continue
                if not isinstance(ht.get("slug"), str) or not ht["slug"].strip():
                    errors.append(f"hashtags[{i}].slug must be a non-empty string")
                if "label" in ht and ht["label"] is not None and not isinstance(ht["label"], str):
                    errors.append(f"hashtags[{i}].label must be a string")

    if "layer_notes" in data and data["layer_notes"] is not None:
        ln = data["layer_notes"]
        if not isinstance(ln, dict):
            errors.append("layer_notes must be an object")
        else:
            for k in ("cues", "seven", "repeats"):
                if k in ln and ln[k] is not None and not isinstance(ln[k], str):
                    errors.append(f"layer_notes.{k} must be a string")

    if "allusion_notes" in data and data["allusion_notes"] is not None:
        if not isinstance(data["allusion_notes"], list):
            errors.append("allusion_notes must be a list")
        else:
            for i, an in enumerate(data["allusion_notes"]):
                if not isinstance(an, dict):
                    errors.append(f"allusion_notes[{i}] must be an object")
                    continue
                if "ref" in an:
                    _check_bcv(an["ref"], f"allusion_notes[{i}].ref", errors)

    if lang:
        low = lang.strip().lower()
        pat = _STRAY_SCRIPT_ZH_RE if low.startswith("zh") else (_STRAY_SCRIPT_EN_RE if low.startswith("en") else None)
        if pat is not None:
            raw = json.dumps(data, ensure_ascii=False)
            hits = list(dict.fromkeys(pat.findall(raw)))
            if hits:
                errors.append(f"unexpected foreign-script tokens for lang '{lang}': {', '.join(hits[:5])}")

    return len(errors) == 0, errors
