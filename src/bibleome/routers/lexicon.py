"""Original-language Strong's lexicon and cross-scripture lemma lookup endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from .system import localized_book_map

router = APIRouter(prefix="/api", tags=["lexicon"])


@router.get("/lexicon/{strong_no}")
def get_lexicon_entry(
    strong_no: str,
    request: Request,
    lang: str = Query("en"),
    translation: str | None = Query(None),
    limit: int = Query(25, ge=1, le=100),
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
    bmap = localized_book_map(db, lang)
    tr_code = translation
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

    return {
        "strong_no": entry["strong_no"],
        "original": entry["original"],
        "translit": entry["translit"],
        "definition": entry["definition"],
        "lang": lang,
        "glosses": glosses,
        "occurrence_count": int(cnt_row["c"]) if cnt_row else 0,
        "occurrences": verses_out,
    }
