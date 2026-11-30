"""Pericope / passage group endpoints (mechanical Observation layers, language-neutral)."""

from __future__ import annotations

import json
from collections import Counter
from fastapi import APIRouter, HTTPException, Query, Request

from .scripture import _pick_translation
from .system import localized_book_map

router = APIRouter(prefix="/api", tags=["passages"])


def _resolve_title(title_json: str, lang: str, fallback: str) -> str:
    try:
        obj = json.loads(title_json or "{}")
    except Exception:
        return fallback
    if not isinstance(obj, dict):
        return fallback
    if lang in obj and obj[lang]:
        return str(obj[lang])
    base = (lang or "en").split("-")[0].lower()
    for k, v in obj.items():
        if k.split("-")[0].lower() == base and v:
            return str(v)
    return str(obj.get("en") or next(iter(obj.values()), fallback))


@router.get("/group/{passage_id}")
def get_passage_group(
    passage_id: int,
    request: Request,
    translation: str | None = Query(None),
    lang: str | None = Query(None),
    include_oia: bool = Query(True),
):
    db = request.app.state.db
    p = db.query_one("SELECT * FROM passages WHERE passage_id=?", (passage_id,))
    if not p:
        raise HTTPException(status_code=404, detail=f"Passage {passage_id} not found")

    tr = _pick_translation(db, translation)
    ui_lang = lang or tr["lang"]
    bmap = localized_book_map(db, ui_lang)
    bno = int(p["book_no"])
    ch = int(p["chapter"])
    vs, ve = int(p["v_start"]), int(p["v_end"])
    binfo = bmap.get(bno)
    ref = f"{binfo['name'] if binfo else bno} {ch}:{vs}-{ve}"

    verses = db.query_all(
        "SELECT verse, text FROM verses WHERE translation=? AND book_no=? AND chapter=? AND verse>=? AND verse<=? ORDER BY verse",
        (tr["code"], bno, ch, vs, ve),
    )
    words = db.query_all(
        "SELECT verse, position, surface, lemma, strong_no, morph, translit FROM words "
        "WHERE book_no=? AND chapter=? AND verse>=? AND verse<=? ORDER BY verse, position",
        (bno, ch, vs, ve),
    )
    # Mechanical Observation layer: repeated Strong's roots within passage
    counts = Counter(w["strong_no"] for w in words if w.get("strong_no"))
    repeats = []
    for strong_no, cnt in counts.most_common(15):
        if cnt < 2:
            continue
        lex = db.query_one("SELECT original, translit, definition FROM lexicon WHERE strong_no=?", (strong_no,))
        repeats.append({
            "strong_no": strong_no,
            "count": cnt,
            "original": lex["original"] if lex else "",
            "translit": lex["translit"] if lex else "",
            "definition": lex["definition"] if lex else "",
        })

    xrefs = db.query_all(
        "SELECT from_v, to_book, to_ch, to_v, to_v_end, votes FROM cross_refs "
        "WHERE from_book=? AND from_ch=? AND from_v>=? AND from_v<=? ORDER BY votes DESC LIMIT 30",
        (bno, ch, vs, ve),
    )
    for x in xrefs:
        tb = bmap.get(int(x["to_book"]))
        x["to_book_name"] = tb["name"] if tb else str(x["to_book"])

    oia_row = None
    if include_oia:
        r = db.query_one(
            "SELECT oia_id, lang, schema_ver, model, content_json, citations_ok, created_at "
            "FROM passage_oia WHERE passage_id=? AND lang=? ORDER BY oia_id DESC LIMIT 1",
            (passage_id, ui_lang),
        )
        if not r:
            r = db.query_one(
                "SELECT oia_id, lang, schema_ver, model, content_json, citations_ok, created_at "
                "FROM passage_oia WHERE passage_id=? ORDER BY oia_id DESC LIMIT 1",
                (passage_id,),
            )
        if r:
            oia_row = {
                "oia_id": r["oia_id"],
                "lang": r["lang"],
                "schema_ver": r["schema_ver"],
                "model": r["model"],
                "citations_ok": bool(r["citations_ok"]),
                "created_at": str(r["created_at"]),
                "content": json.loads(r["content_json"]),
            }

    return {
        "passage_id": passage_id,
        "ref": ref,
        "title": _resolve_title(p["title_json"], ui_lang, ref),
        "book": binfo,
        "chapter": ch,
        "v_start": vs,
        "v_end": ve,
        "translation": {"code": tr["code"], "name": tr["name"], "lang": tr["lang"], "direction": tr["direction"]},
        "verses": verses,
        "repeats": repeats,
        "cross_refs": xrefs,
        "oia": oia_row,
    }
