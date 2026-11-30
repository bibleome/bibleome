"""Language-neutral scripture chapter and verse endpoints (with signals and original-language genomics)."""

from __future__ import annotations

from collections import Counter
from fastapi import APIRouter, HTTPException, Query, Request

from ..packs import resolve_book_no
from .system import localized_book_map

router = APIRouter(prefix="/api", tags=["scripture"])


def _pick_translation(db, requested: str | None) -> dict:
    if requested:
        tr = db.query_one("SELECT * FROM translations WHERE code=?", (requested.lower(),))
        if tr:
            return tr
    tr = db.query_one("SELECT * FROM translations WHERE is_original=0 ORDER BY code ASC LIMIT 1")
    if not tr:
        tr = db.query_one("SELECT * FROM translations ORDER BY code ASC LIMIT 1")
    if not tr:
        raise HTTPException(status_code=404, detail="No translations loaded in database")
    return tr


def _compute_passage_signals(
    db,
    bno: int,
    chapter: int,
    passages: list[dict],
    m_map: dict[int, dict],
) -> list[dict]:
    """Attach deterministic, language-neutral study signal badges to each passage."""
    if not passages:
        return []

    xref_rows = db.query_all(
        "SELECT from_v, to_book, to_ch, to_v, votes FROM cross_refs WHERE from_book=? AND from_ch=?",
        (bno, chapter),
    )
    word_rows = db.query_all(
        "SELECT verse, strong_no FROM words WHERE book_no=? AND chapter=? AND strong_no IS NOT NULL AND strong_no != ''",
        (bno, chapter),
    )
    pids = [int(p["passage_id"]) for p in passages]
    oia_pids: set[int] = set()
    if pids:
        placeholders = ",".join("?" for _ in pids)
        oia_rows = db.query_all(
            f"SELECT DISTINCT passage_id FROM passage_oia WHERE passage_id IN ({placeholders})",
            pids,
        )
        oia_pids = {int(r["passage_id"]) for r in oia_rows}

    is_nt = bno >= 40
    enriched = []
    for p in passages:
        pid = int(p["passage_id"])
        vs, ve = int(p["v_start"]), int(p["v_end"])
        signals: list[dict] = []

        # 1. Cross-references & OT quotations (for NT passages)
        px = [x for x in xref_rows if vs <= int(x["from_v"]) <= ve]
        if is_nt:
            ot_refs = [x for x in px if int(x["to_book"]) <= 39]
            if ot_refs:
                signals.append({
                    "key": "ot_quote",
                    "icon": "🔗",
                    "level": "confirmed",
                    "count": len(ot_refs),
                })
        if px:
            signals.append({
                "key": "xrefs",
                "icon": "📚",
                "level": "confirmed",
                "count": len(px),
            })

        # 2. High translation loss verses (loss_pct >= 75)
        loss_hi = [
            m for vno, m in m_map.items()
            if vs <= vno <= ve and m.get("loss_pct") is not None and int(m["loss_pct"]) >= 75
        ]
        if loss_hi:
            signals.append({
                "key": "loss",
                "icon": "🌡️",
                "level": "confirmed",
                "count": len(loss_hi),
                "max_pct": max(int(m["loss_pct"]) for m in loss_hi),
            })

        # 3. Cross-translation divergence (xt_var_pct >= 75)
        xt_hi = [
            m for vno, m in m_map.items()
            if vs <= vno <= ve and m.get("xt_var_pct") is not None and int(m["xt_var_pct"]) >= 75
        ]
        if xt_hi:
            signals.append({
                "key": "xt_var",
                "icon": "🔀",
                "level": "confirmed",
                "count": len(xt_hi),
                "max_pct": max(int(m["xt_var_pct"]) for m in xt_hi),
            })

        # 4. Repeated original-language Strong's roots (>=2 occurrences in passage)
        w_cnt = Counter(w["strong_no"] for w in word_rows if vs <= int(w["verse"]) <= ve)
        rep_cnt = sum(1 for _, c in w_cnt.items() if c >= 2)
        if rep_cnt:
            signals.append({
                "key": "repeats",
                "icon": "🔁",
                "level": "confirmed",
                "count": rep_cnt,
            })

        # 5. Imported OIA study notes badge
        has_oia = pid in oia_pids
        if has_oia:
            signals.append({
                "key": "oia",
                "icon": "📋",
                "level": "candidate",
                "count": 1,
            })

        item = dict(p)
        item["signals"] = signals
        item["has_oia"] = has_oia
        enriched.append(item)
    return enriched


