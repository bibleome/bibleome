"""Command-line interface for Bibleome (`bibleome init | serve | import-pack | build-vectors | validate-oia | doctor`)."""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__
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

    p_init = sub.add_parser("init", help="Initialize database with bundled Public Domain / CC-BY seed data")
    p_init.add_argument("--db", default=None, help="Database URL or SQLite file path")

    p_serve = sub.add_parser("serve", help="Run Bibleome FastAPI + multilingual SPA web server")
    p_serve.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_serve.add_argument("--vectors", default=None, help="Optional directory containing verses.npy")
    p_serve.add_argument("--host", default=os.environ.get("BIBLEOME_HOST", "127.0.0.1"))
    p_serve.add_argument("--port", type=int, default=int(os.environ.get("BIBLEOME_PORT", "8080")))

    p_imp = sub.add_parser("import-pack", help="Import a Translation Pack directory (manifest.json + USFM/OSIS/TSV/JSON)")
    p_imp.add_argument("pack_dir", help="Path to Translation Pack directory")
    p_imp.add_argument("--db", default=None, help="Database URL or SQLite file path")

    p_vec = sub.add_parser("build-vectors", help="Build optional semantic search vectors (requires numpy)")
    p_vec.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_vec.add_argument("--out", required=True, help="Output directory for verses.npy")
    p_vec.add_argument("--translation", default=None, help="Optional translation code filter")
    p_vec.add_argument("--dim", type=int, default=256)

    p_val = sub.add_parser("validate-oia", help="Validate an OIA JSON file against Bibleome OIA Schema v1")
    p_val.add_argument("json_file", help="Path to OIA JSON file")

    p_doc = sub.add_parser("doctor", help="Inspect database, loaded translations, and optional capabilities")
    p_doc.add_argument("--db", default=None, help="Database URL or SQLite file path")
    p_doc.add_argument("--vectors", default=None, help="Optional vectors directory")

    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 0

    if args.cmd == "init":
        db = BibleomeDB(args.db)
        res = init_seed_db(db)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "import-pack":
        db = BibleomeDB(args.db)
        ensure_schema(db)
        res = import_translation_pack(db, args.pack_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "build-vectors":
        db = BibleomeDB(args.db)
        res = build_vectors(db, args.out, translation=args.translation, dim=args.dim)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "validate-oia":
        with open(args.json_file, encoding="utf-8") as f:
            data = json.load(f)
        ok, errs = validate_oia_payload(data)
        print(json.dumps({"valid": ok, "errors": errs}, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    if args.cmd == "doctor":
        db = BibleomeDB(args.db or default_db_url())
        ensure_schema(db)
        vidx = VectorIndex(args.vectors)
        trs = db.query_all("SELECT code, name, lang, direction, license FROM translations ORDER BY code")
        v_cnt = db.query_one("SELECT COUNT(*) AS c FROM verses")
        w_cnt = db.query_one("SELECT COUNT(*) AS c FROM words")
        print(
            json.dumps(
                {
                    "version": __version__,
                    "backend": db.backend,
                    "db_url": db.db_url,
                    "verses": int(v_cnt["c"]) if v_cnt else 0,
                    "words": int(w_cnt["c"]) if w_cnt else 0,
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
