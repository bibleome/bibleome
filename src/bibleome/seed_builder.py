"""Initialize a Bibleome database with bundled Public Domain / CC-BY seed data."""

from __future__ import annotations

import json
import os
from typing import Any

from .db import BibleomeDB
from .schema import ensure_schema

SEED_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed", "sample_seed.json")

DEFAULT_TRANSLATIONS = [
    ("web", "World English Bible", "en", "ltr", "Public Domain", "https://worldenglish.bible/", 0, "{}"),
    ("cut", "和合本（繁體，1919）", "zh-HK", "ltr", "Public Domain", "Chinese Union Version 1919", 0, "{}"),
    ("wlc", "Westminster Leningrad Codex", "he", "rtl", "CC-BY 4.0 / Public Domain", "OpenScriptures MorphHB", 1, "{}"),
    ("sblgnt", "OpenGNT Greek New Testament", "el", "ltr", "CC-BY-SA 4.0", "OpenGNT", 1, "{}"),
]


def init_seed_db(db: BibleomeDB, seed_path: str = SEED_PATH) -> dict[str, Any]:
    ensure_schema(db)
    with open(seed_path, encoding="utf-8") as f:
        seed = json.load(f)

    # 1. Translations
    db.executemany(
        db.upsert_sql(
            "translations",
            ["code", "name", "lang", "direction", "license", "source", "is_original", "metadata_json"],
            ["code"],
        ),
        DEFAULT_TRANSLATIONS,
    )

    # 2. Books + localized book names (en + zh-HK; additional languages arrive via Translation Packs)
    book_rows = []
    bname_rows = []
    for b in seed["books"]:
        book_rows.append((b["book_no"], b["osis"], b["testament"], b.get("genre") or ""))
        if b.get("name_en"):
            bname_rows.append((b["book_no"], "en", b["name_en"], b["osis"]))
        if b.get("name_zh"):
            bname_rows.append((b["book_no"], "zh-HK", b["name_zh"], b["name_zh"][:2]))
    db.executemany(db.upsert_sql("books", ["book_no", "osis", "testament", "genre"], ["book_no"]), book_rows)
    db.executemany(db.upsert_sql("book_names", ["book_no", "lang", "name", "short_name"], ["book_no", "lang"]), bname_rows)

    # 3. Verses
    v_rows = [(v["translation"], v["book_no"], v["chapter"], v["verse"], v["text"]) for v in seed["verses"]]
    db.executemany(
        db.upsert_sql("verses", ["translation", "book_no", "chapter", "verse", "text"], ["translation", "book_no", "chapter", "verse"]),
        v_rows,
    )

    # 4. Original-language words
    w_rows = [
        (
            w["word_id"], w["source"], w["book_no"], w["chapter"], w["verse"],
            w["position"], w["surface"], w.get("lemma") or "", w.get("strong_no") or "",
            w.get("morph") or "", w.get("translit") or "",
        )
        for w in seed["words"]
    ]
    db.executemany(
        db.upsert_sql(
            "words",
            ["word_id", "source", "book_no", "chapter", "verse", "position", "surface", "lemma", "strong_no", "morph", "translit"],
            ["word_id"],
        ),
        w_rows,
    )

    # 5. Lexicon
    l_rows = [
        (l["strong_no"], l.get("original") or "", l.get("translit") or "", l.get("definition") or "")
        for l in seed["lexicon"]
    ]
    db.executemany(
        db.upsert_sql("lexicon", ["strong_no", "original", "translit", "definition"], ["strong_no"]),
        l_rows,
    )

    # 6. Cross references (idempotent check: only insert if table empty)
    existing_x = db.query_one("SELECT COUNT(*) AS c FROM cross_refs")
    if not existing_x or int(existing_x["c"]) == 0:
        x_rows = [
            (x["from_book"], x["from_ch"], x["from_v"], x["to_book"], x["to_ch"], x["to_v"], x.get("to_v_end") or 0, x.get("votes") or 1)
            for x in seed["cross_refs"]
        ]
        db.executemany(
            "INSERT INTO cross_refs (from_book, from_ch, from_v, to_book, to_ch, to_v, to_v_end, votes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            x_rows,
        )

    # 7. Passages
    p_rows = [
        (
            p["passage_id"], p["book_no"], p["chapter"], p["v_start"], p["v_end"],
            p.get("n_verses") or (p["v_end"] - p["v_start"] + 1),
            p.get("method") or "curated",
            json.dumps(
                {k: v for k, v in (("en", p.get("title_en")), ("zh-HK", p.get("title_zh"))) if v},
                ensure_ascii=False,
            ),
            p.get("cut_score") or 0.0,
            p.get("turning_verse") or 0,
            p.get("cut_cue") or "",
        )
        for p in seed["passages"]
    ]
    db.executemany(
        db.upsert_sql(
            "passages",
            ["passage_id", "book_no", "chapter", "v_start", "v_end", "n_verses", "method", "title_json", "cut_score", "turning_verse", "cut_cue"],
            ["passage_id"],
        ),
        p_rows,
    )

    # 8. Verse metrics
    m_rows = [
        (
            m["book_no"], m["chapter"], m["verse"],
            m.get("loss") or 0.0, m.get("loss_pct") or 0.0,
            m.get("ctx_gap") or 0.0, m.get("ctx_gap_pct") or 0.0,
            m.get("xt_var") or 0.0, m.get("xt_var_pct") or 0.0,
        )
        for m in seed.get("verse_metrics", [])
    ]
    db.executemany(
        db.upsert_sql(
            "verse_metrics",
            ["book_no", "chapter", "verse", "loss", "loss_pct", "ctx_gap", "ctx_gap_pct", "xt_var", "xt_var_pct"],
            ["book_no", "chapter", "verse"],
        ),
        m_rows,
    )

    return {
        "backend": db.backend,
        "db_url": db.db_url,
        "books": len(book_rows),
        "verses": len(v_rows),
        "words": len(w_rows),
        "lexicon": len(l_rows),
        "passages": len(p_rows),
    }
