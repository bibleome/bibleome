"""Download, SHA-256 verify, and import versioned Bibleome Open Data packages."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
from typing import Any

from . import __version__
from .db import BibleomeDB
from .oia import validate_oia_payload
from .schema import ensure_schema

DEFAULT_MANIFEST_URL = "https://raw.githubusercontent.com/bibleome/bibleome-data/main/manifest.json"
USER_AGENT = f"bibleome-cli/{__version__}"


def _read_bytes_from_source(source: str) -> bytes:
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.read()
    if source.startswith("file://"):
        source = source[len("file://") :]
    with open(source, "rb") as f:
        return f.read()


def _download_with_sha256(source: str, dst_path: str, expected_sha256: str | None = None) -> tuple[str, int]:
    h = hashlib.sha256()
    total = 0
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=300) as resp, open(dst_path, "wb") as fout:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                fout.write(chunk)
                h.update(chunk)
                total += len(chunk)
    else:
        local = source[len("file://") :] if source.startswith("file://") else source
        with open(local, "rb") as fin, open(dst_path, "wb") as fout:
            while True:
                chunk = fin.read(1024 * 1024)
                if not chunk:
                    break
                fout.write(chunk)
                h.update(chunk)
                total += len(chunk)

    digest = h.hexdigest()
    if expected_sha256 and digest.lower() != expected_sha256.strip().lower():
        raise ValueError(
            f"SHA-256 checksum mismatch for {source}: expected {expected_sha256}, got {digest}"
        )
    return digest, total


def fetch_manifest(manifest_url: str | None = None) -> dict[str, Any]:
    url = manifest_url or os.environ.get("BIBLEOME_DATA_MANIFEST_URL") or DEFAULT_MANIFEST_URL
    raw = _read_bytes_from_source(url)
    return json.loads(raw.decode("utf-8"))


def init_full_db(db: BibleomeDB, manifest_url: str | None = None) -> dict[str, Any]:
    """Download, SHA-256 verify, and extract bibleome-core-full.sqlite.gz into db.sqlite_path."""
    if db.backend != "sqlite" or db.sqlite_path == ":memory:":
        raise RuntimeError(
            "`bibleome init --full` currently targets a file-backed SQLite database. "
            "Pass --db /path/to/bibleome.db (or use default SQLite)."
        )

    manifest = fetch_manifest(manifest_url)
    asset = (manifest.get("assets") or {}).get("core_full")
    if not asset or not asset.get("url"):
        raise RuntimeError("Manifest does not contain a 'core_full' asset entry.")

    target_path = os.path.abspath(db.sqlite_path)
    parent_dir = os.path.dirname(target_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=parent_dir) as tmpdir:
        gz_path = os.path.join(tmpdir, "core-full.sqlite.gz")
        raw_path = os.path.join(tmpdir, "core-full.sqlite")
        digest, dl_bytes = _download_with_sha256(asset["url"], gz_path, asset.get("sha256"))
        with gzip.open(gz_path, "rb") as fin, open(raw_path, "wb") as fout:
            shutil.copyfileobj(fin, fout, length=1024 * 1024)
        os.replace(raw_path, target_path)

    ensure_schema(db)
    v_cnt = db.query_one("SELECT COUNT(*) AS c FROM verses")
    w_cnt = db.query_one("SELECT COUNT(*) AS c FROM words")
    p_cnt = db.query_one("SELECT COUNT(*) AS c FROM passages")
    return {
        "mode": "full",
        "release_tag": manifest.get("release_tag", ""),
        "db_url": db.db_url,
        "db_path": target_path,
        "downloaded_mb": round(dl_bytes / (1024 * 1024), 2),
        "db_size_mb": round(os.path.getsize(target_path) / (1024 * 1024), 2),
        "sha256": digest,
        "sha256_verified": bool(asset.get("sha256")),
        "verses": int(v_cnt["c"]) if v_cnt else 0,
        "words": int(w_cnt["c"]) if w_cnt else 0,
        "passages": int(p_cnt["c"]) if p_cnt else 0,
    }


def download_and_import_pack(
    db: BibleomeDB,
    pack_name: str = "extra",
    manifest_url: str | None = None,
) -> dict[str, Any]:
    """Download a versioned Public Domain pack bundle (e.g., 'extra') and import into DB."""
    ensure_schema(db)
    manifest = fetch_manifest(manifest_url)
    key_map = {
        "extra": "translations_extra",
        "translations-extra": "translations_extra",
        "translations_extra": "translations_extra",
    }
    asset_key = key_map.get(pack_name.strip().lower(), pack_name.strip().lower())
    asset = (manifest.get("assets") or {}).get(asset_key)
    if not asset or not asset.get("url"):
        available = sorted((manifest.get("assets") or {}).keys())
        raise RuntimeError(f"Unknown pack '{pack_name}'. Available manifest assets: {available}")

    with tempfile.TemporaryDirectory() as tmpdir:
        gz_path = os.path.join(tmpdir, f"{asset_key}.pack.gz")
        digest, dl_bytes = _download_with_sha256(asset["url"], gz_path, asset.get("sha256"))

        sql_tr = db.upsert_sql(
            "translations",
            ["code", "name", "lang", "direction", "license", "source", "is_original", "metadata_json"],
            ["code"],
        )
        sql_v = db.upsert_sql(
            "verses",
            ["translation", "book_no", "chapter", "verse", "text"],
            ["translation", "book_no", "chapter", "verse"],
        )

        tr_codes: list[str] = []
        verses_imported = 0
        batch: list[tuple[Any, ...]] = []

        with gzip.open(gz_path, "rt", encoding="utf-8") as fin:
            header = json.loads(fin.readline())
            if header.get("format") != "bibleome-pack-bundle-v1":
                raise ValueError(f"Unsupported pack bundle format: {header.get('format')}")
            tr_rows = []
            for t in header.get("translations", []):
                tr_codes.append(t["code"])
                tr_rows.append(
                    (
                        t["code"],
                        t["name"],
                        t["lang"],
                        t.get("direction", "ltr"),
                        t.get("license", "Public Domain"),
                        t.get("source", ""),
                        1 if t.get("is_original") else 0,
                        json.dumps(t, ensure_ascii=False),
                    )
                )
            if tr_rows:
                db.executemany(sql_tr, tr_rows)

            for line in fin:
                s = line.strip()
                if not s:
                    continue
                tr, bno, ch, v, txt = json.loads(s)
                batch.append((tr, int(bno), int(ch), int(v), txt))
                if len(batch) >= 10000:
                    db.executemany(sql_v, batch)
                    verses_imported += len(batch)
                    batch.clear()
            if batch:
                db.executemany(sql_v, batch)
                verses_imported += len(batch)

    return {
        "pack": pack_name,
        "release_tag": manifest.get("release_tag", ""),
        "downloaded_mb": round(dl_bytes / (1024 * 1024), 2),
        "sha256": digest,
        "sha256_verified": bool(asset.get("sha256")),
        "translations_imported": tr_codes,
        "verses_imported": verses_imported,
    }


def import_oia_jsonl(
    db: BibleomeDB,
    source: str,
    strict: bool = False,
) -> dict[str, Any]:
    """Import verified OIA Schema v1 study snapshots from a local or remote .jsonl / .jsonl.gz."""
    ensure_schema(db)

    raw_bytes = _read_bytes_from_source(source)
    if source.lower().endswith(".gz") or raw_bytes[:2] == b"\x1f\x8b":
        text = gzip.decompress(raw_bytes).decode("utf-8")
    else:
        text = raw_bytes.decode("utf-8")

    inserted = 0
    updated = 0
    skipped = 0
    errors: list[dict[str, Any]] = []

    for lineno, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        try:
            rec = json.loads(s)
        except json.JSONDecodeError as exc:
            skipped += 1
            errors.append({"line": lineno, "error": f"JSON decode error: {exc}"})
            if strict:
                raise ValueError(f"Line {lineno}: invalid JSON") from exc
            continue

        pid = rec.get("passage_id")
        lang = str(rec.get("lang") or "en")
        schema_ver = str(rec.get("schema_ver") or "v1")
        model = str(rec.get("model") or "external")
        content = rec.get("content")
        if not isinstance(pid, int):
            skipped += 1
            errors.append({"line": lineno, "error": "missing integer passage_id"})
            if strict:
                raise ValueError(f"Line {lineno}: missing integer passage_id")
            continue

        ok, errs = validate_oia_payload(content, lang=lang)
        if not ok:
            skipped += 1
            errors.append({"line": lineno, "passage_id": pid, "errors": errs[:3]})
            if strict:
                raise ValueError(f"Line {lineno} (passage_id={pid}) failed OIA validation: {errs[:3]}")
            continue

        payload_str = json.dumps(content, ensure_ascii=False)
        existing = db.query_one(
            "SELECT oia_id FROM passage_oia WHERE passage_id=? AND lang=? ORDER BY oia_id DESC LIMIT 1",
            (pid, lang),
        )
        if existing:
            db.execute(
                "UPDATE passage_oia SET schema_ver=?, model=?, content_json=?, citations_ok=1 WHERE oia_id=?",
                (schema_ver, model, payload_str, int(existing["oia_id"])),
            )
            updated += 1
        else:
            db.execute(
                "INSERT INTO passage_oia (passage_id, lang, schema_ver, model, content_json, citations_ok) "
                "VALUES (?, ?, ?, ?, ?, 1)",
                (pid, lang, schema_ver, model, payload_str),
            )
            inserted += 1

    return {
        "source": source,
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "errors": errors[:10],
    }
