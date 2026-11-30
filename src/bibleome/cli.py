"""Command-line interface for Bibleome (`bibleome init | serve | pack | import-pack | oia | build-vectors | validate-oia | doctor`)."""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__
from .data_client import download_and_import_pack, import_oia_jsonl, init_full_db
from .db import BibleomeDB, default_db_url
from .oia import validate_oia_payload
from .packs import import_translation_pack
from .schema import ensure_schema
from .seed_builder import init_seed_db
from .vectors import VectorIndex, build_vectors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bibleome", description="Bibleome open-source multilingual Bible engine CLI")
    ap.add_argument("--version", action="version", version=f"bibleome {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    p_init = sub.add_parser("init", help="Initialize database with bundled seed or full 66-book release (--full)")
    p_init.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_init.add_argument("--full", action="store_true", help="Download and SHA-256 verify the full 66-book SQLite database")
    p_init.add_argument("--manifest-url", default=None, help="Optional override URL/path for bibleome-data manifest.json")

    p_serve = sub.add_parser("serve", help="Run Bibleome FastAPI + multilingual SPA web server")
    p_serve.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_serve.add_argument("--vectors", default=None, help="Optional directory containing verses.npy")
    p_serve.add_argument("--host", default=os.environ.get("BIBLEOME_HOST", "127.0.0.1"))
    p_serve.add_argument("--port", type=int, default=int(os.environ.get("BIBLEOME_PORT", "8080")))

    p_imp = sub.add_parser("import-pack", help="Import a Translation Pack directory (manifest.json + USFM/OSIS/TSV/JSON)")
    p_imp.add_argument("pack_dir", help="Path to Translation Pack directory")
    p_imp.add_argument("--db", default=None, help="Database URL or SQLite file path")

    p_pack = sub.add_parser("pack", help="Download or import Translation Packs")
    pack_sub = p_pack.add_subparsers(dest="pack_cmd")
    p_pack_dl = pack_sub.add_parser("download", help="Download a versioned Public Domain pack (e.g. 'extra')")
    p_pack_dl.add_argument("name", help="Pack name (e.g., extra)")
    p_pack_dl.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_pack_dl.add_argument("--manifest-url", default=None, help="Optional override URL/path for bibleome-data manifest.json")
    p_pack_imp = pack_sub.add_parser("import", help="Import a local Translation Pack directory")
    p_pack_imp.add_argument("pack_dir", help="Path to Translation Pack directory")
    p_pack_imp.add_argument("--db", default=None, help="Database URL or SQLite file path")

    p_oia = sub.add_parser("oia", help="Manage OIA Schema v1 study snapshots")
    oia_sub = p_oia.add_subparsers(dest="oia_cmd")
    p_oia_imp = oia_sub.add_parser("import-jsonl", help="Bulk-import validated OIA snapshots from a .jsonl or .jsonl.gz file/URL")
    p_oia_imp.add_argument("source", help="Local path or HTTPS URL to .jsonl / .jsonl.gz")
    p_oia_imp.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_oia_imp.add_argument("--strict", action="store_true", help="Abort immediately on first invalid line")

    p_vec = sub.add_parser("build-vectors", help="Build optional semantic search vectors (requires numpy)")
    p_vec.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_vec.add_argument("--out", required=True, help="Output directory for verses.npy")
    p_vec.add_argument("--translation", default=None, help="Optional translation code filter")
    p_vec.add_argument("--dim", type=int, default=256)

    p_val = sub.add_parser("validate-oia", help="Validate an OIA JSON file against Bibleome OIA Schema v1")
    p_val.add_argument("json_file", help="Path to OIA JSON file")
    p_val.add_argument("--lang", default=None, help="Optional BCP-47 language tag to enable stray-script guard")

    p_doc = sub.add_parser("doctor", help="Inspect database, loaded translations, and optional capabilities")
    p_doc.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_doc.add_argument("--vectors", default=None, help="Optional vectors directory")

    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 0

    if args.cmd == "init":
        db = BibleomeDB(args.db)
        if args.full:
            res = init_full_db(db, manifest_url=args.manifest_url)
        else:
            res = init_seed_db(db)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "import-pack":
        db = BibleomeDB(args.db)
        ensure_schema(db)
        res = import_translation_pack(db, args.pack_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "pack":
        if args.pack_cmd == "download":
            db = BibleomeDB(args.db)
            res = download_and_import_pack(db, args.name, manifest_url=args.manifest_url)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.pack_cmd == "import":
            db = BibleomeDB(args.db)
            ensure_schema(db)
            res = import_translation_pack(db, args.pack_dir)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        p_pack.print_help()
        return 0

    if args.cmd == "oia":
        if args.oia_cmd == "import-jsonl":
            db = BibleomeDB(args.db)
            res = import_oia_jsonl(db, args.source, strict=args.strict)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        p_oia.print_help()
        return 0

    if args.cmd == "build-vectors":
        db = BibleomeDB(args.db)
        res = build_vectors(db, args.out, translation=args.translation, dim=args.dim)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "validate-oia":
        with open(args.json_file, encoding="utf-8") as f:
            data = json.load(f)
        ok, errs = validate_oia_payload(data, lang=args.lang)
        print(json.dumps({"valid": ok, "errors": errs}, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    if args.cmd == "doctor":
        db = BibleomeDB(args.db or default_db_url())
        ensure_schema(db)
        vidx = VectorIndex(args.vectors)
        trs = db.query_all("SELECT code, name, lang, direction, license FROM translations ORDER BY code")
        v_cnt = db.query_one("SELECT COUNT(*) AS c FROM verses")
        w_cnt = db.query_one("SELECT COUNT(*) AS c FROM words")
        p_cnt = db.query_one("SELECT COUNT(*) AS c FROM passages")
        o_cnt = db.query_one("SELECT COUNT(*) AS c FROM passage_oia")
        print(
            json.dumps(
                {
                    "version": __version__,
                    "backend": db.backend,
                    "db_url": db.db_url,
                    "verses": int(v_cnt["c"]) if v_cnt else 0,
                    "words": int(w_cnt["c"]) if w_cnt else 0,
                    "passages": int(p_cnt["c"]) if p_cnt else 0,
                    "oia_studies": int(o_cnt["c"]) if o_cnt else 0,
                    "translations": trs,
                    "semantic_vectors": vidx.available,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.cmd == "serve":
        import uvicorn

        if args.db:
            os.environ["BIBLEOME_DB_URL"] = args.db
        if args.vectors:
            os.environ["BIBLEOME_VECTORS_DIR"] = args.vectors
        db = BibleomeDB(args.db)
        ensure_schema(db)
        cnt = db.query_one("SELECT COUNT(*) AS c FROM verses")
        if not cnt or int(cnt["c"]) == 0:
            sys.stderr.write("[bibleome] Empty database detected — initializing bundled Public Domain seed...\n")
            init_seed_db(db)
        from .app import create_app

        application = create_app(db_url=args.db, vectors_dir=args.vectors)
        uvicorn.run(application, host=args.host, port=args.port)
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
