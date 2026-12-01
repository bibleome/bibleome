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
