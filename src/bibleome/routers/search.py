"""Lexical + optional semantic vector + original-language lexicon search endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from .system import localized_book_map

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search")
def search_scripture(
    request: Request,
    q: str = Query(..., min_length=1),
    translation: str | None = Query(None),
    lang: str = Query("en"),
    mode: str = Query("auto"),
    limit: int = Query(20, ge=1, le=50),
):
    db = request.app.state.db
    vidx = request.app.state.vectors
    bmap = localized_book_map(db, lang)
    term = q.strip()

    # 1. Strong's direct lookup shortcut (e.g., H7225, G3056)
    if len(term) >= 2 and term[0].upper() in ("H", "G") and term[1:].isdigit():
        code = term.upper()
        lex = db.query_one("SELECT strong_no, original, translit, definition FROM lexicon WHERE strong_no=?", (code,))
        return {
            "query": term,
            "mode_used": "strong_lookup",
            "semantic_available": bool(vidx.available),
            "lexicon": lex,
            "lexicon_hits": [lex] if lex else [],
            "results": [],
        }

    # Matching original-language lexicon entries (always fast & deterministic)
    like = f"%{term}%"
    lex_hits = db.query_all(
        "SELECT strong_no, original, translit, definition FROM lexicon "
        "WHERE strong_no LIKE ? OR original LIKE ? OR translit LIKE ? OR definition LIKE ? LIMIT 8",
        (like, like, like, like),
    )

    use_semantic = (mode == "semantic" or mode == "auto") and vidx.available
    if use_semantic:
        hits = vidx.search(term, translation=translation, limit=limit)
        results = []
        for h in hits:
            vrow = db.query_one(
                "SELECT text FROM verses WHERE translation=? AND book_no=? AND chapter=? AND verse=?",
                (h["translation"], h["book_no"], h["chapter"], h["verse"]),
            )
            binfo = bmap.get(int(h["book_no"]))
            results.append({
                "translation": h["translation"],
                "book_no": int(h["book_no"]),
                "book_name": binfo["name"] if binfo else str(h["book_no"]),
                "chapter": int(h["chapter"]),
                "verse": int(h["verse"]),
                "text": vrow["text"] if vrow else "",
                "score": h["score"],
            })
        if results or mode == "semantic":
            return {
                "query": term,
                "mode_used": "semantic",
                "semantic_available": True,
                "lexicon_hits": lex_hits,
                "results": results,
            }

    # Lexical fallback (always available with zero .npy files)
    if translation:
        rows = db.query_all(
            "SELECT translation, book_no, chapter, verse, text FROM verses "
            "WHERE translation=? AND text LIKE ? ORDER BY book_no, chapter, verse LIMIT ?",
            (translation, like, limit),
        )
    else:
        rows = db.query_all(
            "SELECT translation, book_no, chapter, verse, text FROM verses "
            "WHERE text LIKE ? ORDER BY book_no, chapter, verse LIMIT ?",
            (like, limit),
        )

    out = []
    for r in rows:
        binfo = bmap.get(int(r["book_no"]))
        out.append({
            "translation": r["translation"],
            "book_no": int(r["book_no"]),
            "book_name": binfo["name"] if binfo else str(r["book_no"]),
            "chapter": int(r["chapter"]),
            "verse": int(r["verse"]),
            "text": r["text"],
        })
    return {
        "query": term,
        "mode_used": "lexical",
        "semantic_available": bool(vidx.available),
        "lexicon_hits": lex_hits,
        "results": out,
    }
