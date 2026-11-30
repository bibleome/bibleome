"""Pericope / passage group and deterministic signal drill-down endpoints."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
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


def _load_oia_for_passage(db, passage_id: int, ui_lang: str) -> dict | None:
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
    if not r:
        return None
    return {
        "oia_id": r["oia_id"],
        "lang": r["lang"],
        "schema_ver": r["schema_ver"],
        "model": r["model"],
        "citations_ok": bool(r["citations_ok"]),
        "created_at": str(r["created_at"]),
        "content": json.loads(r["content_json"]),
    }


@router.get("/group/{passage_id}")
def get_passage_group(
    passage_id: int,
    request: Request,
    translation: str | None = Query(None),
    trans: str | None = Query(None),
    lang: str | None = Query(None),
    include_oia: bool = Query(True),
):
    db = request.app.state.db
    p = db.query_one("SELECT * FROM passages WHERE passage_id=?", (passage_id,))
    if not p:
        raise HTTPException(status_code=404, detail=f"Passage {passage_id} not found")

    tr = _pick_translation(db, translation or trans)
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
    counts = Counter(w["strong_no"] for w in words if w.get("strong_no"))
    v_by_strong: dict[str, list[int]] = defaultdict(list)
    for w in words:
        sn = w.get("strong_no")
        if sn and int(w["verse"]) not in v_by_strong[sn]:
            v_by_strong[sn].append(int(w["verse"]))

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
            "verses": v_by_strong.get(strong_no, []),
        })

    xrefs = db.query_all(
        "SELECT from_v, to_book, to_ch, to_v, to_v_end, votes FROM cross_refs "
        "WHERE from_book=? AND from_ch=? AND from_v>=? AND from_v<=? ORDER BY votes DESC LIMIT 30",
        (bno, ch, vs, ve),
    )
    for x in xrefs:
        tb = bmap.get(int(x["to_book"]))
        x["to_book_name"] = tb["name"] if tb else str(x["to_book"])

    oia_row = _load_oia_for_passage(db, passage_id, ui_lang) if include_oia else None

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


@router.get("/passage/{passage_id}/signals")
def get_passage_signals(
    passage_id: int,
    request: Request,
    translation: str | None = Query(None),
    trans: str | None = Query(None),
    lang: str | None = Query(None),
):
    """Deterministic drill-down payload for clicking signal badges on a passage."""
    db = request.app.state.db
    p = db.query_one("SELECT * FROM passages WHERE passage_id=?", (passage_id,))
    if not p:
        raise HTTPException(status_code=404, detail=f"Passage {passage_id} not found")

    tr = _pick_translation(db, translation or trans)
    ui_lang = lang or tr["lang"]
    bmap = localized_book_map(db, ui_lang)
    bno = int(p["book_no"])
    ch = int(p["chapter"])
    vs, ve = int(p["v_start"]), int(p["v_end"])
    binfo = bmap.get(bno)
    ref = f"{binfo['name'] if binfo else bno} {ch}:{vs}-{ve}"

    vrows = db.query_all(
        "SELECT verse, text FROM verses WHERE translation=? AND book_no=? AND chapter=? AND verse>=? AND verse<=? ORDER BY verse",
        (tr["code"], bno, ch, vs, ve),
    )
    vtext_map = {int(r["verse"]): r["text"] for r in vrows}

    # 1. Cross-references + OT quotations
    xref_rows = db.query_all(
        "SELECT from_v, to_book, to_ch, to_v, to_v_end, votes FROM cross_refs "
        "WHERE from_book=? AND from_ch=? AND from_v>=? AND from_v<=? ORDER BY votes DESC LIMIT 60",
        (bno, ch, vs, ve),
    )
    xrefs_out = []
    ot_quotes = []
    for x in xref_rows:
        tb_no = int(x["to_book"])
        tb = bmap.get(tb_no)
        tb_name = tb["name"] if tb else str(tb_no)
        trow = db.query_one(
            "SELECT text FROM verses WHERE translation=? AND book_no=? AND chapter=? AND verse=?",
            (tr["code"], tb_no, int(x["to_ch"]), int(x["to_v"])),
        )
        entry = {
            "from_v": int(x["from_v"]),
            "to_book": tb_no,
            "to_book_name": tb_name,
            "to_ch": int(x["to_ch"]),
            "to_v": int(x["to_v"]),
            "to_ref": f"{tb_name} {x['to_ch']}:{x['to_v']}",
            "votes": int(x["votes"] or 0),
            "is_ot": tb_no <= 39,
            "target_text": trow["text"] if trow else "",
        }
        xrefs_out.append(entry)
        if bno >= 40 and tb_no <= 39:
            ot_quotes.append(entry)

    # 2. Translation loss & cross-translation divergence
    mrows = db.query_all(
        "SELECT verse, loss, loss_pct, ctx_gap_pct, xt_var, xt_var_pct FROM verse_metrics "
        "WHERE book_no=? AND chapter=? AND verse>=? AND verse<=? ORDER BY verse",
        (bno, ch, vs, ve),
    )
    loss_verses = sorted(
        [
            {
                "verse": int(m["verse"]),
                "loss": m["loss"],
                "loss_pct": int(m["loss_pct"]),
                "text": vtext_map.get(int(m["verse"]), ""),
            }
            for m in mrows
            if m.get("loss_pct") is not None
        ],
        key=lambda r: r["loss_pct"],
        reverse=True,
    )
    xt_var_verses = sorted(
        [
            {
                "verse": int(m["verse"]),
                "xt_var": m["xt_var"],
                "xt_var_pct": int(m["xt_var_pct"]),
                "text": vtext_map.get(int(m["verse"]), ""),
            }
            for m in mrows
            if m.get("xt_var_pct") is not None and int(m["xt_var_pct"]) >= 50
        ],
        key=lambda r: r["xt_var_pct"],
        reverse=True,
    )

    # 3. Repeated original-language roots
    words = db.query_all(
        "SELECT verse, strong_no FROM words WHERE book_no=? AND chapter=? AND verse>=? AND verse<=? "
        "AND strong_no IS NOT NULL AND strong_no != '' ORDER BY verse, position",
        (bno, ch, vs, ve),
    )
    counts = Counter(w["strong_no"] for w in words)
    v_by_strong: dict[str, list[int]] = defaultdict(list)
    for w in words:
        sn = w["strong_no"]
        if int(w["verse"]) not in v_by_strong[sn]:
            v_by_strong[sn].append(int(w["verse"]))

    repeats = []
    for sn, cnt in counts.most_common(20):
        if cnt < 2:
            continue
        lex = db.query_one("SELECT original, translit, definition FROM lexicon WHERE strong_no=?", (sn,))
        repeats.append({
            "strong_no": sn,
            "count": cnt,
            "original": lex["original"] if lex else "",
            "translit": lex["translit"] if lex else "",
            "definition": lex["definition"] if lex else "",
            "verses": v_by_strong.get(sn, []),
        })

    return {
        "passage_id": passage_id,
        "ref": ref,
        "book": binfo,
        "chapter": ch,
        "v_start": vs,
        "v_end": ve,
        "ot_quotes": ot_quotes,
        "xrefs": xrefs_out,
        "loss_verses": loss_verses,
        "xt_var_verses": xt_var_verses,
        "repeats": repeats,
        "oia": _load_oia_for_passage(db, passage_id, ui_lang),
    }