@router.get("/chapter/{book}/{chapter}")
def get_chapter(
    book: str,
    chapter: int,
    request: Request,
    translation: str | None = Query(None),
    trans: str | None = Query(None),
    lang: str | None = Query(None),
):
    db = request.app.state.db
    bno = resolve_book_no(book)
    if not bno:
        raise HTTPException(status_code=404, detail=f"Unknown book: {book}")
    tr = _pick_translation(db, translation or trans)
    ui_lang = lang or tr["lang"]
    binfo = localized_book_map(db, ui_lang).get(bno)
    verses = db.query_all(
        "SELECT verse, text FROM verses WHERE translation=? AND book_no=? AND chapter=? ORDER BY verse",
        (tr["code"], bno, chapter),
    )
    if not verses:
        raise HTTPException(
            status_code=404,
            detail=f"Chapter {book} {chapter} not found in translation '{tr['code']}'",
        )
    passages_raw = db.query_all(
        "SELECT passage_id, v_start, v_end, title_json, cut_cue FROM passages "
        "WHERE book_no=? AND chapter=? ORDER BY v_start",
        (bno, chapter),
    )
    metrics = db.query_all(
        "SELECT verse, loss, loss_pct, ctx_gap, ctx_gap_pct, xt_var, xt_var_pct FROM verse_metrics "
        "WHERE book_no=? AND chapter=?",
        (bno, chapter),
    )
    m_map = {int(m["verse"]): m for m in metrics}
    passages = _compute_passage_signals(db, bno, chapter, passages_raw, m_map)

    avail_chapters = [
        int(r["chapter"])
        for r in db.query_all(
            "SELECT DISTINCT chapter FROM verses WHERE translation=? AND book_no=? ORDER BY chapter",
            (tr["code"], bno),
        )
    ]
    align_cnt = db.query_one(
        "SELECT COUNT(*) AS c FROM word_alignments WHERE translation=? AND book_no=? AND chapter=?",
        (tr["code"], bno, chapter),
    )
    return {
        "book": binfo,
        "chapter": chapter,
        "available_chapters": avail_chapters,
        "translation": {
            "code": tr["code"],
            "name": tr["name"],
            "lang": tr["lang"],
            "direction": tr["direction"],
            "license": tr["license"],
        },
        "verses": [
            {
                "verse": int(v["verse"]),
                "text": v["text"],
                "metrics": m_map.get(int(v["verse"])),
            }
            for v in verses
        ],
        "passages": passages,
        "degraded": {
            "word_alignments_available": bool(align_cnt and int(align_cnt["c"]) > 0),
            "metrics_available": len(metrics) > 0,
        },
    }


@router.get("/verse/{book}/{chapter}/{verse}")
def get_verse(
    book: str,
    chapter: int,
    verse: int,
    request: Request,
    translation: str | None = Query(None),
    trans: str | None = Query(None),
    lang: str | None = Query(None),
):
    db = request.app.state.db
    bno = resolve_book_no(book)
    if not bno:
        raise HTTPException(status_code=404, detail=f"Unknown book: {book}")
    tr = _pick_translation(db, translation or trans)
    ui_lang = lang or tr["lang"]
    bmap = localized_book_map(db, ui_lang)
    binfo = bmap.get(bno)

    all_texts = db.query_all(
        "SELECT v.translation, v.text, t.name, t.lang, t.direction, t.is_original "
        "FROM verses v LEFT JOIN translations t ON v.translation = t.code "
        "WHERE v.book_no=? AND v.chapter=? AND v.verse=? ORDER BY t.is_original ASC, v.translation ASC",
        (bno, chapter, verse),
    )
    if not all_texts:
        raise HTTPException(status_code=404, detail=f"Verse {book} {chapter}:{verse} not found")

    words = db.query_all(
        "SELECT w.word_id, w.source, w.position, w.surface, w.lemma, w.strong_no, w.morph, w.translit, "
        "l.original AS lex_original, l.definition AS lex_definition "
        "FROM words w LEFT JOIN lexicon l ON w.strong_no = l.strong_no "
        "WHERE w.book_no=? AND w.chapter=? AND w.verse=? ORDER BY w.position",
        (bno, chapter, verse),
    )

    glosses = db.query_all(
        "SELECT strong_no, gloss, freq FROM term_glosses WHERE lang=? AND (book_no=0 OR book_no=?) ORDER BY rank_no ASC",
        (ui_lang, bno),
    )
    g_map: dict[str, list[str]] = {}
    for g in glosses:
        g_map.setdefault(g["strong_no"], []).append(g["gloss"])

    aligns = db.query_all(
        "SELECT word_id, span_text, span_start, span_end, src FROM word_alignments "
        "WHERE translation=? AND book_no=? AND chapter=? AND verse=?",
        (tr["code"], bno, chapter, verse),
    )
    a_map = {int(a["word_id"]): a for a in aligns}

    collisions = db.query_all(
        "SELECT rendered_term, strongs, conf FROM term_collisions "
        "WHERE translation=? AND book_no=? AND chapter=? AND verse=?",
        (tr["code"], bno, chapter, verse),
    )

    for w in words:
        w["glosses"] = g_map.get(w["strong_no"], [])[:5]
        w["alignment"] = a_map.get(int(w["word_id"]))

    xrefs = db.query_all(
        "SELECT to_book, to_ch, to_v, to_v_end, votes FROM cross_refs "
        "WHERE from_book=? AND from_ch=? AND from_v=? ORDER BY votes DESC LIMIT 20",
        (bno, chapter, verse),
    )
    for x in xrefs:
        tb = bmap.get(int(x["to_book"]))
        x["to_book_name"] = tb["name"] if tb else str(x["to_book"])

    metrics = db.query_one(
        "SELECT loss, loss_pct, ctx_gap, ctx_gap_pct, xt_var, xt_var_pct FROM verse_metrics "
        "WHERE book_no=? AND chapter=? AND verse=?",
        (bno, chapter, verse),
    )

    primary = next((t for t in all_texts if t["translation"] == tr["code"]), all_texts[0])
    return {
        "ref": f"{binfo['name'] if binfo else book} {chapter}:{verse}",
        "book": binfo,
        "chapter": chapter,
        "verse": verse,
        "primary": primary,
        "translations": all_texts,
        "words": words,
        "cross_refs": xrefs,
        "term_collisions": collisions,
        "metrics": metrics,
        "degraded": {
            "has_words": len(words) > 0,
            "has_glosses": any(w["glosses"] for w in words),
            "has_alignments": len(aligns) > 0,
        },
    }
