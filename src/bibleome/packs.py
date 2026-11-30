"""Translation Pack v1 protocol: pluggable USFM / OSIS / TSV / JSON importers for any language."""

from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from typing import Any

from .db import BibleomeDB

RTL_LANGS = {"ar", "he", "fa", "ur", "yi", "syr", "arc"}

# Canonical USFM 3-letter book codes -> book_no (1..66)
USFM_BOOK_MAP: dict[str, int] = {
    "GEN": 1, "EXO": 2, "LEV": 3, "NUM": 4, "DEU": 5, "JOS": 6, "JDG": 7, "RUT": 8,
    "1SA": 9, "2SA": 10, "1KI": 11, "2KI": 12, "1CH": 13, "2CH": 14, "EZR": 15, "NEH": 16,
    "EST": 17, "JOB": 18, "PSA": 19, "PRO": 20, "ECC": 21, "SNG": 22, "ISA": 23, "JER": 24,
    "LAM": 25, "EZK": 26, "DAN": 27, "HOS": 28, "JOL": 29, "AMO": 30, "OBA": 31, "JON": 32,
    "MIC": 33, "NAM": 34, "HAB": 35, "ZEP": 36, "HAG": 37, "ZEC": 38, "MAL": 39,
    "MAT": 40, "MRK": 41, "LUK": 42, "JHN": 43, "ACT": 44, "ROM": 45, "1CO": 46, "2CO": 47,
    "GAL": 48, "EPH": 49, "PHP": 50, "COL": 51, "1TH": 52, "2TH": 53, "1TI": 54, "2TI": 55,
    "TIT": 56, "PHM": 57, "HEB": 58, "JAS": 59, "1PE": 60, "2PE": 61, "1JN": 62, "2JN": 63,
    "3JN": 64, "JUD": 65, "REV": 66,
}

# OSIS book IDs -> book_no (1..66)
OSIS_BOOK_MAP: dict[str, int] = {
    "Gen": 1, "Exod": 2, "Lev": 3, "Num": 4, "Deut": 5, "Josh": 6, "Judg": 7, "Ruth": 8,
    "1Sam": 9, "2Sam": 10, "1Kgs": 11, "2Kgs": 12, "1Chr": 13, "2Chr": 14, "Ezra": 15, "Neh": 16,
    "Esth": 17, "Job": 18, "Ps": 19, "Prov": 20, "Eccl": 21, "Song": 22, "Isa": 23, "Jer": 24,
    "Lam": 25, "Ezek": 26, "Dan": 27, "Hos": 28, "Joel": 29, "Amos": 30, "Obad": 31, "Jonah": 32,
    "Mic": 33, "Nah": 34, "Hab": 35, "Zeph": 36, "Hag": 37, "Zech": 38, "Mal": 39,
    "Matt": 40, "Mark": 41, "Luke": 42, "John": 43, "Acts": 44, "Rom": 45, "1Cor": 46, "2Cor": 47,
    "Gal": 48, "Eph": 49, "Phil": 50, "Col": 51, "1Thess": 52, "2Thess": 53, "1Tim": 54, "2Tim": 55,
    "Titus": 56, "Phlm": 57, "Heb": 58, "Jas": 59, "1Pet": 60, "2Pet": 61, "1John": 62, "2John": 63,
    "3John": 64, "Jude": 65, "Rev": 66,
}


def resolve_book_no(token: str | int) -> int | None:
    if isinstance(token, int):
        return token if 1 <= token <= 66 else None
    s = str(token).strip()
    if s.isdigit():
        n = int(s)
        return n if 1 <= n <= 66 else None
    up = s.upper()
    if up in USFM_BOOK_MAP:
        return USFM_BOOK_MAP[up]
    for k, v in OSIS_BOOK_MAP.items():
        if k.lower() == s.lower():
            return v
    return None


def infer_direction(lang: str, explicit: str | None = None) -> str:
    if explicit in ("ltr", "rtl"):
        return explicit
    base = (lang or "en").split("-")[0].lower()
    return "rtl" if base in RTL_LANGS else "ltr"


