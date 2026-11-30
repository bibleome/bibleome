"""System, translation registry, and localized book catalog endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from .. import __version__

router = APIRouter(prefix="/api", tags=["system"])


def localized_book_map(db, lang: str) -> dict[int, dict]:
    books = db.query_all("SELECT book_no, osis, testament, genre FROM books ORDER BY book_no")
    names = db.query_all("SELECT book_no, lang, name, short_name FROM book_names")
    by_book: dict[int, dict[str, tuple[str, str]]] = {}
    for n in names:
        by_book.setdefault(int(n["book_no"]), {})[n["lang"]] = (n["name"], n.get("short_name") or "")

    base = (lang or "en").split("-")[0].lower()
    out: dict[int, dict] = {}
    for b in books:
        bno = int(b["book_no"])
        nm_map = by_book.get(bno, {})
        chosen = nm_map.get(lang)
        if not chosen:
            for k, v in nm_map.items():
                if k.split("-")[0].lower() == base:
                    chosen = v
                    break
        if not chosen:
            chosen = nm_map.get("en") or (b["osis"], b["osis"])
        out[bno] = {
            "book_no": bno,
            "osis": b["osis"],
            "testament": b["testament"],
            "genre": b["genre"],
            "name": chosen[0],
            "short_name": chosen[1] or b["osis"],
        }
    return out


@router.get("/health")
def health(request: Request):
    db = request.app.state.db
    vidx = request.app.state.vectors
    v_cnt = db.query_one("SELECT COUNT(*) AS c FROM verses")
    w_cnt = db.query_one("SELECT COUNT(*) AS c FROM words")
    t_cnt = db.query_one("SELECT COUNT(*) AS c FROM translations")
    p_cnt = db.query_one("SELECT COUNT(*) AS c FROM passages")
    o_cnt = db.query_one("SELECT COUNT(*) AS c FROM passage_oia")
    return {
        "status": "ok",
        "version": __version__,
        "db_backend": db.backend,
        "counts": {
            "translations": int(t_cnt["c"]) if t_cnt else 0,
            "verses": int(v_cnt["c"]) if v_cnt else 0,
            "words": int(w_cnt["c"]) if w_cnt else 0,
            "passages": int(p_cnt["c"]) if p_cnt else 0,
            "oia": int(o_cnt["c"]) if o_cnt else 0,
        },
        "capabilities": {
            "semantic_vectors": bool(vidx.available),
            "multilingual_packs": True,
            "oia_schema": "v1",
        },
    }


@router.get("/translations")
def list_translations(request: Request):
    db = request.app.state.db
    rows = db.query_all(
        "SELECT t.code, t.name, t.lang, t.direction, t.license, t.source, t.is_original, "
        "(SELECT COUNT(*) FROM verses v WHERE v.translation = t.code) AS verse_count "
        "FROM translations t ORDER BY t.is_original ASC, t.code ASC"
    )
    return {"translations": rows}


@router.get("/books")
def list_books(request: Request, lang: str = Query("en"), translation: str | None = Query(None)):
    db = request.app.state.db
    bmap = localized_book_map(db, lang)
    if translation:
        ch_rows = db.query_all(
            "SELECT book_no, COUNT(DISTINCT chapter) AS ch_count FROM verses WHERE translation=? GROUP BY book_no",
            (translation,),
        )
    else:
        ch_rows = db.query_all("SELECT book_no, COUNT(DISTINCT chapter) AS ch_count FROM verses GROUP BY book_no")
    ch_map = {int(r["book_no"]): int(r["ch_count"]) for r in ch_rows}
    out = []
    for bno in sorted(bmap.keys()):
        item = dict(bmap[bno])
        item["available_chapters"] = ch_map.get(bno, 0)
        out.append(item)
    return {"lang": lang, "books": out}
