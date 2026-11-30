"""Original-language Strong's lexicon and cross-scripture lemma explorer endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from .system import localized_book_map

router = APIRouter(prefix="/api", tags=["lexicon"])


@router.get("/lexicon")
def list_top_lexicon(
    request: Request,
    q: str | None = Query(None),
    testament: str | None = Query(None),
    lang: str = Query("en"),
    limit: int = Query(40, ge=1, le=100),
):
    """Browse high-frequency or matching Strong's lemmas across loaded scriptures."""
    db = request.app.state.db
    where = ["w.strong_no IS NOT NULL", "w.strong_no != ''"]
    params: list = []

    if testament and testament.upper() in ("OT", "NT"):
        if testament.upper() == "OT":
            where.append("w.book_no <= 39")
        else:
            where.append("w.book_no >= 40")

    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append("(w.strong_no LIKE ? OR l.original LIKE ? OR l.translit LIKE ? OR l.definition LIKE ?)")
        params.extend([like, like, like, like])

    sql = (
        "SELECT w.strong_no, COUNT(*) AS occurrence_count, COUNT(DISTINCT w.book_no) AS book_count, "
        "l.original, l.translit, l.definition "
        "FROM words w LEFT JOIN lexicon l ON w.strong_no = l.strong_no "
        f"WHERE {' AND '.join(where)} "
        "GROUP BY w.strong_no, l.original, l.translit, l.definition "
        "ORDER BY occurrence_count DESC, w.strong_no ASC LIMIT ?"
    )
    params.append(limit)
    rows = db.query_all(sql, params)
    return {"lang": lang, "items": rows}


@router.get("/lexicon/{strong_no}")
def get_lexicon_entry(
    strong_no: str,
    request: Request,
    lang: str = Query("en"),
    translation: str | None = Query(None),
    trans: str | None = Query(None),
    limit: int = Query(40, ge=1, le=100),
):
    db = request.app.state.db
    code = strong_no.strip().upper()
    entry = db.query_one(
        "SELECT strong_no, original, translit, definition FROM lexicon WHERE strong_no=?",
        (code,),
    )
    if not entry:
        raise HTTPException(status_code=404, detail=f"Strong's number not found: {code}")

    glosses = db.query_all(
        "SELECT gloss, book_no, freq FROM term_glosses WHERE strong_no=? AND lang=? ORDER BY freq DESC LIMIT 20",
        (code, lang),
    )
    cnt_row = db.query_one("SELECT COUNT(*) AS c FROM words WHERE strong_no=?", (code,))
    occs = db.query_all(
        "SELECT DISTINCT book_no, chapter, verse FROM words WHERE strong_no=? ORDER BY book_no, chapter, verse LIMIT ?",
        (code, limit),
    )
    dist_rows = db.query_all(
        "SELECT book_no, COUNT(*) AS cnt FROM words WHERE strong_no=? GROUP BY book_no ORDER BY cnt DESC, book_no ASC LIMIT 20",
        (code,),
    )
    bmap = localized_book_map(db, lang)
    tr_code = translation or trans
    if not tr_code:
        tr_row = db.query_one("SELECT code FROM translations WHERE is_original=0 ORDER BY code ASC LIMIT 1")
        tr_code = tr_row["code"] if tr_row else "web"

    verses_out = []
    for o in occs:
        vrow = db.query_one(
            "SELECT text FROM verses WHERE translation=? AND book_no=? AND chapter=? AND verse=?",
            (tr_code, o["book_no"], o["chapter"], o["verse"]),
        )
        binfo = bmap.get(int(o["book_no"]))
        verses_out.append({
            "book_no": int(o["book_no"]),
            "book_name": binfo["name"] if binfo else str(o["book_no"]),
            "chapter": int(o["chapter"]),
            "verse": int(o["verse"]),
            "text": vrow["text"] if vrow else "",
        })

    book_dist = []
    for r in dist_rows:
        binfo = bmap.get(int(r["book_no"]))
        book_dist.append({
            "book_no": int(r["book_no"]),
            "book_name": binfo["name"] if binfo else str(r["book_no"]),
            "count": int(r["cnt"]),
        })

    return {
        "strong_no": entry["strong_no"],
        "original": entry["original"],
        "translit": entry["translit"],
        "definition": entry["definition"],
        "lang": lang,
        "glosses": glosses,
        "occurrence_count": int(cnt_row["c"]) if cnt_row else 0,
        "book_distribution": book_dist,
        "occurrences": verses_out,
    }