def _clean_usfm_text(raw: str) -> str:
    # Strip footnotes/xrefs \f ... \f*, \x ... \x*
    t = re.sub(r"\\f\b.*?\\f\*", "", raw)
    t = re.sub(r"\\x\b.*?\\x\*", "", t)
    # Unwrap \w word|strong="..."\w* -> word
    t = re.sub(r"\\w\s+([^|\\]+)\|[^\\]*\\w\*", r"\1", t)
    # Strip remaining USFM tags
    t = re.sub(r"\\[a-zA-Z0-9+_-]+\*?", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def parse_usfm_file(path: str) -> list[tuple[int, int, int, str]]:
    """Parse a single .usfm/.sfm file into (book_no, chapter, verse, text) tuples."""
    rows: list[tuple[int, int, int, str]] = []
    book_no: int | None = None
    chapter = 0
    cur_v = 0
    buf: list[str] = []

    def flush() -> None:
        nonlocal cur_v, buf
        if book_no and chapter and cur_v and buf:
            txt = _clean_usfm_text(" ".join(buf))
            if txt:
                rows.append((book_no, chapter, cur_v, txt))
        cur_v = 0
        buf = []

    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            if s.startswith("\\id "):
                flush()
                parts = s.split()
                if len(parts) >= 2:
                    book_no = resolve_book_no(parts[1])
            elif s.startswith("\\c "):
                flush()
                m = re.match(r"\\c\s+(\d+)", s)
                if m:
                    chapter = int(m.group(1))
            elif s.startswith("\\v "):
                flush()
                m = re.match(r"\\v\s+(\d+)(?:-\d+)?\s*(.*)", s)
                if m:
                    cur_v = int(m.group(1))
                    if m.group(2):
                        buf.append(m.group(2))
            elif cur_v and not re.match(r"\\(h|toc\d|mt\d?|s\d?|r|rem|cl)\b", s):
                buf.append(s)
    flush()
    return rows


def parse_osis_file(path: str) -> list[tuple[int, int, int, str]]:
    """Parse an OSIS XML file (supporting both container and milestoned <verse osisID=...>)."""
    tree = ET.parse(path)
    root = tree.getroot()
    rows: list[tuple[int, int, int, str]] = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag != "verse":
            continue
        osis_id = elem.attrib.get("osisID") or elem.attrib.get("sID")
        if not osis_id:
            continue
        first = osis_id.split()[0]
        parts = first.split(".")
        if len(parts) < 3:
            continue
        b = resolve_book_no(parts[0])
        if not b:
            continue
        try:
            c, v = int(parts[1]), int(parts[2])
        except ValueError:
            continue
        txt = "".join(elem.itertext()).strip()
        txt = re.sub(r"\s+", " ", txt)
        if txt:
            rows.append((b, c, v, txt))
    return rows


def parse_tsv_file(path: str) -> list[tuple[int, int, int, str]]:
    """Parse TSV: book<TAB>chapter<TAB>verse<TAB>text (header row optional)."""
    rows: list[tuple[int, int, int, str]] = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            s = line.rstrip("\r\n")
            if not s or s.startswith("#"):
                continue
            parts = s.split("\t")
            if len(parts) < 4:
                continue
            b = resolve_book_no(parts[0])
            if not b:
                continue
            try:
                c, v = int(parts[1]), int(parts[2])
            except ValueError:
                continue
            txt = parts[3].strip()
            if txt:
                rows.append((b, c, v, txt))
    return rows


def parse_json_file(path: str) -> list[tuple[int, int, int, str]]:
    """Parse JSON list of {book_no|book, chapter, verse, text} objects."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("verses", data) if isinstance(data, dict) else data
    rows: list[tuple[int, int, int, str]] = []
    for it in items:
        b = resolve_book_no(it.get("book_no") or it.get("book") or "")
        if not b:
            continue
        c = int(it["chapter"])
        v = int(it["verse"])
        txt = str(it.get("text", "")).strip()
        if txt:
            rows.append((b, c, v, txt))
    return rows


def import_translation_pack(db: BibleomeDB, pack_dir: str) -> dict[str, Any]:
    """Import a Translation Pack directory containing manifest.json + USFM/OSIS/TSV/JSON files."""
    manifest_path = os.path.join(pack_dir, "manifest.json")
    if not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"manifest.json not found in {pack_dir}")

    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    code = str(manifest["code"]).strip().lower()
    name = str(manifest["name"]).strip()
    lang = str(manifest["lang"]).strip()
    fmt = str(manifest.get("format", "tsv")).strip().lower()
    direction = infer_direction(lang, manifest.get("direction"))
    license_str = str(manifest.get("license", "User-provided")).strip()
    source = str(manifest.get("source", "")).strip()
    is_original = 1 if manifest.get("is_original") else 0

    # Register translation metadata
    sql_tr = db.upsert_sql(
        "translations",
        ["code", "name", "lang", "direction", "license", "source", "is_original", "metadata_json"],
        ["code"],
    )
    db.execute(
        sql_tr,
        (code, name, lang, direction, license_str, source, is_original, json.dumps(manifest, ensure_ascii=False)),
    )

    # Optional localized book names
    book_names_loaded = 0
    bnames = manifest.get("book_names") or {}
    if isinstance(bnames, str):
        bp = os.path.join(pack_dir, bnames)
        if os.path.isfile(bp):
            with open(bp, encoding="utf-8") as f:
                bnames = json.load(f)
    if isinstance(bnames, dict) and bnames:
        bn_rows = []
        for bk, bval in bnames.items():
            bno = resolve_book_no(bk)
            if not bno:
                continue
            if isinstance(bval, dict):
                bn_rows.append((bno, lang, str(bval["name"]), str(bval.get("short", ""))))
            else:
                bn_rows.append((bno, lang, str(bval), ""))
        if bn_rows:
            db.executemany(
                db.upsert_sql("book_names", ["book_no", "lang", "name", "short_name"], ["book_no", "lang"]),
                bn_rows,
            )
            book_names_loaded = len(bn_rows)

    # Collect verse files
    files = manifest.get("files") or []
    if isinstance(files, str):
        files = [files]
    if not files:
        for fn in sorted(os.listdir(pack_dir)):
            low = fn.lower()
            if fmt == "usfm" and (low.endswith(".usfm") or low.endswith(".sfm")):
                files.append(fn)
            elif fmt == "osis" and (low.endswith(".xml") or low.endswith(".osis")):
                files.append(fn)
            elif fmt == "tsv" and (low.endswith(".tsv") or low.endswith(".txt")):
                files.append(fn)
            elif fmt == "json" and low.endswith(".json") and low != "manifest.json":
                files.append(fn)

    all_verses: list[tuple[str, int, int, int, str]] = []
    for rel in files:
        fp = os.path.join(pack_dir, rel)
        if fmt == "usfm":
            parsed = parse_usfm_file(fp)
        elif fmt == "osis":
            parsed = parse_osis_file(fp)
        elif fmt == "tsv":
            parsed = parse_tsv_file(fp)
        elif fmt == "json":
            parsed = parse_json_file(fp)
        else:
            raise ValueError(f"Unsupported Translation Pack format: {fmt}")
        for b, c, v, txt in parsed:
            all_verses.append((code, b, c, v, txt))

    if all_verses:
        db.executemany(
            db.upsert_sql("verses", ["translation", "book_no", "chapter", "verse", "text"], ["translation", "book_no", "chapter", "verse"]),
            all_verses,
        )

    # Optional term glosses (language-neutral replacement for zh_gloss)
    gloss_count = 0
    gloss_file = manifest.get("glosses")
    if gloss_file:
        gp = os.path.join(pack_dir, gloss_file)
        if os.path.isfile(gp):
            with open(gp, encoding="utf-8") as f:
                gdata = json.load(f)
            grows = [
                (g["strong_no"], lang, int(g.get("book_no", 0)), g["gloss"], int(g.get("freq", 1)), int(g.get("rank", 1)))
                for g in gdata
            ]
            db.executemany(
                db.upsert_sql("term_glosses", ["strong_no", "lang", "book_no", "gloss", "freq", "rank_no"], ["strong_no", "lang", "book_no", "gloss"]),
                grows,
            )
            gloss_count = len(grows)

    return {
        "code": code,
        "name": name,
        "lang": lang,
        "direction": direction,
        "format": fmt,
        "verses_imported": len(all_verses),
        "book_names_imported": book_names_loaded,
        "glosses_imported": gloss_count,
    }
