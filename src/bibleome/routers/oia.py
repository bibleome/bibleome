"""Public OIA JSON Schema v1 & vendor-neutral OIA import/read endpoints."""

from __future__ import annotations

import json
import os
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import BaseModel

from ..oia import load_oia_schema, validate_oia_payload

router = APIRouter(prefix="/api/oia", tags=["oia"])


class OiaImportRequest(BaseModel):
    passage_id: int
    lang: str = "en"
    model: str = "external"
    schema_ver: str = "v1"
    content: dict[str, Any]


@router.get("/schema")
def get_oia_schema():
    """Return the official Bibleome OIA JSON Schema v1."""
    return load_oia_schema()


@router.get("/hashtags")
def list_oia_hashtags(
    request: Request,
    lang: str | None = Query(None),
    slug: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
):
    """Aggregate or filter curated hashtags across imported OIA studies."""
    db = request.app.state.db
    params: list[Any] = []
    where = ""
    if lang:
        where = "WHERE o.lang=?"
        params.append(lang)
    rows = db.query_all(
        f"""
        SELECT o.oia_id, o.passage_id, o.lang, o.content_json,
               p.book_no, p.chapter, p.v_start, p.v_end, p.title_json
        FROM passage_oia o
        LEFT JOIN passages p ON p.passage_id = o.passage_id
        {where}
        ORDER BY o.oia_id DESC
        """,
        tuple(params),
    )
    # Keep latest oia_id per (passage_id, lang)
    seen: set[tuple[int, str]] = set()
    latest_rows: list[dict[str, Any]] = []
    for r in rows:
        key = (int(r["passage_id"]), str(r["lang"]))
        if key in seen:
            continue
        seen.add(key)
        latest_rows.append(r)

    if slug:
        target = slug.strip().lower()
        matches: list[dict[str, Any]] = []
        tag_meta: dict[str, str] = {"slug": target, "label": target, "category": ""}
        for r in latest_rows:
            try:
                content = json.loads(r["content_json"])
            except Exception:
                continue
            for ht in content.get("hashtags") or []:
                if not isinstance(ht, dict):
                    continue
                if str(ht.get("slug", "")).strip().lower() == target:
                    tag_meta["label"] = str(ht.get("label") or tag_meta["label"])
                    tag_meta["category"] = str(ht.get("category") or tag_meta["category"])
                    meta = content.get("meta") or {}
                    p_title = ""
                    if r.get("title_json"):
                        try:
                            tj = json.loads(r["title_json"])
                            p_title = tj.get(r["lang"]) or tj.get("en") or next(iter(tj.values()), "")
                        except Exception:
                            p_title = ""
                    matches.append(
                        {
                            "passage_id": int(r["passage_id"]),
                            "lang": r["lang"],
                            "title": meta.get("title") or p_title,
                            "book_no": r.get("book_no"),
                            "chapter": r.get("chapter"),
                            "v_start": r.get("v_start"),
                            "v_end": r.get("v_end"),
                            "why": ht.get("why") or "",
                        }
                    )
                    break
        return {
            "slug": tag_meta["slug"],
            "label": tag_meta["label"],
            "category": tag_meta["category"],
            "count": len(matches),
            "passages": matches[:limit],
        }

    buckets: dict[str, dict[str, Any]] = {}
    for r in latest_rows:
        try:
            content = json.loads(r["content_json"])
        except Exception:
            continue
        for ht in content.get("hashtags") or []:
            if not isinstance(ht, dict):
                continue
            s = str(ht.get("slug") or "").strip().lower()
            if not s:
                continue
            b = buckets.get(s)
            if not b:
                b = {
                    "slug": s,
                    "label": str(ht.get("label") or s),
                    "category": str(ht.get("category") or ""),
                    "count": 0,
                    "sample_passage_ids": [],
                }
                buckets[s] = b
            b["count"] += 1
            if len(b["sample_passage_ids"]) < 5:
                b["sample_passage_ids"].append(int(r["passage_id"]))

    tags = sorted(buckets.values(), key=lambda x: (-x["count"], x["slug"]))[:limit]
    return {"total_passages": len(latest_rows), "tags": tags}


@router.get("/{passage_id}")
def get_oia(
    passage_id: int,
    request: Request,
    lang: str | None = Query(None),
    oia_id: int | None = Query(None),
):
    db = request.app.state.db
    if oia_id is not None:
        row = db.query_one(
            "SELECT oia_id, passage_id, lang, schema_ver, model, content_json, citations_ok, created_at "
            "FROM passage_oia WHERE passage_id=? AND oia_id=? LIMIT 1",
            (passage_id, oia_id),
        )
    elif lang:
        row = db.query_one(
            "SELECT oia_id, passage_id, lang, schema_ver, model, content_json, citations_ok, created_at "
            "FROM passage_oia WHERE passage_id=? AND lang=? ORDER BY oia_id DESC LIMIT 1",
            (passage_id, lang),
        )
    else:
        row = db.query_one(
            "SELECT oia_id, passage_id, lang, schema_ver, model, content_json, citations_ok, created_at "
            "FROM passage_oia WHERE passage_id=? ORDER BY oia_id DESC LIMIT 1",
            (passage_id,),
        )
    if not row:
        raise HTTPException(status_code=404, detail=f"No OIA study found for passage_id={passage_id}")

    ver_rows = db.query_all(
        "SELECT oia_id, lang, schema_ver, model, created_at "
        "FROM passage_oia WHERE passage_id=? AND lang=? ORDER BY oia_id DESC",
        (passage_id, row["lang"]),
    )
    versions = [
        {
            "oia_id": int(v["oia_id"]),
            "lang": v["lang"],
            "schema_ver": v["schema_ver"],
            "model": v["model"],
            "created_at": str(v["created_at"]),
        }
        for v in ver_rows
    ]
    return {
        "oia_id": row["oia_id"],
        "passage_id": int(row["passage_id"]),
        "lang": row["lang"],
        "schema_ver": row["schema_ver"],
        "model": row["model"],
        "citations_ok": bool(row["citations_ok"]),
        "created_at": str(row["created_at"]),
        "versions": versions,
        "content": json.loads(row["content_json"]),
    }


@router.post("/import")
def import_oia(
    body: OiaImportRequest,
    request: Request,
    x_import_key: str | None = Header(default=None),
):
    """Vendor-neutral OIA import endpoint: accepts validated OIA JSON from any LLM, human editor, or script."""
    required_key = os.environ.get("BIBLEOME_IMPORT_KEY", "").strip()
    if required_key and x_import_key != required_key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Import-Key header")

    ok, errors = validate_oia_payload(body.content, lang=body.lang)
    if not ok:
        raise HTTPException(status_code=422, detail={"message": "OIA Schema v1 validation failed", "errors": errors})

    db = request.app.state.db
    oia_id = db.execute(
        "INSERT INTO passage_oia (passage_id, lang, schema_ver, model, content_json, citations_ok) "
        "VALUES (?, ?, ?, ?, ?, 1)",
        (
            body.passage_id,
            body.lang,
            body.schema_ver,
            body.model,
            json.dumps(body.content, ensure_ascii=False),
        ),
    )
    return {
        "status": "imported",
        "oia_id": oia_id,
        "passage_id": body.passage_id,
        "lang": body.lang,
        "schema_ver": body.schema_ver,
    }
